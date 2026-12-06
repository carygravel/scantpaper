# Tasks

## 1. Drop-down wrapper

- [x] 1.1 Reimplement `comboboxtext.py` on `Gtk.DropDown` +
  `Gtk.StringList`, keeping the public methods and the `changed` signal;
  verify `pytest src/scantpaper/tests/test_5_comboboxtext.py` passes.
- [x] 1.2 Port the direct `Gtk.ComboBox`/`Gtk.ComboBoxText` uses in
  `dialog/scan.py`, `layer.py`, `unpaper.py`, `dialog/sane.py`,
  `dialog/save.py`, and `dialog/preferences.py`; verify the
  save-dialog, scan-dialog, and post-processing suites pass.
- [x] 1.3 Run the full suite, remove the combo entries from
  `ALLOWED_DEPRECATIONS`, and verify no combo deprecation warning
  remains.
