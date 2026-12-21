# Proposal

## Why

The codebase still carries structure introduced to satisfy pylint's 1000-line
module limit and names, test numbering and comments inherited from the
gscan2pdf Perl transcription. These artifacts obscure current
responsibilities, couple unrelated code through implicit mixin state, and
mislead readers with stale line references and Perl-era metadata.

## What Changes

- Fix the Canvas hOCR header so its `ocr-system` metadata reports the resolved
  application version instead of the literal Perl placeholder
  `$Gscan2pdf::Canvas::VERSION`.
- Remove stale source-line-number comments and docstrings from tests, and
  confirm and delete unused constants left over from earlier refactors.
- Rename numbered legacy test files and numeric test functions to descriptive
  names, and consolidate overlapping legacy/newer test modules where they
  cover the same module.
- Replace size-driven module splits with explicit structure: either give the
  `ApplicationWindow` mixins a declared contract or reorganise them by
  responsibility, and revisit the `BaseDocument`/`Document` split.
- Update legacy widget and module names where they no longer describe the
  GTK4 implementation, without changing user-visible behaviour.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `application-version`: Canvas hOCR export reports the resolved application
  version in its `ocr-system` metadata instead of a hard-coded Perl-era
  placeholder.

## Impact

- Affects `src/scantpaper/canvas.py`, `src/scantpaper/const.py`,
  `src/scantpaper/document.py`, `src/scantpaper/dialog/scan.py`,
  `src/scantpaper/app_window.py`, the mixin modules, and the test suite under
  `src/scantpaper/tests/`.
- No user-visible behaviour changes except the corrected hOCR `ocr-system`
  metadata.
- No new dependencies or public API changes.
