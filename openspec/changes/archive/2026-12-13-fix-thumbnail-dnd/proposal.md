# Proposal

## Why

Two user-visible failures make thumbnail drag-and-drop unreliable, and a third
latent defect in the same code path moves pages to the wrong place.

First, the editable page-number cell is itself a text drop target, so the
internal drag payload is inserted into it when a drag is dropped over the
number: the field turns green during the drag and ends up containing the
internal payload text. Second, GTK list views apply row selection on button
release, but a drag begins before that release, so the drag handlers read the
previous selection instead of the grabbed row. With one page highlighted,
dragging a different page moves the highlighted page instead — and a Ctrl-drag
copies the wrong page. Third, when pages are dragged downwards, the computed
drop index is a current-list index while the worker inserts into the list with
the moved pages already removed, so a page dropped after a row lands one row
too far.

All three make the core reordering gesture act on something other than what the
user grabbed or dropped on.

## What Changes

- The drag subject SHALL be the row under the pointer at drag start: pressing
  an unselected row drags that row (and only it), while pressing a row that is
  already part of a multi-page selection drags the whole selection. The result
  SHALL NOT depend on whether GTK has applied its release-time selection yet.
- The internal reorder payload SHALL be an opaque, non-text type. The editable
  page-number field SHALL NOT accept an internal row drag, SHALL NOT show a
  drop highlight for it, and SHALL NOT insert any text for it. A drop over the
  page-number cell SHALL still reorder the row like a drop elsewhere on it.
- A downward drop SHALL land at the row the pointer indicates: dropping after a
  row SHALL place the moved pages immediately after that row, without the
  current one-row overshoot. Moving upwards and dropping at the end SHALL be
  unchanged.
- The existing reorder contract is unchanged: one dedicated worker-thread
  reorder operation, recorded as one undo step, with no duplicated stored
  images, consecutive page numbers, and the moved pages left selected. Ctrl-drag
  still copies at the drop position and is not affected by the destination
  conversion.
- Regression tests SHALL cover the stale-selection drag, the page-number drop
  target, and a downward middle-row drop.

## Capabilities

### New Capabilities

<!-- None: these are corrections to the existing drag-and-drop behaviour. -->

### Modified Capabilities

- `page-reordering`: add requirements that the dragged subject is the row
  grabbed at drag start (independent of release-time selection), that the
  internal drag payload cannot be accepted by the page-number editor, and that
  a drop's insertion index accounts for the moved pages being removed before
  insertion.

## Impact

- **Code:** `src/scantpaper/basedocument.py` (private payload type, drop-target
  type, `_on_drag_prepare` / `_on_drag_begin` / `_on_drop_rows` /
  `_on_drag_end`, and the destination conversion) and
  `src/scantpaper/simplelist.py` (factor a row-at-point lookup out of
  `get_drop_index`).
- **Tests:** `src/scantpaper/tests/test_basedocument.py` for the handlers and
  destination arithmetic, and `src/scantpaper/tests/test_thumbnail_display.py`
  for a realized-tree end-to-end drag with a stale selection.
- **Dependencies:** none added or removed. The implementation must stay within
  the GTK 4.6 / PyGObject 3.42 floor (Ubuntu 22.04 jammy), where row selection
  is also applied on release.
- **Behaviour:** no user-visible feature is added or removed; reordering,
  multi-page drags and Ctrl-drag copies keep their documented semantics.
