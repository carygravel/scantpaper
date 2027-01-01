# Tasks

## 1. Dependency mapping annotation and use-site fixes

- [x] 1.1 In `src/scantpaper/window_contract.py`, retype
      `_dependencies: dict[str, Any]` as
      `dict[str, str | bool | None]`, keeping `Any` for `settings`.
      Wrap the five optional truthiness tests in `bool(...)` in
      `file_menu_mixins.py`, `scan_menu_item_mixins.py` and
      `session_mixins.py`. Add `cast` to the `typing` import of
      `tests/test_file_menu_mixins.py` and cast the four concrete test
      assignments in `tests/test_app_window.py` (3) and
      `tests/test_file_menu_mixins.py` (1) to
      `"dict[str, str | bool | None]"`. Verify `ruff check`,
      `ruff format --check` on the six edited files, `ty check .` and
      `pytest -m "not integration"` are clean.

## 2. Advisory check

- [x] 2.1 Verify `python3 dev/check_explicit_any.py` reports 13
      occurrences in 3 files with exactly one `[RATCHET]` advisory for
      `src/scantpaper/window_contract.py` (type-argument 1 below
      baseline 2), no `[FAIL]`, and that `git diff --stat` shows only
      `src/scantpaper/window_contract.py`,
      `src/scantpaper/file_menu_mixins.py`,
      `src/scantpaper/scan_menu_item_mixins.py`,
      `src/scantpaper/session_mixins.py`,
      `src/scantpaper/tests/test_app_window.py` and
      `src/scantpaper/tests/test_file_menu_mixins.py` before the
      baseline update.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect
      the diff: verify 14 -> 13 occurrences, 3 -> 3 files, 0 cast,
      13 type-argument, 0 bare, only the `window_contract.py` entry
      changes from 2 to 1, and no entry is added, deleted or raised.
      Verify a clean `python3 dev/check_explicit_any.py` exits 0 with
      no `[RATCHET]` advisory.

- [x] 3.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage
      gate passes, zero unexecuted statements, and partial branches at
      the 73 and 164 baselines.

- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .`
      and confirm all are clean.

- [x] 3.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are
  satisfied, in the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check
  after the archive.
