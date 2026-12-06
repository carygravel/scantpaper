# Tasks

## 1. List wrapper

- [ ] 1.1 Add a `Gio.ListStore` + `Gtk.ListView` implementation behind
  `simplelist.py`'s wrapper API, including `data`, `select`, `unselect`,
  and `get_selected_indices`; verify `pytest
  src/scantpaper/tests/test_simplelist.py
  src/scantpaper/tests/test_101_document.py` passes.
- [ ] 1.2 Port `basedocument.py`'s thumbnail list, drag-reorder, and
  typeahead; verify `pytest
  src/scantpaper/tests/test_basedocument.py
  src/scantpaper/tests/test_thumbnail_display.py` passes.
- [ ] 1.3 Port `dialog/paperlist.py`, `dialog/tesseractparams.py`, and
  `session_mixins.py`; verify their test modules pass.
- [ ] 1.4 Run the full suite, remove the tree/list entries from
  `ALLOWED_DEPRECATIONS`, and verify no tree/list deprecation warning
  remains.
