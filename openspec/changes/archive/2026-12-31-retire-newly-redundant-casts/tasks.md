# Tasks

## 1. Verified deletions and cast swaps

- [x] 1.1 Delete the four redundant `cast("Any", ...)` sites in
      `src/scantpaper/tests/test_dialog_scan_sane.py` (2015, 2074,
      5374, 5424) and the one in
      `src/scantpaper/tests/test_docthread.py` (3137). Verify
      `ruff check`, `ruff format --check` on both files, `ty check .`
      and `pytest -m "not integration"
      src/scantpaper/tests/test_dialog_scan_sane.py
      src/scantpaper/tests/test_docthread.py` are clean.
- [x] 1.2 Change the nine `cast("dict[str, Any]", ...)` targets to
      `cast("dict[str, object]", ...)` in
      `src/scantpaper/document.py` (63, 402, 433),
      `src/scantpaper/importthread.py` (583),
      `src/scantpaper/page.py` (1146) and
      `src/scantpaper/savethread.py` (1187, 1465, 1473, 1550).
      Verify `ruff check`, `ruff format --check` on the four files,
      `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.3 Verify `python3 dev/check_explicit_any.py` reports 162
      occurrences in 23 files with only `[RATCHET]` advisories and no
      `[FAIL]`, and that `git diff --stat` shows only the six expected
      source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 176 → 162 occurrences, 23 files unchanged, 80 → 66
      cast, 61 type-argument and 35 bare unchanged, six entries
      reduced, and no added, deleted or raised entry. Verify a clean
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
