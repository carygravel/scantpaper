# Design

## Context

See `proposal.md` - Why. The current state that shapes the approach:

- `BaseDocument.delete_selection()` captures `paths` and maps them to
  `self.data[i][2]`, then sends `{"page_ids": ...}`. The page ID in that
  column is the row's `initial_page_id`, the identity the worker looks up.
- `BaseDocument.delete_all_pages()` does the same for every row.
- These are the only two production callers of the `delete_pages`
  request; both already send page IDs.
- `DocThread.do_delete_pages()` still accepts `row_ids` as an
  alternative address. The branch is reached only by tests.
- `delete_selection()`'s `_data_callback` removes rows by the captured
  `paths` indices, not by page ID. This is a separate, latent staleness
  issue and is out of scope here.

The original fix landed before the Gtk3 to Gtk4 migration and the `src/`
layout move, so the pre-fix code cannot be executed from today's tree.
"Fails before" is therefore established from the diff at `a95296e^`,
not by running today's tests against an old checkout.

## Goals / Non-Goals

**Goals:**

- Pin the fix's contract: a deletion request names stable page IDs, and
  repeating it cannot remove any other page.
- Leave page-ID deletion as the only accepted address in
  `do_delete_pages()`, so the positional mode cannot be reintroduced by
  accident.
- Keep the tests behavioural where possible, so they survive refactors
  of the SQL and of the request kwargs.

**Non-Goals:**

- Changing `delete_selection()`'s `_data_callback` to remove rows by page
  ID. It is a real stale-index risk when two deletes are in flight, but
  no current caller can produce that, and changing it would alter the
  frontend model contract. A separate change should decide whether to
  address it.
- Adding an in-flight deletion guard. The duplicate caller that
  motivated the old guard (Gtk3 `drag-data-delete`) no longer exists.
- Changing undo snapshots, renumbering, session storage or the response
  `type`/`remove` shape beyond what is needed to remove row IDs.

## Decisions

### 1. Two tests at two layers, instead of one test against old code

The fix has two halves, so the regression coverage has two halves:

- **Caller test** (`test_basedocument.py`): a non-contiguous selection
  `[0, 2]` over pages `101, 102, 103` must dispatch
  `{"page_ids": [101, 103]}`. On `a95296e^` the same call dispatched
  `{"row_ids": [0, 2]}`, so this test fails before the commit.
- **Handler test** (`test_docthread.py`): deleting page A twice by page
  ID leaves exactly the other pages. On `a95296e^` the handler rejected
  `page_ids` with `ValueError`, so this test fails before the commit;
  after the commit the second request is a no-op rather than a
  positional deletion of the next page.

Alternative considered: reconstruct the pre-fix GUI path and assert the
survivor set. Rejected because the Gtk3 signal, the package layout and
the `_context` guard have all been removed; the reconstruction would
test a design that no longer exists.

### 2. Assert the page IDs the model actually exposes

The caller test asserts against `page_number_table()`'s third column
(`initial_page_id`) rather than a hardcoded page row ID, because content
edits and clones allocate fresh page row IDs. This keeps the test true
to how the UI addresses pages and avoids coupling it to SQLite
allocation order.

### 3. Remove the `row_ids` branch outright

`row_ids` is production-dead. Keeping it behind a comment would leave a
supported way to delete by position, which is exactly the failure mode
this change is about. The handler becomes page-ID only:

```
page_ids = kwargs.get("page_ids", [])
if not page_ids:
    raise ValueError(...)
DELETE ... WHERE initial_page_id IN (...) AND action_id = ?
```

The existing branch that makes the error message say "Specify either
row_id or page_id" changes to name the one accepted argument. The
response keeps `{"type": "page", "remove": page_ids}` so the payload
still reports what was removed; no caller reads the field, but dropping
it would make the response silently incomplete.

Alternative considered: keep `row_ids` and mark it deprecated. Rejected:
there is no external API, no caller, and a deprecation window would
preserve the hazard for no benefit.

### 4. Convert rather than delete the tests that used row IDs

The remaining row-ID tests cover real behaviour:
`test_101_document.test_db` checks deletion plus undo/redo, and
`test_version_page_noops_without_source_row` checks that editing a
deleted page does not resurrect it. Converting them to page IDs keeps
the behaviour and makes the suite consistent. Only
`test_do_delete_pages_row_ids`, whose sole subject is the removed
branch, is deleted.

## Risks / Trade-offs

- **The caller test asserts a request kwarg name (`page_ids`), which is
  implementation detail.** Mitigation: pair it with the handler
  idempotency test, which asserts observable survivors, so the suite
  still catches a behavioural regression if the internal shape changes
  and the caller test is updated deliberately.
- **Removing `row_ids` could break an unknown out-of-tree caller.**
  Mitigation: the package exposes no plugin API; production callers are
  exhaustively listed above. A downstream user reaching into
  `DocThread` is unsupported.
- **Removing runs can lower measured coverage.** Mitigation: the new
  tests exercise the surviving branch, and any `[RATCHET]` advisory from
  `dev/check_test_coverage.py` is reported in the test summary rather
  than applied silently.
- **The caller test needs a mocked thread to capture the request.**
  Mitigation: follow the existing local `mock_send` pattern in
  `test_basedocument.py` rather than introducing a new fixture.

## Migration Plan

No storage, session or configuration migration. The request kwarg change
is internal and both production senders already use the surviving form.
No rollback step is required beyond reverting the commit.

## Open Questions

None.
