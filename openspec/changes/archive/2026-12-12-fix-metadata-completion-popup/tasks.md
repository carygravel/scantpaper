# Tasks

## 1. Present the popover while typing

- [x] 1.1 Gate `EntryCompletion._refresh_matches()` on the entry's delegated
  focus (`self.has_focus() or self.get_focus_child() is not None`) instead of
  `self.has_focus()` alone, and verify that typing in a focused entry presents
  the popover.
- [x] 1.2 Add a regression test in `test_09_entry_completion.py` that puts the
  entry in a presented window, calls `grab_focus()`, sets text, pumps the main
  context (the `_pump_until` pattern from `test_app_ui.py`) and asserts
  `_popover.get_visible()`; verify it fails against the old `has_focus()` gate.
- [x] 1.3 Keep the keyboard/row tests honest: stop patching `has_focus` to
  return true for the presentation path, and verify the patched helper is only
  used where it cannot mask the gate.

## 2. Do not list empty suggestions

- [x] 2.1 Filter falsy strings when suggestions are added in
  `EntryCompletion.add_to_suggestions()`, so `set_suggestions()` and the
  constructor paths inherit it; verify with a unit test that `''` is absent
  from `get_suggestions()` and `get_matches()`.
- [x] 2.2 Add a save-dialog test showing a stored `''` suggestion is dropped
  from `update_config_dict()` output on the next save; verify the config list
  contains only non-empty values.
- [x] 2.3 Add a changelog entry under the unreleased version describing the
  restored autocompletion popup and the removed blank suggestion rows.

## 3. Verification

- [x] 3.1 Run `pytest` and confirm the entry-completion module keeps 100%
  coverage with no newly uncovered or partially covered lines (`python3
  dev/check_test_coverage.py`).
- [x] 3.2 Run `ruff check .`, `ruff format --check .` and `ty check .` and
  confirm none reports a diagnostic.
- [x] 3.3 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive` and `openspec
  validate --archived --no-interactive` and confirm all pass.

## 4. Keep the keyboard focus in the field

- [x] 4.1 Make the popover non-modal (`set_autohide(False)`) and its list and
  rows non-focusable, and dismiss it from the focus-out handler in addition to
  Escape, row activation and an empty match list; verify typing continues after
  the popup opens and a row is still activatable.
- [x] 4.2 Add a regression test asserting the window focus stays on the
  entry's delegate while the popup is visible and that a further keystroke
  updates the field and preview; verify it fails with the modal grab.
- [x] 4.3 Re-run the group 3 gates after the change and confirm they still
  pass.

## Workflow follow-up

- Archive the change in the commit that ticks the last task, then re-run the
  archived validation.
