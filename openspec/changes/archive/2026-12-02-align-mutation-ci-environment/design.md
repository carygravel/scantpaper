# Design: align-mutation-ci-environment

## Context

`add-mutation-testing` pinned the scheduled workflow to `ubuntu-24.04` and
Python 3.12 for two reasons: the noble machine was the reference developer
environment, and CPython 3.14's fork semantics had not been exercised under
threaded GTK while a mutation tool drives each mutant in a subprocess. The
first concern is a preference; the second was a real unknown and is now
resolved by the manual run.

`test.yml` already runs two jobs on `ubuntu-26.04` (`resolute` and the
`stonking` container job), so the image and its system Python are part of
the project's tested surface. `ubuntu-latest` is also migrating there,
which means leaving the mutation job on 24.04 creates environment drift
between the advisory check and the rest of CI.

## Decisions

### Use the resolute image and its system Python

The workflow switches to `runs-on: ubuntu-26.04` and its system Python
3.14. The interpreter guard changes from `(3, 12)` to `(3, 14)` and stays:
if GitHub changes the image contents or the image alias moves, the job
fails before producing a score from an unrecorded interpreter.

The system interpreter is used rather than `actions/setup-python` because
the suite imports distribution GTK, SANE and Tesseract bindings from
`/usr/lib/python3/dist-packages`; a separately installed CPython would not
see them.

### Keep one canonical environment

The report already records the tool, Python, OCRmyPDF and Ghostscript
versions. The workflow keeps installing the distribution packages from the
Ubuntu archive, not the PPA, so the advisory check is not coupled to
Launchpad access the way the `resolute` job is. Scores remain comparable
only within one recorded environment, and the first run on the new image
establishes the baseline.

### Do not rewrite the archived decision

`openspec/changes/archive/2026-12-02-add-mutation-testing/design.md` stays
as the record of what was decided and verified at that time. This change
supersedes its CI-environment choice and states why.

## Risks / Trade-offs

- **A package is missing from the 26.04 archive** → the first
  `workflow_dispatch` fails at the install step. The package list mirrors
  the `latest` job; if one is absent, the fix is to add its source, not to
  fall back to the old image silently.
- **Python 3.14 changes a test's timing** → the mutant timeout stays
  configuration, not code. A target dominated by timeouts is a manifest
  adjustment, as the original follow-up already notes.
- **Scores move without the code changing** → expected. The comparison is
  within one recorded environment, and the new report names 3.14.

## Migration Plan

1. Update the workflow, its test and the contributor documentation.
2. Verify the workflow file parses, the workflow tests pass, and the
   Markdown checks pass.
3. Push the branch and run `workflow_dispatch` once to confirm package
   availability on 26.04 and record the first 3.14 baseline.
4. Record the new baseline from that run before comparing later scores.
