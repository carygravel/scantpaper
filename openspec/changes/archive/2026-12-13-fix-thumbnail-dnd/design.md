# Design

## Context

See `proposal.md` — Why. The current drag-and-drop wiring lives in
`src/scantpaper/basedocument.py`:

- One `Gtk.DragSource` is attached to the whole `BaseDocument`. Its
  `prepare` handler starts an internal drag whenever rows are selected; its
  `drag-begin` handler sets the thumbnail icon; `drag-end` clears the drag
  state and the delete suppression.
- One `Gtk.DropTarget` (the "rows" target) is attached to the same widget and
  currently accepts `GObject.TYPE_STRING`; a second target accepts
  `Gdk.FileList` for external imports.
- `_on_drop_rows` reads `get_selected_indices()` and computes
  `dest = row + (1 if after else 0)` from the current list, then dispatches
  `reorder_pages` (move) or `copy_pages_to` (Ctrl).

Three toolkit/worker properties shape the fix:

1. GTK list views apply row selection on button **release**. In both GTK 4.6
   (`gtklistitemwidget.c`) and GTK 4.24 (`gtklistfactorywidget.c`) the click
   gesture's `pressed` handler only grabs focus; `released` emits
   `list.select-item`. Our drag starts on motion, before that release.
2. A `Gtk.Entry` contains a `Gtk.Text` with its own `GObject.TYPE_STRING` drop
   target, which accepts while the entry is editable and sets the
   `DROP_ACTIVE` style (the green highlight) and inserts the text.
3. `DocThread.do_reorder_pages` removes the moved pages first, then inserts at
   `dest`; `dest` is therefore an index in the post-removal list, while the
   drop handler computes an index in the current list.

```text
press on page 1                     release (never reached)
      |                                   |
      v                                   v
 click.pressed: focus only       click.released: selection changes
      |
      +--> motion -> DragSource::prepare -> drag starts
                                      ^
                                      |
                         selection still = old page
```

```text
order:            A B C D E
drag A, drop after C
dest (current):   3
remove A:         B C D E
insert @ 3:       B C D A E   <- after D, overshoot
correct dest = 2: B C A D E
```

## Goals / Non-Goals

**Goals:**

- The page(s) moved or copied are the ones the user grabbed at drag start.
- The internal drag payload is invisible to any text editor in the row.
- A downward drop lands exactly where the pointer indicates.
- Preserve the existing reorder contract: one worker operation, one undo step,
  no image duplication, consecutive numbers, moved pages selected.

**Non-Goals:**

- Changing when GTK applies selection for ordinary clicks.
- A painted insertion line or other drop indicator.
- Changing Ctrl-drag's "insert a copy at the current-list position" rule.
- Supporting cross-process row drags; the payload is internal only.
- Preventing external text drops into the page-number entry (that is ordinary
  entry editing behaviour, unrelated to the row payload).

## Decisions

### D1: Capture the drag subject at `prepare`, not at drop

`prepare` receives the drag starting point (GTK passes the gesture's start
point, not the current pointer), so the row under it can be picked before the
release-time selection exists. The chosen subject is stored for the drag:

```python
self._drag_rows = None
row = self.get_row_at(x, y)
if row is None:
    return None
selected = self.get_selected_indices()
self._drag_rows = selected if row in selected else [row]
```

Clearing before the lookup means a refused start cannot leave the previous
drag's subject behind. `drag-begin` and `_on_drop_rows` read `_drag_rows`;
`drag-end` clears it. Grabbing a row already inside a multi-page selection
keeps the whole selection; grabbing any other row drags only that row.

**Alternative considered — apply the click selection in `prepare`**
(`unselect_all()` + `select(row)` when the grabbed row is unselected).
Rejected: it fires `selection-changed` mid-drag, which displays the page and
syncs the worker selection while the drag is starting, and it changes the
selection even if the drag is cancelled. Keeping `_drag_rows` leaves normal
release-time selection semantics untouched.

**Alternative considered — per-row drag sources.** Rejected: it would rebuild
the drag controllers in every factory setup/bind cycle and duplicate the drop
logic, for no gain over picking the press row once.

### D2: Use a private GObject payload type

The row payload becomes a module-private `GObject.Object` subclass:

```python
class _RowDrag(GObject.Object):
    """Internal payload for a thumbnail-row drag (never text)."""

self.rows_drop_target = Gtk.DropTarget.new(
    _RowDrag, Gdk.DragAction.COPY | Gdk.DragAction.MOVE
)
...
return Gdk.ContentProvider.new_for_value(_RowDrag())
```

`Gdk.ContentProvider.new_for_value` advertises the value's GType; a custom
GType is not registered as text/plain, so the entry's `G_TYPE_STRING` target
does not match it, while `rows_drop_target` does. Verified against GTK:
the custom provider's formats are only `_RowDrag`, and
`Gdk.ContentFormats.match` is false against a `G_TYPE_STRING` target.

**Alternatives considered:**

- Make the page-number entry read-only except while editing. Rejected:
  `Gtk.Text` still accepts while editable, and disabling editing breaks the
  existing "edit the number to move the page" feature.
- Add a no-op `Gtk.DropTarget` on each entry. Rejected: a rejecting target
  cannot reliably suppress the deeper `Gtk.Text` target, which would still
  show the highlight after ours declines.
- Use `Gdk.ContentProvider.new_for_bytes` with a private MIME type. Workable,
  but needs custom `Gdk.ContentFormats` plumbing on the target; the private
  GType is the smallest correct change and matches the existing internal-only
  nature of the payload.

Only an internal drag uses the custom type. External files keep the separate
`Gdk.FileList` target, and external text is still declined by
`_on_rows_accept`.

### D3: Convert the destination before dispatching a reorder

The drop point is a current-list insertion index, but `reorder_pages` inserts
into the list with the moved pages removed. Convert only in the move branch:

```python
dest = position + (1 if after else 0)   # current-list index
...
if self._control_held(target):
    self.copy_pages_to(page_ids, dest)  # copy keeps the current-list index
else:
    dest -= sum(1 for i in rows if i < dest)
    self.reorder_pages(page_ids, dest)
```

Counting moved indices below `dest` is correct for contiguous and
non-contiguous selections, upward and downward moves, and the `dest = len()`
end-of-list case (which becomes `len(remaining)`). The copy branch is
untouched because `clone_pages` inserts into the current list without removing
the originals.

**Alternative considered — convert inside `do_reorder_pages`.** Rejected for
this change: the worker method has an explicit post-removal contract, its
unit tests assert that contract, and only the drag gesture produces the
current-list index. Keeping the conversion at the gesture boundary avoids
changing the worker API.

### D4: Factor a row-at-point lookup out of `get_drop_index`

`SimpleList.get_drop_index` already picks the widget under a point and walks
its ancestors until it finds a row position in `_positions`. Extract that walk
as `get_row_at(x, y) -> int | None`; `get_drop_index` then adds the
before/after half test, and `prepare` uses `get_row_at` alone.

A press that does not land on a row (padding, an inter-row gap) returns
`None`, so no row drag starts. Rows fill the list, and the grabbed row is
realized and bound, so the normal gesture always finds one.

## Risks / Trade-offs

- **Dragging from blank list space no longer moves the selection** → intended:
  there is no row under the pointer, so there is no drag subject. The old
  behaviour moved whatever happened to be selected.
- **The old row stays highlighted until the drop** (D1 keeps selection
  untouched) → the drag icon shows the grabbed page, and the post-drop handler
  selects the moved pages. This mirrors GTK's own release-time selection and
  avoids a page-switch burst at drag start.
- **A cancelled drag leaves the previous selection in place** → consistent
  with GTK: a drag never applied the pressed row's selection, and the user can
  click normally afterwards.
- **The private GType only works in-process** → the row payload is an internal
  reorder signal; external drags are handled by the existing file and text
  targets, and `_on_rows_accept` still rejects them.
- **Destination arithmetic assumes `rows` is the moved set and `dest` a
  current-list index** → both are produced by the same handler; a comment and
  focused tests pin the invariant.
- **GTK may apply the release-time click selection after a drag** → GTK claims
  the event sequence when a drag begins, so the click gesture does not fire its
  release selection. The existing code already relies on this; the regression
  test exercises the full prepare/accept/motion/drop sequence.

## Migration Plan

No storage, schema, undo-format or session change: the reorder command and its
snapshot are unchanged. Rollback is reverting the code and tests; no data
migration is needed.

## Open Questions

None.
