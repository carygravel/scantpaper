# Design

## Context

See `proposal.md` — Why. The relevant machinery already exists:

- `BaseDocument._on_drop_rows()` is the single GTK4 row-drop handler. It
  computes `dest` from `get_drop_index()` and always calls `reorder_pages()`.
- `reorder_pages()` dispatches `do_reorder_pages()` on the worker, which
  rewrites `page_order` row ids in place, takes one snapshot and never touches
  the `image` table.
- `_send_clone_pages()` / `do_clone_pages()` implement the existing Edit →
  Paste path: they copy image, page, text and annotation data, insert
  `page_order` rows at `dest`, take one snapshot, and let the caller update
  `self.data`.
- `_on_drag_end()` ignores GTK's `delete_data` flag; no path deletes the source
  pages after a GTK4 drop.

Before `b7f6d59c`, a drop always cloned through the paste path and the MOVE
action caused GTK to delete the originals afterwards. The optimisation removed
the clone, and with it the implicit Ctrl-copy behaviour.

## Goals / Non-Goals

**Goals:**

- Restore Ctrl-drop as a copy that inserts independent pages at the drop
  position, keeps the originals and selects the copies.
- Leave the plain-drag reorder path byte-for-byte unchanged.
- Reuse the clone operation rather than introduce a new worker request.

**Non-Goals:**

- Cross-window or cross-application drag copy.
- Using or modifying the window clipboard.
- Making the copy path avoid image duplication; a copy is a genuinely new page.
- Changing the undo model, session format or image storage format.

## Decisions

### D1: Detect Ctrl from the drop event's modifier state

In `_on_drop_rows()`, read the controller's current event modifier state and
test `Gdk.ModifierType.CONTROL_MASK`.
`Gtk.EventController.get_current_event_state()` exists since GTK 4.0, so it is
safe on the GTK 4.6 floor.

Alternatives considered:

- `Gdk.Drop.get_actions()` / `Gdk.Drag.get_selected_action()`: rejected because
  `GtkDropTarget` resolves competing actions with `make_action_unique()`, which
  prefers COPY whenever both COPY and MOVE are offered. The selected action is
  therefore not a reliable "Ctrl held" signal, and it varies between the X11
  and Wayland backends.
- Tracking Ctrl with an extra key controller for the whole drag: more state to
  keep in sync for no benefit; the drop event already carries the state.

### D2: Branch to the clone path, keep reorder for plain drags

`_on_drop_rows()` computes `dest` once, then either dispatches `reorder_pages`
(no Ctrl) or clones the selected pages at `dest` (Ctrl). The clone reuses the
existing `clone_pages` machinery. A small `BaseDocument` helper (e.g.
`copy_pages_to(page_ids, dest)`) keeps the drag-copy call separate from
`paste_selection()` so the clipboard is untouched and the log message is
accurate; internally it shares `_send_clone_pages()` where practical.

Alternatives considered:

- Add a `copy` flag to `reorder_pages`: rejected because it couples a fast
  in-place move with a blob-copying clone and muddies the "reorder never
  duplicates images" invariant.
- Defer the decision to `_on_drag_end()` using `delete_data`: rejected because
  drag-end carries no drop position and arrives after the drop has been
  handled.

### D3: Select the new copies

The copy uses the paste completion logic with selection of the inserted range,
so the new pages are selected and become the active pages. This matches
Edit → Paste and gives clear feedback that a copy was created. The originals
stay in place and are no longer selected.

### D4: One snapshot per copy

`do_clone_pages()` already calls `_take_snapshot()` once, so a Ctrl-drag copy is
a single undoable action. No extra snapshot or delete step is dispatched.

### D5: Deterministic clone order

The final `SELECT` in `do_clone_pages()` returns the inserted rows without an
`ORDER BY`. Existing paste relies on insertion order; a multi-page Ctrl-drag
makes the visible order more important, so add `ORDER BY row_id` (or order the
returned rows explicitly) to guarantee the copies appear in the dragged order.

### D6: No deletion suppression for copy

`_suppress_delete` guards against a stray delete during an in-place reorder. The
copy path does not set it: GTK4 does not emit a post-drop delete signal and the
drag-end handler ignores `delete_data`. The source pages must survive.

### D7: Keep offering COPY and MOVE on the drag source

`Gtk.DragSource.set_actions(COPY | MOVE)` and the row `Gtk.DropTarget` continue
to exercise the same action negotiation, so the pointer still shows the
copy cursor while Ctrl is held. The app decides what to do; GDK still drives the
cursor.

## Risks / Trade-offs

- **Ctrl not reported on some backend or input method** → The gesture falls back
  to a normal move; no data is lost. The modifier state comes from the drop
  event, which is the most direct signal available.
- **Large multi-page copy is slow** → Cloning copies blobs, unlike reorder. This
  only happens on the explicit Ctrl gesture and keeps the common move fast.
- **Multiple copy callbacks reorder rows unpredictably** → D5 makes the clone
  response order deterministic.
- **Selection changed by the copy disturbs the image view** → Same behaviour as
  Edit → Paste; the new copies become the selected pages.
- **Stray deletion during an async copy** → The copy path never sets the
  suppression flag, and nothing in the GTK4 drop path deletes the source. Tests
  assert no `delete_pages` request follows a Ctrl-drop.

## Migration Plan

Pure internal behaviour change; session and database formats are unchanged. No
configuration or dependency changes. Rollback is to remove the Ctrl branch and
always dispatch `reorder_pages`; no stored data needs migration.

## Open Questions

None.
