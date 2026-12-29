# Tasks

## 1. Fail the job at the check step

- [x] 1.1 Add `set -o pipefail` as the first line of the "Run the mutation
  check" step in `.github/workflows/mutation-check.yml`, keeping the existing
  `python3 dev/run_mutations.py | tee mutation-run.log` pipeline; verify the
  run block still logs the whole command and that no other step changes.
- [x] 1.2 Add a workflow test to `dev/tests/test_mutation_workflow.py` that
  asserts the check step enables pipefail while the issue step keeps
  `if: success()`; verify with `pytest dev/tests/test_mutation_workflow.py`.

## 2. Name a skipped baseline

- [x] 2.1 Add the `BASELINE_SKIPPED_NOTICE` constant and detect it in
  `_check_result` in `dev/run_mutations.py`, raising `MutationError` with
  `EXIT_RUN` and a message naming the skipped baseline; verify with
  `ruff check dev/run_mutations.py` and
  `ruff format --check dev/run_mutations.py`.
- [x] 2.2 Add a unit test to `dev/tests/test_run_mutations.py` for a
  successful exit code combined with the tool's skip notice, asserting exit
  code 4 and a `[FAIL]` message that names the baseline; verify with
  `pytest dev/tests/test_run_mutations.py`.
- [x] 2.3 Extend the failure-mode paragraph in `CONTRIBUTING.md` to say the
  runner names a skipped baseline; verify with
  `pytest src/scantpaper/tests/test_markdown_line_length.py`.

## 3. Integration checks

- [x] 3.1 Run `pytest -m "not integration"`, `ruff check .`,
  `ruff format --check .`, `ty check .` and
  `python3 dev/check_test_coverage.py`; verify there are no new diagnostics
  and no newly uncovered or partially covered lines.
- [x] 3.2 Run the OpenSpec and workflow gates:
  `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `python3 dev/check_generated_instructions.py` and
  `python3 dev/check_change_archive.py`; verify each exits zero.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, then dispatch the
  scheduled mutation workflow once to confirm a failure is reported at the
  mutation check step with the runner's `[FAIL]` reason.
