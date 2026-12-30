# Tasks

## 1. Dialog selection and stored command

- [ ] 1.1 Make `_update_post_save_hooks()` activate the displayed row `0`
  when the stored command is absent or not eligible, select the stored
  command when it matches an eligible tool, and set `current_psh` to `None`
  when no eligible tool remains; verify with selection, `%o`-filter and
  empty-list tests in `test_file_menu_mixins.py`.
- [ ] 1.2 Make `_save_button_clicked_callback()` store `current_psh = None`
  when no row is active instead of leaving an old command in place; verify
  with a test that saves with an inactive selector.
- [ ] 1.3 Confirm the user-defined-tools edit flow refreshes the selector and
  clears an ineligible stored command; verify with a test around
  `_update_list_user_defined_tools()`.

## 2. Save options and save-thread guard

- [ ] 2.1 Build the post-save option through one helper used by the PDF,
  DjVu, TIFF, text and hOCR save paths, including the key only when the hook
  is enabled and a non-empty string command is stored; verify the existing
  save tests pass and add coverage for disabled and missing-command options.
- [ ] 2.2 Make `_post_save_hook()` read the command with `options.get()` and
  skip without running a command unless it is a non-empty string, logging the
  skip at debug level; verify with fast tests in `test_savethread.py` for
  missing, `None`, empty-string, non-string and valid commands.
- [ ] 2.3 Add an end-to-end regression test that saves a TIFF with the hook
  enabled and no stored command and asserts the file is written and no
  command runs, plus a case where a stored eligible command runs with `%i`
  substituted; verify it fails before the fix with the issue's
  `AttributeError`.

## 3. Documentation and gates

- [ ] 3.1 Add the `4.3.1 (unreleased)` changelog entry crediting issue #140
  and documenting the post-save command selection and skip behaviour in
  README.md; verify Markdown lines are wrapped at 80 characters.
- [ ] 3.2 Run `ruff format --check .`, `ruff check .`, `ty check .`, the full
  `pytest` run, the fast lane `pytest -m "not integration"`, and
  `python3 dev/check_test_coverage.py`; verify no new uncovered or partial
  lines and no skipped-to-pass regressions.
- [ ] 3.3 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive` and
  `openspec validate --archived --no-interactive`; verify all pass.

## Workflow follow-up

- Confirm with the maintainer whether to adopt PR #142's commit or land the
  change directly; close or supersede the PR accordingly.
- Archive this change with `openspec archive` in the commit that ticks the
  last task, then re-run the archived validation.
