# Tasks

## 1. Selector active selection and refresh

- [x] 1.1 Make `_add_udt_combobox()` activate the displayed row: when rows
  exist, activate row 0 and then select the stored command only when it is not
  `None` and matches a row; when no rows exist, leave no active tool and clear
  the stored selection. Verify with real-`DropDown` integration tests in
  `test_scan_menu_item_mixins.py` covering absent/null selection, a matching
  stored tool, a stale stored tool and an empty list.
- [x] 1.2 Apply the same selection rule in `_update_list_user_defined_tools()`
  after refilling the scan and Tools selectors, including clearing the stored
  selection when the tool list is empty. Verify with real-`DropDown` refresh
  tests in `test_edit_menu_mixins.py` that a stale selection falls back to the
  first tool and an empty list has no active tool or stored command.
- [x] 1.3 Add a regression test that confirms the scan and Tools dialogs store
  the displayed tool as `current_udt` (including the no-stored-selection case
  from issue #144) and that the Tools dialog applies that tool. Verify the new
  tests fail before the selector changes and pass after them.
- [x] 1.4 Update README's user-defined-tool documentation to state that the
  tool shown in the selector is the tool used, and add the 4.3.1 changelog
  entry for the selector fix crediting issue #144. Verify README and changelog
  lines wrapped at 80 characters.

## 2. Scan options and postprocessing completion

- [x] 2.1 Build the scan `udt` option only when the scan user-defined-tool
  option is enabled and `current_udt` is a non-empty string; log and omit the
  option for missing, null, empty or non-string values while leaving OCR and
  other postprocessing options intact. Verify with tests in
  `test_scan_menu_item_mixins.py` for enabled with a usable command, disabled
  with a stored command, and each unusable value.
- [x] 2.2 Remove `finished_callback` from the copied options passed to
  `user_defined()` by `_post_process_udt()` so the tool request cannot report
  scan completion. Verify with tests in `test_document.py` that the callback is
  absent from the tool request, that a tool followed by OCR reports completion
  only once after OCR, and that a tool-only scan completes once through the
  postprocessing chain.
- [x] 2.3 Add an integration regression test reproducing issue #144: with one
  configured tool, `current_udt` unset and the scan UDT option enabled, a scan
  selects that tool and runs it before OCR rather than silently skipping it.
  Verify the test fails before the fix and passes after it.
- [x] 2.4 Document in README's user-defined-tool section that an enabled
  scan tool runs before OCR and that scan completion is reported after the
  remaining postprocessing steps; extend the changelog entry with the
  completion fix. Verify documentation lines are wrapped at 80 characters.

## 3. Full verification

- [x] 3.1 Run `ruff format --check .`, `ruff check .`, `ty check .`, the full
  `pytest` suite, the fast lane `pytest -m "not integration"`, and
  `python3 dev/check_test_coverage.py`; verify all pass and no new uncovered or
  partially covered lines remain.
- [x] 3.2 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive` and
  `openspec validate --archived --no-interactive`; verify all pass.

## Workflow follow-up

- Archive this change with `openspec archive` in the commit that ticks the
  last task, then re-run the archived validation.
