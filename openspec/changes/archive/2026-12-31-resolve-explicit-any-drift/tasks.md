# Tasks

## 1. Detection and baseline

- [x] 1.1 Add failing unit tests in
      `dev/tests/test_check_explicit_any.py` for source discovery under an
      injected root (only `*.py` under `src/` and `dev/`, skipping
      `__pycache__` and hidden directories), shape classification (bare
      annotation, `Subscript` type argument, `cast("Any", ...)` and
      `cast("dict[str, Any]", ...)`), one count per syntactic site,
      baseline comparison (over-baseline, under-baseline `[RATCHET]`
      advisory, new file, missing baseline), and JSON output. Verify the
      tests fail against the current tree and that
      `pytest -m "not integration" dev/tests/test_check_explicit_any.py`
      selects them in the fast lane.
- [x] 1.2 Implement `dev/check_explicit_any.py` with `ast`-based detection,
      per-file/per-shape counts, `--baseline`, `--json` and `--update`, and a
      `main()` that returns non-zero on a regression or unreadable baseline.
      Verify 1.1 passes and `ruff check dev/check_explicit_any.py
      dev/tests/test_check_explicit_any.py`, `ruff format --check` on both
      files and `ty check .` are clean.
- [x] 1.3 Generate `dev/explicit-any-baseline.json` with `--update` against
      the untouched tree and verify it records the measured shapes (151 cast
      targets, 89 type arguments, 35 bare annotations across 35 files),
      that `python3 dev/check_explicit_any.py` exits 0 with no advisory, and
      that a temporary extra `Any` in a scratch fixture file exits non-zero
      and names the file and shape.

## 2. CI and developer documentation

- [x] 2.1 Add one step running `python3 dev/check_explicit_any.py` beside
      the "Ruff check" and "ty check" steps in each of the three
      `.github/workflows/test.yml` jobs that already run them. Verify the
      workflow parses, the step count per job rises by exactly one, and no
      new job or workflow is added.
- [x] 2.2 Reconcile the wording in `CONTRIBUTING.md` (Type Annotations),
      `openspec/config.yaml` (quality gates), `AGENTS.md` and the README
      Testing section: keep the concrete-type/union/`object` guidance, name
      the new gate and its command, and describe the baseline as the only
      sanctioned exception. Verify the documented command runs as written and
      that no `noqa`, ruff `ignore` entry or ty rule blacklist entry was
      added.

## 3. Integration and quality gates

- [x] 3.1 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, no newly uncovered or partially covered lines appear, and the
      dev-test audit reports zero unexecuted statements with no new partial
      branches.
- [x] 3.2 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 3.3 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.
