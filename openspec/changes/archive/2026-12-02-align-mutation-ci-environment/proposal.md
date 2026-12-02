# Proposal: align-mutation-ci-environment

## Why

The scheduled mutation check runs on `ubuntu-24.04` with Python 3.12. That
choice was made before the tool had ever run here: the recorded rationale
was to avoid unverified CPython 3.14 fork behaviour under threaded GTK.
The concern is now cleared. A full suite and a real 216-mutant run against
`src/scantpaper/savethread.py` completed on Python 3.14.10, and the runner's
coverage pre-scan, subprocess execution and report all behaved normally.

Keeping the check on a two-release-old image has costs. `ubuntu-latest` is
migrating to 26.04, the `resolute` and `stonking` jobs already use 26.04,
and the noble job exists specifically to validate the PPA's system
packages. A canonical mutation baseline should sit on the newest supported
distribution rather than an image that no other job treats as current.

## What Changes

- Run `.github/workflows/mutation-check.yml` on `ubuntu-26.04` and assert
  its system Python 3.14 in the interpreter guard, so the recorded
  environment cannot drift silently.
- Update the workflow comment and
  `dev/tests/test_mutation_workflow.py` to match the new pin.
- Document the CI environment in `CONTRIBUTING.md` next to the local
  mutation instructions, including the rule that scores are compared only
  within one recorded environment.
- No change to the runner, the manifest, the pin, the report format or any
  shipped code.

## Impact

- Developer tooling only; the application, its dependencies and the
  required test gate are untouched.
- The existing mutation scores are not comparable with the new
  environment. The first run on 26.04 establishes a new baseline; the
  archived `add-mutation-testing` score is historical.
