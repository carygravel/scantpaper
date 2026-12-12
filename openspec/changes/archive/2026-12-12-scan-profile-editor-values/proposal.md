# Proposal

## Why

The scan profile editor lists each saved option by name only. A user who opens
**Edit** cannot see what the profile will actually apply without closing the
dialog and applying it, and the rows are untidy: each delete button follows its
label immediately, so the buttons do not line up, and frontend rows show
internal keys such as `paper` and `num_pages` instead of readable labels. The
profile is a summary of settings, so it should read like one.

## What Changes

- Show each backend option's current value next to its title, formatted for its
  type: booleans as On/Off, numbers with the locale's decimal separator and the
  option's unit, translated driver strings through `d_sane`, and multi-value
  options as a comma-separated list.
- Show each frontend option under a human-readable, translatable label
  (**Paper size**, **Number of pages**) with its value; `None` paper renders as
  **Manual** and a page count of `0` renders as **Scan all pages**.
- Lay the rows out in an aligned name/value table inside each existing frame,
  with the remove control at the trailing edge, using the same spacing as other
  dialogs.
- Keep the editor usable when a profile references an option the current device
  no longer exposes: show the raw name and value instead of raising when the
  option descriptor is missing.
- Keep values read-only in this change. Editing a value stays out of scope.
- Correct `README.md`, which currently says the editor lets options be "changed
  or removed"; this change shows them and keeps removal.

## Capabilities

### New Capabilities

- `scan-profile-editor`: the scan profile editor dialog, covering the
  read-only display of backend and frontend option values, the human-readable
  labels, the aligned row layout, and the safe rendering of options that are no
  longer available from the current device.

### Modified Capabilities

None. `scan-profiles` covers saving, applying and persisting profiles; the
editor's presentation was not specified and is owned by the new capability.

## Impact

- `src/scantpaper/dialog/scan.py`: `_build_profile_table()` and new value
  formatting helpers; `_unit_text()` becomes reusable by the module-level
  editor code.
- Tests: `test_dialog_scan.py`, `test_06099_dialog_scan.py` and
  `test_icon_buttons.py` walk the current `ListBox` rows and must follow the new
  grid; new tests cover value formatting, frontend labels and the missing-option
  fallback.
- `README.md`: describe the editor as showing values and removing options.
- Translations: the new msgids **Number of pages**, **On** and **Off**, added
  to the catalogs with the usual fuzzy review workflow. **Paper size** and
  **Scan all pages** already exist in the catalogs and are reused.
- No change to profile storage, the config file format, or how a stored profile
  is applied.
