# Tasks

## 1. List wrapper

- [x] 1.1 Rewrite `simplelist.py` on `Gio.ListStore` and
  `Gtk.ColumnView`/`Gtk.ListView`, keeping `data`, `TiedList`,
  `TiedRow`, `select`, `unselect`, and `get_selected_indices`; rewrite
  `test_simplelist.py`; verify it passes.
- [x] 1.2 Port `basedocument.py`'s thumbnail list, selection,
  drag-reorder, typeahead, and page-number editing; verify
  `pytest src/scantpaper/tests/test_basedocument.py
  src/scantpaper/tests/test_thumbnail_display.py` passes.
- [x] 1.3 Port the thumbnail use in `app_window.py`; verify
  `pytest src/scantpaper/tests/test_app_window.py
  src/scantpaper/tests/test_app_ui.py` passes.
- [x] 1.4 Port `dialog/paperlist.py` and `dialog/tesseractparams.py`;
  verify their test modules pass.
- [x] 1.5 Port the session list in `session_mixins.py`; verify
  `pytest src/scantpaper/tests/test_session_mixins.py` passes.
- [x] 1.6 Run the full suite, remove the tree/list entries from
  `ALLOWED_DEPRECATIONS`, and verify no tree/list deprecation warning
  remains.
