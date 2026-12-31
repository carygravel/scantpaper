# Proposal

## Why

`CONTRIBUTING.md`, `openspec/config.yaml` and the archived
`enable-ann-type-annotations` change all state that the codebase is
type-annotated without `typing.Any`, but nothing enforces it: ruff's
`ANN401` only rejects a bare `Any` in a `def` parameter or return
annotation, and ty 1.5.0 has no "disallow explicit Any" rule. Roughly
316 explicit `Any` occurrences across 38 Python files (mostly
`cast("Any", ...)`, `dict[str, Any]` and the `WindowContract` attributes)
appeared while the ty rule blacklist was ratcheted to `all = "error"`,
and every gate stayed green. The convention needs a deterministic check
so the drift stops without another mass refactor.

## What Changes

- Add `dev/check_explicit_any.py`: a read-only, deterministic check that
  finds explicit `typing.Any` usage in the tracked Python sources
  (`src/`, `dev/`) and reports it by file and shape (bare annotation,
  type argument, `cast` target), with JSON and human output.
- Record today's findings as a baseline in `dev/explicit-any-baseline.json`
  and fail only on new occurrences above it, so a removal ratchets the
  baseline down deliberately. This follows the ANN-code and ty-rule
  ratchets already used in this repository.
- Add the check as a CI step in `.github/workflows/test.yml`, next to the
  existing ruff/ty gates, and add `dev/tests/test_check_explicit_any.py`
  covering detection, categories, baseline comparison and failure output.
- Reconcile the wording in `CONTRIBUTING.md` (Type Annotations),
  `openspec/config.yaml`, `AGENTS.md` and `README.md`: the baseline
  occurrences are sanctioned until retired, and new ones are rejected by
  the gate. No `noqa`, no new ignore entry, no new dependency.

There is no user-visible behaviour change; this is developer tooling, CI
infrastructure and documentation.

## Capabilities

_This change is pure tooling/code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- New developer tooling: `dev/check_explicit_any.py`,
  `dev/explicit-any-baseline.json`, `dev/tests/test_check_explicit_any.py`.
- CI: one step in each job of `.github/workflows/test.yml` that runs the
  ruff and ty gates, with no new job and no new workflow.
- Documentation: `CONTRIBUTING.md`, `AGENTS.md`, `README.md`, and the
  quality-gates line in `openspec/config.yaml`.
- No runtime code, no user-visible behaviour, no dependency changes.
