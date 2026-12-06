# Tasks

## 1. Suggestion popover

- [ ] 1.1 Replace `entry_completion.py`'s `Gtk.EntryCompletion` with a
  `Gtk.Popover` and a filtered list, keeping the match function and the
  model surface the tests use; verify `pytest
  src/scantpaper/tests/test_09_entry_completion.py
  src/scantpaper/tests/test_dialog_save.py` passes.
- [ ] 1.2 Verify the full suite emits no `EntryCompletion` or
  `Gtk.Entry.set_completion` warning; remove the completion entries from
  `ALLOWED_DEPRECATIONS`.
