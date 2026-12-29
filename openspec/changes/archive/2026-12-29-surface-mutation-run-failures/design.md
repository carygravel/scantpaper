# Design

## Context

See `proposal.md` for the motivation. The scheduled check calls
`python3 dev/run_mutations.py | tee mutation-run.log` with no `shell:` set;
GitHub Actions runs that as `/usr/bin/bash -e {0}`, which has no `pipefail`.
The runner already does the right things: `clean_reports()` removes stale
reports before a run, `run_streaming()` captures the child's combined stdout
and stderr, and `main()` turns a `MutationError` into a `[FAIL]` line plus an
exit code of 2-6. The two gaps are the pipeline that discards that status and
a missing diagnostic for the case where the mutation tool disables itself.

`pytest-gremlins` 1.15.0 (pinned in `dev/mutation-version`) runs the baseline
suite first, then gates mutation testing on a green baseline. When the gate
fails it prints `pytest-gremlins: skipping mutation testing because <reason>`
to stderr from `pytest_sessionfinish` and disables its own session without
changing pytest's exit status. No `coverage/gremlins/gremlins.json` is written,
so the runner currently reports an unreadable report (exit 5) rather than the
red baseline. A red baseline that pytest itself reports as a test failure
exits 1 and is already caught by `_check_result` (exit 4).

The `if: always()` summary and artifact steps already tolerate a missing
`summary.md` and upload `mutation-run.log`, so they need no change.

## Goals / Non-Goals

**Goals:**

- Preserve the runner's exit status through the `tee` pipeline.
- Give a maintainer the runner's `[FAIL]` reason as the job's failure message.
- Keep the always-on log artifact and job summary working on a failed run.
- Cover both behaviours with developer-tooling tests that run without a
  display or the mutation tool.

**Non-Goals:**

- Fixing the flaky `test_process_chain` integration test (the import,
  rotate, unpaper and tesseract pipeline); that is a separate change.
- Changing scores, targets, the pin, the cache, or the runner's exit-code
  numbering.
- Making a failed run green by guarding the issue step on report existence.

## Decisions

### 1. Add `set -o pipefail` to the check step

The run block gains `set -o pipefail` as its first line, before the existing
pipeline. Under `bash -e`, a pipeline then returns the leftmost non-zero
command's status, so a `MutationError` fails step 6 and `if: success()` skips
the issue step. The command is echoed in the step log, making the behaviour
visible to anyone debugging the job.

Alternatives considered:

- `shell: bash` on the step: GitHub runs it as
  `bash --noprofile --norc -eo pipefail {0}`, which also enables `pipefail`
  but changes the shell's startup files and hides the choice from the log.
  More implicit for no gain.
- `exit ${PIPESTATUS[0]}` after the pipeline: brittle with `-e` (the step can
  exit before the check) and ignores a `tee` failure, which should also be
  visible.

### 2. Detect the tool's "skipping mutation testing" notice

Add a `BASELINE_SKIPPED_NOTICE` constant with the stable substring
`skipping mutation testing because`, and check it in `_check_result` before
the generic report handling. On a match, raise `MutationError` with
`EXIT_RUN` and a message naming the skipped baseline, so the `[FAIL]` line
and exit code match a red baseline reported by pytest itself.

Detection-only, not a new `abort_marker` in `run_streaming`: the notice is
emitted at session finish after the baseline, so terminating the child
saves no time and could interrupt report writing on other paths. The runner
already has the text in `CommandResult.output`, so no subprocess changes are
needed.

Alternatives considered:

- Parse the tool's JSON report for a skip reason: there is no report when the
  session is disabled.
- Rely on pytest's exit status alone: gremlins deliberately does not change
  it, so an interrupted baseline can exit 0.

### 3. Leave the issue step's condition alone

Keep `if: success()` and keep `if: always()` on the summary and artifact
steps. With decision 1, success now means what the comment on the issue step
claims. A `hashFiles` guard on `summary.json` was rejected: it would skip the
issue step on any run without a report, turning a failed run into a green
job. The step's own traceback remains a last-resort loud failure.

### 4. Test at the text and verdict boundaries

`dev/tests/test_mutation_workflow.py` reads the workflow file, so add an
assertion for the pipefail line alongside its existing `if: success()`
checks. `dev/tests/test_run_mutations.py` has a `_run` harness that injects a
captured output string, so add a case where a zero exit code plus the skip
notice yields exit 4 and names the baseline. Both tests are fast unit tests;
no display, gremlins install or live worker is needed, and the new runner
branch stays covered for `dev/check_test_coverage.py`.

## Risks / Trade-offs

- [The pinned tool changes its notice wording] -> Match a short, stable
  substring and record the pinned wording in the test; the pin in
  `dev/mutation-version` is the single source of the tool version.
- [A green run can still write no report] -> The issue step still fails
  loudly; deliberately no report-existence guard that would mask it.
- [Weekly runs remain exposed to the flaky process-chain test] -> Out of
  scope here; the job now reports the real reason instead of a misleading
  traceback, and the test fix belongs to a separate change.
- [`tee` itself failing now fails the job] -> Desirable: a lost run log is a
  diagnostic failure, not something to ignore.

## Migration Plan

No data or API migration. The workflow picks up the change on the next
scheduled or manually dispatched run; verify by dispatching once and
checking that a failure is reported at the mutation check step. Rollback is
reverting the `set -o pipefail` line and the runner notice constant.
