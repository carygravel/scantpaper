# Proposal

## Why

In the thumbnail panel, dragging a page with Ctrl held used to duplicate the
pages at the drop position. The in-place reorder optimisation (`b7f6d59c`)
replaced the clone path with a move, so Ctrl now has no effect and the gesture
silently behaves as a plain move. Restoring the copy gesture gives users back a
quick way to duplicate pages without touching the clipboard, while keeping the
fast move path unchanged.

## What Changes

- Dragging a page or selection with Ctrl held on drop SHALL clone the selected
  pages at the drop position, keep the originals, and select the new copies.
- A plain drag (no Ctrl) SHALL continue to reorder pages in place, as one
  undoable step with no image duplication.
- The clone SHALL copy page data (image, text layer and annotations) so the
  copies are independent of the originals.
- The copy SHALL be a single undoable step.
- The README's drag-and-drop description SHALL document the Ctrl-copy gesture.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `page-reordering`: scope the existing dedicated-reorder requirement and the
  no-image-duplication requirement to a plain move, and add a requirement that
  Ctrl-drag copies pages at the drop position, preserves the originals, and
  selects the new copies.

## Impact

- `src/scantpaper/basedocument.py`: `_on_drop_rows` detects Ctrl from the drop
  event's modifier state and routes to the clone path; the existing
  `_send_clone_pages` / `clone_pages` machinery is reused. The plain-drag
  `reorder_pages` path is unchanged.
- `src/scantpaper/docthread.py`: no new operation is expected; `do_clone_pages`
  already snapshots once and copies page and image data. A deterministic row
  order for multi-page clones may be added.
- Tests in `src/scantpaper/tests/test_basedocument.py` (and the clone/reorder
  worker tests) cover the Ctrl/no-Ctrl routing, multi-page order, selection and
  image-duplication behaviour.
- `README.md` documents the gesture.
- No new dependencies and no storage-format change.
