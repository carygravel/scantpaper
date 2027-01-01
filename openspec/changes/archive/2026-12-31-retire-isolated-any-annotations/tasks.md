# Tasks

## 1. Isolated annotation swaps

- [x] 1.1 Retype `src/scantpaper/canvas.py:1400` as
      `dict[str, object]`, add the `Iterator` type-only import, add the
      `Iterator[tuple[object, object]]` narrow cast at line 1440 and drop
      the unused `Any` import. Verify `ruff check`, `ruff format --check`
      on the file, `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.2 Retype `src/scantpaper/doc_policy.py:210` as
      `Mapping[str, object]`, add the `Mapping` type-only import, add the
      three `cast("str", ...)` narrow casts at 222, 224 and 236 and drop
      the unused `Any` import. Verify `ruff check`, `ruff format --check`
      on the file, `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.3 Retype `src/scantpaper/page.py:1110,1149` as
      `dict[str, object]`, add the `TextIO` type-only import, add the
      `cast("TextIO | None", ...)`, the `opts` local and the
      `cast("str", opts["compression"])` narrow casts, then drop the
      unused `Any` import. Verify `ruff check`, `ruff format --check` on
      the file, `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.4 Retype `src/scantpaper/tests/test_frontend_image_sane.py:769`
      as `object`, drop the unused `Any` import, and add the double cast
      `cast("dict[str, object]", cast("object", options))` at the
      `_boxed_text` caller in `src/scantpaper/tests/test_canvas.py:3096`.
      Verify `ruff check`, `ruff format --check` on both files,
      `ty check .` and `pytest -m "not integration"` are clean.

## 2. Advisory check

- [x] 2.1 Verify `python3 dev/check_explicit_any.py` reports 30
      occurrences in 5 files with only `[RATCHET]` advisories for the four
      affected baseline files, no `[FAIL]`, and that `git diff --stat`
      shows only the five edited modules so far.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 35 → 30 occurrences, 9 → 5 files, 0 cast,
      30 type-argument and 0 bare, with four entries deleted and none
      reduced, added or raised. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.
- [x] 3.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, zero unexecuted statements, and partial branches at the 73
      and 164 baselines.
- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 3.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.
