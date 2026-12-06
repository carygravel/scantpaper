# Proposal

## Why

The tree/list family accounts for 48 deprecation warnings. `Gtk.ListView`,
`Gtk.ColumnView`, `Gio.ListStore`, and the selection models exist at the
GTK 4.6 floor, but `SimpleList` and every consumer are built on the
deprecated `Gtk.TreeView` model, columns, and selection.

## What Changes

- Rewrite `simplelist.py` on `Gio.ListStore` + `Gtk.ColumnView`/
  `Gtk.ListView`, keeping the `data`/`TiedList`/`TiedRow`,
  `select`/`unselect`, and `get_selected_indices` surface.
- Port `basedocument.py`'s thumbnail list, selection, drag-reorder,
  typeahead, and page-number editing, and the thumbnail use in
  `app_window.py`.
- Port `dialog/paperlist.py`, `dialog/tesseractparams.py`, and the
  session list in `session_mixins.py`.
- Remove the tree/list entries from `ALLOWED_DEPRECATIONS`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: all lists SHALL use the supported list
  widgets, and the warning allowlist SHALL drop the tree/list entries.

## Impact

- Shipped code: `simplelist.py`, `basedocument.py`, `app_window.py`,
  `dialog/paperlist.py`, `dialog/tesseractparams.py`,
  `session_mixins.py`.
- Tests: the simple-list, document, thumbnail, paper-list,
  tesseract-parameter, session, app-window, and app-ui suites.
- Dependencies: none.
- User-visible behaviour: none intended.
