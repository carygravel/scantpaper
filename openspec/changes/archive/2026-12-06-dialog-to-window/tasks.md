# Tasks

## 1. Window-based dialog

- [x] 1.1 Reimplement `dialog/__init__.py`'s `Dialog` on `Gtk.Window` +
  `Gtk.Box`, keeping `get_content_area`, `add_button`, `response`, and
  the Escape and default-widget handling; verify `pytest
  src/scantpaper/tests/test_05_dialog.py
  src/scantpaper/tests/test_052_dialog_save.py
  src/scantpaper/tests/test_053_dialog_multiplemessage.py
  src/scantpaper/tests/test_dialog_buttons.py` passes.
- [x] 1.2 Port `dialog/save.py`, `dialog/preferences.py`, and
  `dialog/importhocr.py`; verify the save, preferences, and import
  suites pass.
- [x] 1.3 Add regression tests for the close button, the default widget,
  and each response code; run the full suite, remove the dialog entries
  from `ALLOWED_DEPRECATIONS`, and verify no dialog deprecation warning
  remains.
