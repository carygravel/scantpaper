# Proposal

## Why

When a scan profile is active and the user changes a scan option, or the
device reloads its options, the dialog clears the internal active profile but
the profile selector keeps showing the old profile name. The selector then
claims a profile is active when it is not, and re-selecting that same profile
may not re-apply it because the visible selection never changed.

## What Changes

- Give the profile selector a visible **No profile** row and show it whenever
  no profile is active, including after a manual option change and after an
  option reload.
- Make clearing the profile select that row, and make selecting the row clear
  the profile rather than treating its text as a stored profile name.
- Keep the profile's internal state and the saved default profile unchanged
  when an option reload silently resets the selector.
- Extend the `ComboBoxText` compatibility wrapper with an optional placeholder
  row that represents "no selection" for a `Gtk.DropDown`.
- Update the affected tests and the translation catalogs for the new visible
  string.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `scan-profiles`: add a requirement that the selector visibly reflects the
  active profile or the no-profile state, and clears when a scan option
  changes. A profile name shown in the selector SHALL match the stored active
  profile.

## Impact

- `src/scantpaper/comboboxtext.py`: optional placeholder row over
  `Gtk.DropDown`, with `None` mapping to the placeholder.
- `src/scantpaper/dialog/scan.py`: create the profile selector with the
  placeholder row, clear to it, and keep it truthful when a profile is removed.
- `src/scantpaper/dialog/sane.py`: synchronise the selector when an option
  reload silently clears the active profile.
- Tests: combobox wrapper, scan-dialog profile selection, and profile
  save/edit/remove suites; assertions on selector row counts gain one row.
- Translations: one new user-visible string, **No profile**.
- No new dependencies and no deprecated GTK APIs.
