# Proposal

## Why

Run #5 of the scheduled mutation report failed with
`FileNotFoundError: mutation-report/summary.json` in the rolling-issue step,
which hid the real cause. The check step pipes
`python3 dev/run_mutations.py` through `tee` under `bash -e` without
`pipefail`, so the runner's non-zero exit was discarded, `if: success()`
stayed true, and the issue step read a report the runner had deliberately
cleared. The trigger was a normal, expected failure mode: a flaky
integration test of the import/rotate/unpaper/tesseract process chain made
the baseline red, so the mutation tool skipped the run and wrote no report.

## What Changes

- The mutation check step fails with the runner's own exit code even when its
  output is piped to `tee`, so the job fails at the step that knows why.
- The rolling-issue step no longer runs after a failed mutation check; the
  always-on job summary and artifact steps keep publishing the run log and
  the "did not produce a summary" note.
- The runner names a red or interrupted baseline as the cause when the tool
  skips mutation testing, instead of only reporting a missing report file.
- Regression tests pin both behaviours in the developer-tooling test suite.

No change to survivor scoring, the target manifest, the tool pin, or the
flaky integration test itself.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `mutation-testing`: the advisory-report requirement gains the observable
  behaviour that a failed run fails the job at the check step, and the
  capability gains a requirement that a failed run names its cause.

## Impact

- `.github/workflows/mutation-check.yml`: the check step's shell pipeline.
- `dev/run_mutations.py`: one more failure notice recognised after the tool
  run; exit codes and report contents are otherwise unchanged.
- `dev/tests/test_mutation_workflow.py`, `dev/tests/test_run_mutations.py`:
  regression tests for the workflow text and the runner's verdict.
- `CONTRIBUTING.md`: the documented failure modes of a local mutation run.
- `openspec/specs/mutation-testing/spec.md`: updated through the delta on
  archive. No shipped application code or end-user behaviour is affected.
