# Proposal

## Why

The tree and list migration accounts for 48 deprecation warnings from
`Gtk.TreeView`, `Gtk.TreeModel`, `Gtk.TreeSelection`, `Gtk.TreePath`,
`Gtk.TreeViewColumn`, and `Gtk.ListStore`. Their replacements
(`Gtk.ListView`, `Gtk.ColumnView`, `Gio.ListStore`, and the selection
models) exist at the GTK 4.6 floor, so the migration can start now.

## What Changes

- Replace the `Gtk.TreeView`/`Gtk.ListStore` wrapper in `simplelist.py`
  with `Gtk.ListView`/`Gtk.ColumnView` over `Gio.ListStore`, keeping the
  `TiedList`/`TiedRow`, `select`/`unselect`, and `get_selected_indices`
  surface.
- Port `basedocument.py`, `dialog/paperlist.py`,
  `dialog/tesseractparams.py`, and `session_mixins.py` to the new
  wrapper, preserving drag-reorder, typeahead, and edit behaviour.
- Remove the tree/list entries from `ALLOWED_DEPRECATIONS` in
  `reduce-deprecation-warnings`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the application SHALL not use the deprecated
  tree/list widgets, and the warning allowlist SHALL drop those entries.

## Impact

- Shipped code: `simplelist.py`, `basedocument.py`,
  `dialog/paperlist.py`, `dialog/tesseractparams.py`, `session_mixins.py`,
  `app_window.py`.
- Tests: the list, thumbnail, drag-reorder, and selection suites.
- Dependencies: none.
- User-visible behaviour: none intended.
