# Tasks

## 1. Verified cast deletions

- [x] 1.1 Delete the six redundant `cast("Any", ...)` sites in
      `src/scantpaper/tests/test_canvas.py` (2489, 3171, 3267, 3285,
      4423, 4427) and the seven in
      `src/scantpaper/tests/test_layer.py` (1782, 1820, 1875, 1910,
      1938, 1968, 2003), and run `ruff format` on `test_canvas.py`.
      Verify `ruff check`, `ruff format --check` on both files,
      `ty check .` and `pytest -m "not integration"
      src/scantpaper/tests/test_canvas.py
      src/scantpaper/tests/test_layer.py` are clean.
- [x] 1.2 Delete the single redundant casts in
      `src/scantpaper/conftest.py:89` and
      `src/scantpaper/tests/test_dialog_scan.py:1863`. Verify
      `ruff check`, `ruff format --check` on both, `ty check .` and
      `pytest -m "not integration"
      src/scantpaper/tests/test_dialog_scan.py` are clean.
- [x] 1.3 Retype `call_kwargs: dict[str, Any]` to
      `dict[str, object]` in `src/scantpaper/tests/tool_mocks.py:99`
      and remove that file's unused `Any` import. Verify `ruff check`,
      `ruff format --check` on it, `ty check .` and
      `pytest -m "not integration"
      src/scantpaper/tests/test_save_orchestration.py` are clean.
- [x] 1.4 Verify `python3 dev/check_explicit_any.py` reports 176
      occurrences in 23 files with only `[RATCHET]` advisories and no
      `[FAIL]`, and that `git diff --stat` shows only the five expected
      source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 192 → 176 occurrences, 24 → 23 files, 95 → 80
      cast, 62 → 61 type-argument, 35 bare unchanged, one entry
      deleted and four reduced, with no added or raised entry. Verify a
      clean `python3 dev/check_explicit_any.py` exits 0 with no
      `[RATCHET]` advisory.
- [x] 2.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, zero unexecuted statements, and partial branches at the 73
      and 164 baselines.
- [x] 2.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 2.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.
