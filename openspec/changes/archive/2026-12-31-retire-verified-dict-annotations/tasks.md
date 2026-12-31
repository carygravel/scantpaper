# Tasks

## 1. Verified annotation replacements

- [x] 1.1 Replace the seven verified `dict[str, Any]` annotations in
      `src/scantpaper/canvas.py` (1361, 1364),
      `src/scantpaper/doc_policy.py` (212),
      `src/scantpaper/document.py` (207, 225, 338) and
      `src/scantpaper/page.py` (951) with `dict[str, object]`; run
      `ruff format` on `document.py`. Verify `ruff check`,
      `ruff format --check` on the four files, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 1.2 Replace the 13 verified annotations in
      `src/scantpaper/savethread.py` (364, 471, 493, 614, 737),
      `src/scantpaper/unpaper.py` (584, 595, 602, 607, 620, 624, 637) and
      `src/scantpaper/window_contract.py` (42), leaving
      `savethread.py:1437` untouched; run `ruff format` on `unpaper.py`.
      Verify `ruff check`, `ruff format --check` on the three files,
      `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.3 Verify `python3 dev/check_explicit_any.py` reports 107
      occurrences in 23 files with only `[RATCHET]` advisories and no
      `[FAIL]`, and that `git diff --stat` shows only the seven expected
      source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 127 → 107 occurrences, 23 files unchanged, 66 cast
      unchanged, 61 → 41 type-argument, 0 bare unchanged, seven
      entries reduced, and no added, deleted or raised entry. Verify a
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
