# Proposal

## Why

The explicit-Any gate reports a clean empty baseline, yet one explicit `Any`
remains in the tree: `class ConfigDict(dict[str, Any])` at
`src/scantpaper/config.py:186`. The checker only inspects function/return
annotations, annotated assignments and `cast("...Any...", ...)` calls, so
class bases are a blind spot. The gate should catch this occurrence and any
future `Any` added to a class base so the baseline truthfully represents the
remaining sanctioned uses.

## What Changes

- In `dev/check_explicit_any.py`, treat class bases as annotation-like type
  expressions in `_annotations()` so `_any_sites()` classifies `Any` in a
  class base with the existing shapes (`type-argument` inside a subscript,
  `bare` otherwise).
- Add focused tests in `dev/tests/test_check_explicit_any.py` covering
  `class C(dict[str, Any])` and `class D(Any)`.
- Re-record `dev/explicit-any-baseline.json` with `--update`: the gate moves
  from 0 occurrences in 0 files to 1 occurrence in 1 file, adding only
  `src/scantpaper/config.py` with `type-argument: 1` to sanction the
  pre-existing class base until a dedicated ratchet retires it.

No new `Any`, no `noqa`, no ruff ignore or ty blacklist entry, no dependencies
and no runtime behaviour changes. Fixing `ConfigDict` is deliberately left
for a follow-up ratchet.

## Capabilities

_This is developer-tooling work with no user-visible behaviour change, so
`skip_specs: true` is set in `.openspec.yaml` and no capability specs are
created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Developer gate: `dev/check_explicit_any.py`.
- Tests: `dev/tests/test_check_explicit_any.py`.
- Baseline: `dev/explicit-any-baseline.json` gains one entry for
  `src/scantpaper/config.py`.
- No shipped application code, API, dependency or runtime behaviour changes.
