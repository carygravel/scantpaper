# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- `ruff` selects `ALL` and `ANN401` is not in `ignore`, but a stdin probe
  shows it fires only for `def f(x: Any) -> Any`; `dict[str, Any]`,
  `x: Any = None` and `cast("Any", 1)` are clean.
  `ruff check --select ANN401 --no-cache src` passes today.
- `[tool.ty.rules]` has `all = "error"` with only `missing-attribute` and
  `missing-union-attribute` ignored. `ty explain rule` lists 167 rules and
  none bans explicit `Any` (unlike mypy's `disallow_any_explicit`).
  `unsound-assignment` and its siblings only flag `Any` leaking into a
  fully static declared type; `missing-type-argument` pushes bare `dict`
  toward `dict[str, Any]`. `allowed-unresolved-imports` leaves the GTK
  surface as `Unknown`, which is why the two attribute rules stay ignored.
- Current shapes, classified by AST site: 151 cast targets, 89 type
  arguments and 35 bare annotations across 35 files (mostly
  `src/scantpaper/window_contract.py`, added 2026-12-21). The text-level
  counts are 92 `cast("Any", ...)` strings, 149 generic-looking lines and
  38 files importing `Any`; they overlap, so the baseline uses the AST
  counts.
- `dev/check_test_coverage.py` ratchets partial branches at recorded
  baselines and emits a `[RATCHET]` advisory; `dev/check_linters.py` shows
  the JSON/Markdown/human report pattern. Developer-tooling tests live
  under `dev/tests/` and the default `pytest` run collects them.
- The 99% coverage gate measures the shipped package, while
  `dev/check_test_coverage.py` audits both shipped and test code for zero
  unexecuted statements, so a new dev script needs its own fast unit tests.
- AGENTS.md and CONTRIBUTING.md require no new `noqa`, no new entries in
  the ruff `ignore` list or ty rule blacklist, and no new dependencies
  without maintainer agreement.

## Goals / Non-Goals

**Goals:**

- A deterministic, environment-independent answer to "did this change add
  explicit `Any`?", usable locally and in CI.
- A baseline that can only move down, and only by a deliberate edit.
- Zero new lint suppressions, rule blacklist entries and dependencies.

**Non-Goals:**

- Removing or replacing the existing occurrences (a future ratchet).
- Changing ruff/ty configuration, GTK typing or `WindowContract`.
- Inventing spec-level behaviour for a pure tooling change.

## Decisions

### 1. A standalone stdlib check, not another linter

`dev/check_explicit_any.py` uses only `ast`, `argparse`, `json` and
`pathlib`. The pinned `ruff` 0.17.8 and `ty` 1.5.0 (see
`dev/lint-versions`) have no rule that covers the three shapes where the
code uses `Any`, so no configuration flip can produce this gate.

Alternatives considered:

- Enable a mypy/basedpyright `disallow_any_explicit`-style rule. Rejected:
  a new dependency and a second type checker, contrary to the "ruff + ty"
  standardisation recorded in `0cefb32a`, for a check that needs no type
  inference at all.
- A `grep`-based CI step. Rejected: comments, docstrings and the word
  "Any" in prose would churn the count, and it cannot classify shapes or
  produce a per-file baseline.

### 2. AST detection of all three shapes

Walk `*.py` under `src/` and `dev/` (skipping `__pycache__` and hidden
directories), parse with `ast.parse`, and count an occurrence when `Any`
(or `typing.Any`) appears in an annotation expression, or in the string
first argument of a `cast(...)` call. The codebase writes casts with
stringised types (`cast("Any", ...)` and `cast("dict[str, Any]", ...)`),
so annotation-only detection would miss most of the drift. Classify each
hit as a bare annotation, a type argument (inside a `Subscript`), or a
cast target. An occurrence is counted once per syntactic site regardless
of how many `Any` tokens its string contains, so reformatting a cast does
not move the number.

Alternatives considered:

- Count raw `Any` tokens with a regex over the text. Rejected: no shape
  classification, and string/comment false positives.
- Use `git ls-files` to select files. Rejected: a subprocess in a fast
  unit-test path, for a pair of fixed roots that already exclude `build/`,
  `.agents/` and `packaging/`.

### 3. Per-file, per-shape baseline with an advisory ratchet

`dev/explicit-any-baseline.json` records the measured counts keyed by
relative file path and shape. The check exits non-zero when a file's
count for a shape exceeds its recorded value, or when a file not in the
baseline has any occurrence. A drop below the baseline passes and prints
a `[RATCHET]` advisory with the suggested baseline edit, mirroring
`dev/check_test_coverage.py`. Missing or unreadable baseline data exits
non-zero with the underlying error instead of reading as a clean result.

Alternatives considered:

- One global count. Rejected: hides which file regressed and lets a removal
  in one module pay for an addition in another.
- Exact-line fingerprints. Rejected: every unrelated edit that moves a
  line would demand a baseline update.
- Require exact equality with the baseline. Rejected: makes ordinary
  cleanups fail CI until someone edits the baseline in the same commit.

### 4. CI placement

Add one step beside the existing "Ruff check" / "ty check" steps in each
job of `.github/workflows/test.yml` that runs them, so every environment
gets the same stdlib-only answer. No new job, no autopkgtest change, and
no dependence on the optional-tool matrix.

### 5. Documentation describes the sanctioned exception

`CONTRIBUTING.md` keeps the "prefer concrete types, unions and `object`"
rule and names the gate that enforces it, plus the narrow, baseline-backed
exception for existing GTK interop, `cast` targets and polymorphic
dictionaries. `openspec/config.yaml`, `AGENTS.md` and the README Testing
section point at the same command. No rule is disabled and no `noqa` is
added: the escape hatch is data in the baseline, not a suppression.

## Risks / Trade-offs

- [Stringised `cast` targets are easy to miss, leaving a green gate that
  still drifts.] → Unit tests assert detection of every shape, including
  `cast("dict[str, Any]", ...)` and bare `-> Any`, and the initial baseline
  is generated from the current tree and checked against the measured
  counts (151 cast / 89 type-argument / 35 bare across 35 files).
- [A baseline edit can waive a new occurrence.] → It is a deliberate,
  reviewable diff like the ANN and ty ratchets; CI output names the files
  and shapes that changed.
- [A new dev script adds statements to the developer-tooling coverage
  audit, which requires zero unexecuted statements and ratchets partial
  branches.] → Keep the script small, deterministic and stdlib-only, with
  `dev/tests/test_check_explicit_any.py` covering every branch; confirm
  `python3 dev/check_test_coverage.py` after a complete `pytest` run.
- [A future ruff or ty release adds an explicit-Any rule.] → The script and
  step can be retired by one deleting commit; the baseline is not tied to
  any tool version.
- [Documented "no Any" wording contradicts a sanctioned baseline.] → The
  wording is updated in the same change as the gate, so docs, config and
  CI agree from the first commit.

## Migration Plan

- Land script, baseline, tests, CI step and docs in one reviewable
  sequence, with the baseline generated from the untouched tree.
- No runtime code ships, so rollback is reverting the CI step and script;
  the baseline simply disappears with them.
- Later cleanups remove occurrences and lower the baseline; the `[RATCHET]`
  advisory supplies the suggested edit each time.

## Open Questions

- Which of the 92 `cast("Any", ...)` sites to retire first, once the gate
  is in place. A future ratchet; it does not change this approach or the
  task breakdown.
