# Tasks

## 1. `UnpaperOption` declaration and annotations

- [x] 1.1 In `src/scantpaper/unpaper.py`, import `TypedDict` under the
      existing `TYPE_CHECKING` block and add the `UnpaperOption`
      `TypedDict` (`total=False`) with the 13 fields and docstring from
      `design.md`. Verify `ruff check`, `ruff format --check` on the
      file, `ty check .` and `pytest -m "not integration"` are clean.

- [x] 1.2 Retype `self.options` and the eight `options`/`hashref`
      parameters as `dict[str, UnpaperOption]`, drop the unused `Any`
      import, remove the three `dict[str, dict[str, object]]` casts and
      the redundant `float` step cast, add
      `cast("str", options[option])` in `_combobox_set_option`, and
      wrap the `fractional` lookup in `bool(...)` with a `False`
      default. Run `ruff format src/scantpaper/unpaper.py` as needed,
      then verify `ruff check`, `ruff format --check`, `ty check .` and
      `pytest -m "not integration"` are clean.

## 2. Advisory check

- [x] 2.1 Verify `python3 dev/check_explicit_any.py` reports 23
      occurrences in 4 files with exactly one `[RATCHET]` advisory for
      `src/scantpaper/unpaper.py` (type-argument 0 below baseline 9),
      no `[FAIL]`, and that `git diff --stat` shows only
      `src/scantpaper/unpaper.py` before the baseline update.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect
      the diff: verify 23 -> 14 occurrences, 4 -> 3 files, 0 cast,
      14 type-argument, 0 bare, the `unpaper.py` entry deleted, and no
      entry reduced, added or raised. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.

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
