# Proposal

## Why

Nine deprecation warnings come from `Gtk.ComboBox` and
`Gtk.ComboBoxText`. `Gtk.DropDown` with `Gtk.StringList` exists at the
GTK 4.6 floor and is the supported replacement.

## What Changes

- Reimplement `comboboxtext.py` on `Gtk.DropDown` + `Gtk.StringList`,
  keeping `append_text`, `prepend_text`, `insert_text`, `remove`,
  `remove_all`, `set_active`, `get_active`, `get_active_text`, the
  index/text columns, and the `changed` signal.
- Port the direct `Gtk.ComboBoxText` uses in `dialog/scan.py`,
  `layer.py`, `unpaper.py`, `dialog/sane.py`, `dialog/save.py`, and
  `dialog/preferences.py`.
- Remove the combo entries from `ALLOWED_DEPRECATIONS`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the application SHALL not use the deprecated
  combo widgets, and the warning allowlist SHALL drop those entries.

## Impact

- Shipped code: `comboboxtext.py`, `dialog/scan.py`, `layer.py`,
  `unpaper.py`, `dialog/sane.py`, `dialog/save.py`,
  `dialog/preferences.py`.
- Tests: the combo, save-dialog, scan-dialog, and post-processing suites.
- Dependencies: none.
- User-visible behaviour: none intended.
