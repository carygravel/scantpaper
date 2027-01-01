# Proposal

## Why

The improved explicit-Any gate now reports the one remaining sanctioned
occurrence: `class ConfigDict(dict[str, Any])` at
`src/scantpaper/config.py:186`, recorded as `type-argument: 1` in
`dev/explicit-any-baseline.json`. Retyping the configuration mapping to
`dict[str, object]` retires this final gate entry and makes the empty
baseline truthful, without changing how configuration files are read,
migrated or written.

## What Changes

- In `src/scantpaper/config.py`, change `ConfigDict` to inherit from
  `dict[str, object]` and remove the now-unused `Any` import. Narrow the
  config reads that relied on `Any` propagation in
  `_deserialise_and_migrate()`, `_migrate_threshold_tool()` and
  `_migrate_pdf_compression()`.
- In `src/scantpaper/app_window.py`, cast the `Paper` settings value to
  `dict[str, object]` when calling `remove_invalid_paper()`.
- In `src/scantpaper/tests/test_config.py` and
  `src/scantpaper/tests/test_dialog_scan_sane.py`, add narrow casts for
  nested configuration reads and the two dictionary-to-`ConfigDict` test
  casts.
- Re-record `dev/explicit-any-baseline.json` with `--update`: the gate
  moves from 1 occurrence in 1 file to 0 occurrences in 0 files and the
  baseline becomes `{}`.

No new `Any`, `noqa`, ruff ignore or ty blacklist entries, no dependencies
and no runtime behaviour changes: every edit is an annotation or a cast,
and the existing checks, mutations and lookup order remain intact.

## Capabilities

_This is pure typing/quality-gate work with no user-visible behaviour
change, so `skip_specs: true` is set in `.openspec.yaml` and no capability
specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `src/scantpaper/config.py`, `src/scantpaper/app_window.py`.
- Tests: `src/scantpaper/tests/test_config.py`,
  `src/scantpaper/tests/test_dialog_scan_sane.py`.
- Baseline: `dev/explicit-any-baseline.json` loses its final entry.
- No API, dependency, data-model or user-visible behaviour changes.
