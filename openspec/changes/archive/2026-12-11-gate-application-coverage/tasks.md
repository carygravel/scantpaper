# Tasks

## 1. Application audit in the coverage script

- [x] 1.1 Add failing tests in `dev/tests/test_check_test_coverage.py` for the
      application scope: `iter_package_modules()` returns the shipped modules
      under an injected root, includes subpackages, excludes any `tests`
      descendant, and is sorted; `audit()` with `label="application"` names
      that scope in its partial-branch error; `main()` runs both audits and
      exits non-zero when the application report has a missing statement or an
      unmeasured module (monkeypatched `load_report` and a temporary
      `--data-file`). Verify the new tests fail against the current script.
- [x] 1.2 Implement in `dev/check_test_coverage.py`: `PACKAGE_ROOT`,
      `PACKAGE_PARTIAL_BRANCH_BASELINE = 175`, `iter_package_modules(root)`, a
      keyword-only `label` on `audit()`, a
      `--package-partial-branch-baseline` option, and a `main()` that runs the
      test audit then the application audit, prints both summaries, and
      returns 1 if either fails. Update the module docstring and `--help` text
      to describe both scopes. Verify 1.1 passes and `ruff check
      dev/check_test_coverage.py dev/tests/test_check_test_coverage.py` and
      `ty check .` are clean.
- [x] 1.3 Run `python3 dev/check_test_coverage.py` against a complete-run
      `.coverage` and confirm it reports 55 application modules, 0 unexecuted
      statements, 175 partial branches (baseline 175) and exits 0.

## 2. CI and developer documentation

- [x] 2.1 Rename the three "Audit test-code coverage" steps in
      `.github/workflows/test.yml` to "Audit coverage" and verify the script
      still runs after `pytest` in `latest`, `stonking` and `resolute`, and
      that no audit step was added to `noble` or `jammy`.
- [x] 2.2 Update the coverage paragraph in `AGENTS.md` and the
      `[tool.coverage.report]` comment in `pyproject.toml` to state that the
      audit covers shipped and test modules, with zero unexecuted statements
      and separate partial-branch baselines. Verify the documented command is
      the one CI runs and that the text names both scopes.

## 3. Integration and quality gates

- [x] 3.1 Run the full `pytest` suite and confirm the 99% coverage gate passes
      with no newly uncovered or partially covered application lines.
- [x] 3.2 Run `python3 dev/check_test_coverage.py` after the complete run and
      confirm both scopes pass, including the 84 and 175 baselines.
- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 3.4 Run `openspec validate --changes --strict --no-interactive`,
      `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.
