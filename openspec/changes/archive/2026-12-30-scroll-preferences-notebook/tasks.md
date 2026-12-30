# Tasks

## 1. Scroll the notebook pages

- [x] 1.1 Add integration tests in `test_preferences_dialog.py` asserting both
  notebook pages are `Gtk.ScrolledWindow` with horizontal `NEVER` and
  vertical `AUTOMATIC` policy, whose child boxes keep
  `valign=Gtk.Align.START` and no vertical expansion; verify they fail
  before 1.3 and pass after it.
- [x] 1.2 Update `_preferences_general_page()` to return the scrolled
  window's child box; verify the two existing natural-height tests still
  pass with `pytest src/scantpaper/tests/test_preferences_dialog.py`.
- [x] 1.3 In `PreferencesDialog.__init__`, append a `Gtk.ScrolledWindow` for
  each of the two page boxes, keeping the boxes unchanged, the notebook
  `vexpand` and the tab labels; verify 1.1's tests pass and no new
  translatable string appears in `git diff`.
- [x] 1.4 Add a real-layout test that presents the dialog on each page in a
  short window and asserts `vadjustment.get_upper()` exceeds
  `get_page_size()` and the bottom row is reachable; verify under Xvfb with
  `pytest src/scantpaper/tests/test_preferences_dialog.py`.

## 2. Bound the default height

- [x] 2.1 Add integration tests asserting `get_default_size()` is `(-1, 600)`
  and that presenting the dialog with one configured user-defined tool and
  again with ten yields the same window height, with the extra rows
  reachable by scrolling; verify they fail before 2.2.
- [x] 2.2 Call `set_default_size(-1, 600)` in `__init__` before
  `self.present()`; verify 2.1 passes and the existing tall-window test that
  calls `set_default_size(500, 1000)` still overrides it.
- [x] 2.3 Add a regression test activating **Add a user-defined tool** and
  asserting the dialog height is unchanged and the new entry can be brought
  into view; verify with
  `pytest src/scantpaper/tests/test_preferences_dialog.py`.
- [x] 2.4 Update `README.md` (the Dialogs description) and `changelog.md`
  (4.3.1 unreleased) to state that Preferences pages scroll inside a
  bounded window; verify the wording matches the behaviour and the diff
  touches only those two documentation files.

## 3. Integration checks

- [x] 3.1 Run `pytest` and `python3 dev/check_test_coverage.py`; verify the
  full suite passes, the coverage gate holds, and no uncovered or partially
  covered line regresses.
- [x] 3.2 Run `ruff format --check .`, `ruff check .` and `ty check .`;
  verify each reports no diagnostics.
- [x] 3.3 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `python3 dev/check_change_archive.py` and
  `python3 dev/check_generated_instructions.py`; verify all five pass.

## Workflow follow-up

- Archive the change with `/opsx-archive-change` after review, in the commit
  that ticks its last task; the `dialog-layout` delta then syncs into the
  main spec.
- Verify the archived spec contains the modified scrolling requirement and
  the new bounded-height requirement.
