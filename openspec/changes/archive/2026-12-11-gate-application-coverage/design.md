# Design

## Context

See `proposal.md` - Why. `dev/check_test_coverage.py` already reads the one
`.coverage` file with `config_file=False`, so coverage.py's default
exclusions (including `if TYPE_CHECKING:`) apply. Its `load_report()` returns
per-module `missing_lines` and `summary.num_partial_branches`, and `audit()`
already fails on a module absent from the run data and on any missing
statement. Only `iter_test_modules()` and the wording of the partial-branch
failure are test-specific.

Measured from the last full run:

- 55 shipped modules under `src/scantpaper`: 0 missing statements, 175
  partial branches.
- 131 test modules under `src/scantpaper/tests` and `dev/tests`: 0 missing
  statements, 84 partial branches.

The script runs after `pytest` in the complete environments (`latest`,
`stonking`, `resolute`); `noble` and `jammy` deliberately do not run it. Both
numbers come from the same data, so the application audit costs no second
test run.

## Goals / Non-Goals

**Goals:**

- Fail on any unexecuted statement in a shipped module, naming the module and
  lines.
- Fail when a shipped module is not measured at all.
- Ratchet shipped partial branches at a baseline separate from the test-code
  baseline.
- One audit step and one exit status, with both scopes summarised.

**Non-Goals:**

- Changing the aggregate `--cov-fail-under=99` gate or the pytest-cov options.
- Adding a CI job; `noble` and `jammy` remain unaudited.
- Changing coverage exclusions, pinning coverage.py, or extending the audit
  to Debian autopkgtest.
- Any runtime code or user-visible behaviour.

## Decisions

### Extend the existing audit script

`dev/check_test_coverage.py` gains a package iterator, a second baseline and
a `label` argument. Reusing `audit()` keeps both scopes on identical rules
and shares the single `load_report()` call.

Alternatives considered:

- **A new `dev/check_package_coverage.py`.** Rejected: it duplicates report
  loading and the unmeasured-module logic, and needs a second CI invocation
  with the same data.
- **A `coverage json | jq` step in CI.** Rejected: it cannot report a module
  that was never imported, and it would be untested shell rather than the
  tested script pattern.
- **Renaming the script.** Rejected for now: it touches CI, `AGENTS.md` and
  its tests for no behavioural gain; the docstring and step name can call it
  the coverage audit.

### Zero tolerance for missing statements

A statement baseline would only grandfather the one line that exposed this
gap. The package currently has 0 missing statements, so the sanctionable
escape hatches stay `if TYPE_CHECKING:` and a reviewed `# pragma: no cover`
(the four existing uses are abstract-style methods in `gobject.py`).

Alternatives considered:

- **A per-file baseline of allowed missing lines.** Rejected: it buys nothing
  at zero and lets future debt accumulate silently.
- **A single global missing-line count.** Rejected: it hides which module
  regressed and still permits churn within the count.

### A separate application partial-branch baseline

`PACKAGE_PARTIAL_BRANCH_BASELINE = 175` sits beside the existing
`PARTIAL_BRANCH_BASELINE = 84`. `audit()` takes a keyword-only label so a
failure reads "application partial branches 176 exceed baseline 175" rather
than calling everything "test". The CLI gets a matching
`--package-partial-branch-baseline` override, mirroring the existing flag.

Alternatives considered:

- **One combined baseline (259).** Rejected: a rise in one scope could be
  offset by a fall in the other, hiding the regression.
- **A JSON baseline with per-file counts.** Rejected: a scalar is the
  established pattern for the test audit and is stable enough; per-file detail
  adds update tooling and review noise without changing the gate's meaning.

### Audit the whole shipped tree, not a curated list

`iter_package_modules(root=PACKAGE_ROOT)` walks `src/scantpaper/**/*.py`,
skips any path containing a `tests` part, and sorts the result. That is the
same set `--cov=scantpaper` measures: subpackages (`scanner/`) and
`conftest.py` included. The `root` parameter keeps the iterator testable
without touching the real tree.

### Keep one step and one exit status

`main()` runs the test audit and the application audit, prints the test
summary first (preserving the familiar line), then the application summary,
and returns 1 if either has errors. The CI step is renamed from "Audit
test-code coverage" to "Audit coverage" in the three complete jobs; no new
step or job is added.

## Risks / Trade-offs

- [The three audit jobs may report different application partial counts] ->
  The statements check is version-independent in these environments (all run
  modern Python on Linux, and the only interpreter-conditional code is the
  3.10/3.11 split). If the partial count diverges, keep the statements audit
  in all three and run the application partial ratchet only in `latest`.
- [A coverage.py release changes statement or branch counting] -> The scalar
  baseline is bumped in a visible one-line change, exactly as the test
  baseline already requires; the failure names the scope and count.
- [A future coverage.py release stops excluding `if TYPE_CHECKING:` by
  default] -> The audit fails loudly on type-only imports. The fix is to name
  the exclusion explicitly in `load_report()` or pin the version, not to add
  a baseline.
- [A genuinely untestable line appears] -> It needs a test or a reviewed
  `# pragma: no cover`, mirroring the no-new-`noqa` rule. The gate never
  accepts an unexecuted line silently.
- [`conftest.py` ships in the package but exists for tests] -> It is measured
  and currently has no missing statements; auditing it is consistent with the
  `scantpaper` package scope.

## Migration Plan

None. The change applies to the developer gate only and leaves runtime code
and stored sessions untouched. Reverting removes the application audit and
restores the test-only script.

## Open Questions

None.
