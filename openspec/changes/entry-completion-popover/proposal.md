# Proposal

## Why

Eight deprecation warnings come from `Gtk.EntryCompletion` and
`Gtk.ListStore`. `Gtk.EntryCompletion` has no direct replacement at any
GTK 4 version, so the metadata suggestion popup needs a small custom
implementation.

## What Changes

- Replace `entry_completion.py`'s `Gtk.EntryCompletion` with a
  `Gtk.Popover` anchored to the entry and a filtered list, keeping the
  match function and the model surface the tests use.
- Remove the entry-completion entries from `ALLOWED_DEPRECATIONS`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the application SHALL not use the deprecated
  entry-completion widget, and the warning allowlist SHALL drop those
  entries.

## Impact

- Shipped code: `entry_completion.py`, and the metadata fields that use
  it in `dialog/save.py`.
- Tests: `test_09_entry_completion.py` and the save-dialog suite.
- Dependencies: none.
- User-visible behaviour: the suggestion list keeps its matching and
  selection behaviour.
