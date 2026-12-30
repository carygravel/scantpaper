# Proposal

## Why

Scanning with **Process with user-defined tool** enabled silently skips the
tool (issue #144). The scan dialog shows the first configured tool in its
dropdown, but the dropdown wrapper tracks no active item when the saved
`current_udt` is unset. Scanning stores no command, so the user-defined-tool
postprocessing step is skipped before OCR runs.

The same selector is used by **Tools → User-defined** and is refreshed after
Preferences changes, so the displayed-versus-active mismatch can affect those
paths too. In addition, the scan postprocessing step for a user-defined tool
receives the scan-wide completion callback, allowing scan completion to be
reported when the tool finishes instead of after later steps such as OCR.

## What Changes

- Every user-defined-tool selector makes the tool it displays the active
  selection: a stored matching tool is selected, an absent or stale stored tool
  falls back to the first configured tool, and an empty list clears the stored
  selection.
- Refreshing the user-defined-tool selectors after editing Preferences applies
  the same selection rule.
- Scan options include a user-defined-tool command only when the option is
  enabled and the stored command is a usable non-empty string; an unusable
  command is skipped without error while remaining postprocessing continues.
- The scan's user-defined-tool step no longer receives the scan-wide
  completion callback, so scan completion is reported only after all remaining
  configured postprocessing steps finish.
- Regression tests cover active selection in real dropdowns, stale and empty
  tool lists, the Preferences refresh path, scan option building and the
  completion callback chain. README documents that the tool shown in the scan
  dropdown is the tool that runs.

## Capabilities

### New Capabilities

None. The scan-dialog and tool-dialog selectors and the execution behaviour of
user-defined tools belong to the existing `user-defined-tools` capability.

### Modified Capabilities

- `user-defined-tools`: the selector's displayed tool becomes the stored and
  executed command, unusable commands are skipped safely, and the scan
  postprocessing step no longer finishes the scan before remaining steps.

## Impact

- `src/scantpaper/scan_menu_item_mixins.py`: user-defined-tool selector setup,
  scan option building and scan postprocessing completion.
- `src/scantpaper/edit_menu_mixins.py`: selector refresh after Preferences.
- `src/scantpaper/tools_menu_mixins.py`: user-defined-tool dialog selection.
- `src/scantpaper/document.py`: scan postprocessing option propagation for the
  user-defined-tool step.
- `src/scantpaper/tests/test_scan_menu_item_mixins.py`,
  `src/scantpaper/tests/test_edit_menu_mixins.py`,
  `src/scantpaper/tests/test_document.py` and related integration tests:
  regression coverage.
- `README.md` and `changelog.md`: user-visible selection semantics and the
  4.3.1 entry for issue #144. No new dependency, translatable string or
  configuration key.
