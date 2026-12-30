# Proposal

## Why

Saving with the post-save hook enabled raises
`AttributeError: 'NoneType' object has no attribute 'split'` (issue #140,
PR #142) when no post-save command has been stored yet. The save dialog shows
the first eligible user-defined tool in its dropdown, but the dropdown wrapper
tracks no active item, so saving stores no command and the save thread calls
`.split()` on `None`. The command the user sees is not the command that runs,
and the hook is not skipped when there is no command.

## What Changes

- The save dialog's post-save command dropdown makes the tool it displays the
  active selection when the stored command is absent, and falls back to the
  first eligible tool when the stored command is no longer in the list.
- The stored post-save command is cleared when no eligible tool remains, so a
  stale command cannot run after the tools are edited.
- The save thread skips the post-save hook whenever the options carry no usable
  command (missing key, `None`, empty string or non-string), for every output
  format, instead of calling `.split()` on it.
- Regression tests cover dialog selection, the stale-command case and the
  save-thread skip, including an end-to-end TIFF save with the hook enabled and
  no stored command.

The reporter's description of the hook checkbox as unticked is not reproduced:
an unticked box already skips the hook in the current code. This change fixes
the enabled-hook path; the checkbox wording discrepancy is not changed.

## Capabilities

### New Capabilities

- `post-save-hook`: which user-defined tool runs after a successful save, how
  the save dialog's displayed selection is mapped to the stored command, the
  `%o` eligibility filter, and when the hook is skipped.

### Modified Capabilities

None. `config-loading` keeps its existing normalisation of the boolean setting
and of an unrecognised raw string; `user-defined-tools` covers running tools on
page images, not the post-save hook.

## Impact

- `src/scantpaper/file_menu_mixins.py`: post-save dropdown refresh and option
  building for every save format.
- `src/scantpaper/savethread.py`: `_post_save_hook()` guard.
- `src/scantpaper/tests/test_file_menu_mixins.py`,
  `src/scantpaper/tests/test_savethread.py`, and the save-path tests: new
  regression coverage.
- `changelog.md`: 4.3.1 entry; no new dependency, translatable string or
  configuration key.
