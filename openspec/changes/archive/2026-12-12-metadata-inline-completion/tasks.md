# Tasks

## 1. Preview mechanics

- [x] 1.1 Confirm `fix-metadata-completion-popup` has landed: the
  delegated-focus check exists in `entry_completion.py` and its real-focus
  popover test passes.
- [x] 1.2 Add preview state that measures the typed text, finds the
  highest-ranked suggestion beginning with it (ignoring case), appends the
  unmatched remainder and selects it; verify unit tests assert the field text
  and the selected range, including a case-insensitive prefix ("jo" ->
  "John Smith", suffix selected) and no double append after repeated changes.
- [x] 1.3 Wire the preview to user insertions only while the entry has
  delegated focus, and keep matching and the popup on the typed text; verify a
  focused entry previews while a dialog constructed with saved metadata does
  not preview it.
- [x] 1.4 Cover the no-preview cases (the best match only contains the typed
  text in the middle, the dialog sets the text itself, no matches) and verify
  the popup still lists a mid-text match.

## 2. Commit, discard and keys

- [x] 2.1 Commit the preview on Enter and let the default action run when no
  popup row is selected, keeping accept-and-consume for a selected row; verify
  the field keeps the completed text and the dialog's default response still
  fires.
- [x] 2.2 Commit the preview when the field loses focus; verify in a mapped
  window that the completed text survives and the cursor moves to its end.
- [x] 2.3 Discard the preview on Escape, dismissing the popup without closing
  the save dialog, and let Backspace or Delete remove a selected preview; verify
  one Escape leaves the dialog open with only the typed text, and a deletion
  leaves the typed text intact.

## 3. Documentation

- [x] 3.1 Extend the README save-dialog bullet to describe the inline preview
  and add a changelog entry; verify both match the delta spec's commit and
  discard rules.

## 4. Verification

- [x] 4.1 Run `pytest` and confirm `entry_completion.py` keeps full coverage
  with no new uncovered or partially covered lines (`python3
  dev/check_test_coverage.py`).
- [x] 4.2 Run `ruff check .`, `ruff format --check .` and `ty check .` and
  confirm none reports a diagnostic.
- [x] 4.3 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive` and `openspec
  validate --archived --no-interactive` and confirm all pass.

## 5. Apply the preview after the keystroke

- [x] 5.1 Defer the preview to a coalesced high-priority idle, cancelling it
  on another insertion, Enter, Escape, focus-out, row acceptance and unmapping;
  verify typing quickly leaves one correct preview and a pending preview is
  dropped when the entry is destroyed.
- [x] 5.2 Add a regression test that collapses the selection after the
  insertion, as `GtkText` does for a keystroke, and assert the preview still
  ends up selected; verify it fails without the deferred preview.
- [x] 5.3 Re-run the group 4 gates after the change and confirm they still
  pass.

## Workflow follow-up

- Archive the change in the commit that ticks the last task, then re-run the
  archived validation.
