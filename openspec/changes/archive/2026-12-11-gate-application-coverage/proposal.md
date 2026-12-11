# Proposal

## Why

The coverage gate enforces 99% over the whole `scantpaper` package, but it is
an aggregate: one missed statement moves the total by a few thousandths of a
percentage point, so roughly 35 fully unvisited statements fit inside the
current margin. `dev/check_test_coverage.py` audits only test modules, so no
check looks at shipped code line by line. A missed statement can therefore
pass every gate; `src/scantpaper/savethread.py:688` did, and was found only by
inspection after the DjVu layer change.

## What Changes

- Extend `dev/check_test_coverage.py` to audit every shipped module under
  `src/scantpaper` (excluding the test tree) for zero unexecuted statements,
  the same rule the test-code audit already applies.
- Fail when a shipped module is absent from the run data, so a module no test
  imports cannot hide behind the aggregate total.
- Ratchet partial branches in shipped code at the measured baseline of 175,
  in a scope separate from the test-code baseline of 84.
- Run both audits from the existing post-pytest step; keep the aggregate 99%
  gate as the coarse floor and do not add a CI job.
- Update the step name, `AGENTS.md` and the `pyproject.toml` comment to
  describe the two scopes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `test-coverage`: add requirements that shipped application code is audited
  for unexecuted statements and that its partial branches are ratcheted,
  alongside the existing test-code audit.

## Impact

- `dev/check_test_coverage.py` and `dev/tests/test_check_test_coverage.py`
- `.github/workflows/test.yml` (step name only; the step already runs after
  `pytest` in the complete environments)
- `AGENTS.md` and the coverage comment in `pyproject.toml`
- No runtime code, no user-visible behaviour, no dependency changes.
