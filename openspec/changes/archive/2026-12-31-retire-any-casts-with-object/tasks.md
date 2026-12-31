# Tasks

## 1. Verified cast-target replacements

- [x] 1.1 Replace the five verified `cast("Any", ...)` targets with
      `cast("object", ...)` in `src/scantpaper/conftest.py` (372, 376),
      `src/scantpaper/page.py` (45) and
      `src/scantpaper/tests/test_canvas.py` (3962, 4124). Verify
      `ruff check`, `ruff format --check` on the three files,
      `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.2 Replace the 20 verified targets in
      `src/scantpaper/tests/test_dialog_scan.py` (1742, 1775, 2606,
      2704, 2800, 2919, 2920) and
      `src/scantpaper/tests/test_dialog_scan_sane.py` (1378, 1429,
      1524, 1550, 1566, 1582, 1600, 1632, 1815, 3201, 3202, 3205,
      3206), removing the unused `Any` import in both files. Verify
      `ruff check`, `ruff format --check` on the two files, `ty check .`
      and `pytest -m "not integration"` are clean.
- [x] 1.3 Replace the three verified targets in
      `src/scantpaper/tests/test_imageview.py` (194, 209) and
      `src/scantpaper/tests/test_layer.py` (1311), removing the unused
      `Any` import in `test_imageview.py`. Verify `ruff check`,
      `ruff format --check` on the two files, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 1.4 Verify `python3 dev/check_explicit_any.py` reports 73
      occurrences in 20 files with only `[RATCHET]` advisories for the
      seven affected files, no `[FAIL]`, and that `git diff --stat`
      shows only the seven expected source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 101 → 73 occurrences, 23 → 20 files, 66 → 38 cast,
      35 type-argument and 0 bare unchanged, three entries deleted and
      four reduced, with no added or raised entry. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.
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
