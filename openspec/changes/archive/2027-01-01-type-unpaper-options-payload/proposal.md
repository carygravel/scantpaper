# Proposal

## Why

The explicit-Any ratchet stands at 23 sanctioned occurrences in 4 files,
all still option-payload annotations. `unpaper.py` holds 9 of them in
one self-contained GUI options table, and a designed `UnpaperOption`
candidate on a full copy is `ty check`-clean with no new `Any`,
suppressions or behaviour changes. The remaining clusters are larger or
less cohesive (`savethread.py` 11, `window_contract.py` 2,
`docthread.py` 1), so the unpaper table is the next honest increment.

## What Changes

- Add `UnpaperOption`, a `total=False` `TypedDict` under
  `TYPE_CHECKING` in `src/scantpaper/unpaper.py` with the 13 keys the
  option table uses, including recursive `options` entries and the
  gradual `default`/`widget` boundaries.
- Retype `self.options` and the eight `options`/`hashref` parameters in
  `src/scantpaper/unpaper.py` as `dict[str, UnpaperOption]`, and drop
  the now-unused `Any` import.
- Simplify four existing casts that become redundant or disjoint under
  the typed table, add one narrow `cast("str", options[option])` at the
  combobox dynamic-key lookup, and wrap the `fractional` truthiness
  test in `bool(...)` with a `False` default.
- Re-record `dev/explicit-any-baseline.json` with `--update`:
  23 -> 14 occurrences in 4 -> 3 files (0 cast, 14 type-argument,
  0 bare), with the `unpaper.py` entry deleted and no other entry
  changed.

No new `Any`, `noqa`, ruff ignore or ty blacklist entries, dependencies
or runtime behaviour: the declaration, annotations and casts are
typing-only, and the truthiness wrapper preserves the original
semantics. No test changes are needed.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `src/scantpaper/unpaper.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No test, dependency, API, data-model or runtime-logic changes.
