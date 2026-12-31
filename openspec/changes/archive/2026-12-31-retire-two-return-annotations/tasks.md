# Tasks

## 1. Verified return annotations

- [x] 1.1 Change only the **return** annotation of `extract_metadata`
      in `src/scantpaper/doc_policy.py:210` and of
      `prepare_output_metadata` in `src/scantpaper/savethread.py:1437`
      from `dict[str, Any]` to `dict[str, object]`, leaving both
      parameter annotations untouched. Verify `ruff check`,
      `ruff format --check` on the two files, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 1.2 Verify `python3 dev/check_explicit_any.py` reports 105
      occurrences in 23 files with only `[RATCHET]` advisories for
      `doc_policy.py` and `savethread.py`, no `[FAIL]`, and that
      `git diff --stat` shows only the two expected source files so far.

## 2. Baseline and quality gates

- [x] 2.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 107 → 105 occurrences, 23 files unchanged, 66 cast
      unchanged, 41 → 39 type-argument, 0 bare unchanged, two entries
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
