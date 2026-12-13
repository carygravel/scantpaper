# Design

## Context

See `proposal.md` for motivation. The relevant current state:

- `page_order` holds one row per page per recorded action; `page` holds page
  content versions; `image` holds the original image and thumbnail blobs.
- `_take_snapshot()` deletes `page_order` and `selection` rows newer than the
  current action when the user edits after undo. It does not touch `page` or
  `image`.
- A page row is referenced only by `page_order.page_id`. An image row is
  referenced only by `page.image_id`. `selection.row_ids` is a JSON list of row
  numbers, not page references.
- Foreign keys are declared in the schema but `PRAGMA foreign_keys` is not
  enabled, so there is no cascade and the deletion order must be explicit.
- The undo history is unbounded. With that constraint, the routine source of
  unreferenced rows is redo-branch discard; deleted pages remain referenced by
  an older action so undo can restore them.
- Unsaved sessions live in a temporary database removed on normal exit.
  Session saves use `VACUUM INTO`, which compacts a copy but does not drop still
  existing rows. Opened session files are edited in place.

## Goals / Non-Goals

**Goals:**

- Maintain the invariant that every stored page is referenced by some retained
  action, and every stored image is referenced by some stored page.
- Discard a redo branch without retaining the page versions and images that
  only that branch referenced.
- Repair existing session files when they are next opened.
- Keep the reclamation cheap relative to the operation that triggers it.

**Non-Goals:**

- Bounding undo history or implementing a disk-space-based undo limit.
- Shrinking the physical database file on every reclamation. Free pages may be
  reused; session saves already write a compact copy.
- Adding foreign-key enforcement, triggers, an index, or a schema migration.
- Reclaiming images that no page references but that some other table might
  use; there is no such table.

## Decisions

### Reclaim in application code, not with triggers or reference counts

The invariant has two deletion sites and no other table references pages or
images. Two explicit SQL statements are easier to review and test than schema
triggers, which would add hidden write-side behaviour and a migration. A
reference-count column would add a write on every snapshot insert and still
need repair logic for existing files.

### Use ordered set-based deletes

After the redo rows have been deleted:

```sql
DELETE FROM page
 WHERE id NOT IN (SELECT page_id FROM page_order);

DELETE FROM image
 WHERE id NOT IN (SELECT image_id FROM page);
```

Pages first, images second: deleting an image still referenced by a page would
break page loading if the order were reversed. Both referenced columns are
`NOT NULL`, so `NOT IN` cannot be defeated by a NULL in the subquery. The
statements sweep the whole history, which also repairs any row left behind by a
failed operation rather than only the rows identified by the discarded action.

Alternative considered: collect the discarded page ids and check each one with
`NOT EXISTS`. On a synthetic 400k-row `page_order` (200 pages x 2000 actions)
the global sweep took about 63 ms, while looping over 50 candidate ids took
about 861 ms because the correlated check scanned the history per candidate.
The global `NOT IN` form uses SQLite's bloom filter and is simpler.

### Reclaim only when a redo branch is actually discarded

`_take_snapshot()` runs for every action, but redo history exists only after an
undo. The `DELETE` of `page_order WHERE action_id > current` reports its
`rowcount`; the sweep runs only when that count is non-zero. Normal forward
editing therefore pays nothing. The sweep stays inside the same transaction as
the snapshot, so the history change and the reclamation commit or roll back
together.

### Sweep again when a session is opened

Existing files may already contain unreferenced rows, and a failed operation
may leave rows that no later discard notices. Running the same two statements
once after the open-time migrations repairs those files. Opening an in-place
session already writes migrations, so this is not a new kind of side effect.
The sweep is idempotent and does not change a clean session.

### Do not reclaim in `do_delete_pages()`

Deleting a page from the current action does not make it unreferenced: the
previous action still points at it so undo can restore it. Reclamation must
happen when that retained reference disappears, which in an unbounded history
means a redo-branch discard. This also keeps page deletion cheap.

### Do not add `VACUUM` or `auto_vacuum`

`DELETE` returns pages to SQLite's free list but does not shrink the file.
Running `VACUUM` after every discard would rewrite a database dominated by
image blobs and block the worker for no user-visible benefit. Future inserts
reuse the free pages. Unsaved sessions are temporary, and a session save
already produces a compact copy through `VACUUM INTO`. Enabling `auto_vacuum`
would require a schema migration and a full `VACUUM` of existing files, so it
is not justified.

### Remove the stale TODO, not the behavior

The `number_undo_steps` idea is out of scope, and the "delete those outside the
undo limit" line describes a step that does not exist. Both comments are
removed. The page/image cleanup comment becomes the implementation above.

## Risks / Trade-offs

- **Sweep cost on very large histories** -> It runs only after a history rewrite
  and once per open. The measured cost is linear in `page_order`; an index on
  `page_id` would speed it up but slowed synthetic bulk snapshot inserts by
  about 70%, so the index is deferred until real profiles justify it.
- **Opening a session now writes to it even without a user edit** -> It already
  runs migrations on open and treats the file as the working database; the
  sweep only removes rows that no recorded action can show or restore.
- **A page or image is deleted while another connection reads it** -> Database
  writes are confined to the worker write thread, reads are short-lived
  request-scoped queries, and the database uses WAL.
- **Shared images are deleted with a page version** -> Images are checked
  against the remaining `page` table after pages are removed, so an image still
  used by a retained page survives.
- **An interrupted operation leaves rows until the next open or discard** ->
  The invariant is eventually restored; no user-visible data is lost because
  those rows were already unreachable.
- **Reverting the change** -> The code change is small and additive; old
  binaries ignore the reclaimed rows. No migration or file-format change needs
  rolling back.

## Migration Plan

No schema version bump. Opening an old session applies the same idempotent
sweep, which is the migration. Existing files are repaired lazily on open; no
batch conversion is required. Tests create legacy files with unreferenced rows
and assert the repair on open.
