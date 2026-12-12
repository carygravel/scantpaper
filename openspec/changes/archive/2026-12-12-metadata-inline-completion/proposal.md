# Proposal

## Why

The save dialog's metadata fields lost their inline completion when the
deprecated `Gtk.EntryCompletion` was replaced by a popover. The popup lists
matches, but the field no longer fills in the rest of the word the user is
typing, so an obvious value still has to be picked from the list. The
`entry-completion` spec still describes inline completion.

## What Changes

- After the user types, append the unmatched remainder of the top-ranked
  suggestion that starts with the typed text and select it, using only
  supported `Gtk.Editable` calls (`insert_text`, `select_region`,
  `delete_text`, `set_position`). A differently-cased typed prefix is replaced
  with the suggestion's own spelling.
- Commit the preview on Enter and when the field loses focus, so what the
  field shows is what gets saved.
- Discard the preview on Escape, which also dismisses the suggestion popup
  instead of closing the save dialog.
- Let typing, Backspace and Delete replace or remove the selected preview
  naturally.
- Never preview text the dialog fills in itself, so a value loaded from the
  configuration is not completed behind the user's back.
- Document the inline completion in README and the changelog.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `entry-completion`: adds an inline-preview requirement and makes the
  existing "Inline completion uses the top-ranked match" scenario true
  again.

## Impact

- Shipped code: `src/scantpaper/entry_completion.py`, and any focus wiring
  the metadata fields need in `src/scantpaper/dialog/save.py`.
- Tests: `src/scantpaper/tests/test_09_entry_completion.py` and the
  save-dialog suite.
- User-visible behaviour: metadata fields complete inline again; Escape
  discards a suggestion instead of closing the save dialog on the first
  press.
- Dependency: builds on `fix-metadata-completion-popup` for the focused-entry
  check and a visible popup.
