# Proposal

## Why

The list migration to `Gtk.ColumnView`/`Gio.ListStore` (65002b9b) replaced the
`Gtk.ListStore` `row-changed` notification that repainted an edited cell with
`Gio.ListStore.items_changed(position, 0, 0)`. GTK's list views ignore a
zero-removed, zero-added change, so a value renumbered in place keeps its old
text on screen. After a delete, insert, paste, reorder or number edit, the
thumbnail panel no longer shows 1..n even though the model does, which violates
the page-numbering requirement that the displayed number equals the page's
position.

## What Changes

- Make an in-place row value change repaint the cells bound to that row, so
  programmatic edits reach the screen without replacing the model item.
- Keep selection, scroll position and focus unchanged while doing so.
- Cover the renumber path with a paint-level test that asserts the displayed
  page numbers after a delete, an insert and a reorder.
- Fix the same stale display in the paper-size editor, where renaming a
  duplicate in place currently leaves the old name visible.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `page-numbering`: the displayed page-number cells refresh after an in-place
  renumber, not only the model values.

## Impact

- `src/scantpaper/simplelist.py`: row change notification and cell rebinding.
- `src/scantpaper/basedocument.py`: renumber keeps using in-place updates.
- `src/scantpaper/dialog/paperlist.py`: duplicate-name rename repaints.
- Tests: `src/scantpaper/tests/test_simplelist.py` and a document-level
  display test.
- `changelog.md`: user-visible bug fix entry.
