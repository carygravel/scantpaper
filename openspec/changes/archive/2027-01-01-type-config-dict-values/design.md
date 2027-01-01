# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Current baseline has one entry:
  `src/scantpaper/config.py: {"type-argument": 1}`, from
  `class ConfigDict(dict[str, Any])`.
- Changing only `ConfigDict` to `dict[str, object]` in a scratch copy
  produced 22 `ty` diagnostics across four files: 10 in `config.py`, 1 in
  `app_window.py`, 9 in `tests/test_config.py` and 2 in
  `tests/test_dialog_scan_sane.py`.
- A full candidate with the narrow casts below is clean on a scratch copy:
  4 files changed (+35/-27), 0 `ty` diagnostics, `ruff check` and
  `ruff format --check` clean on the touched files, and 1393 fast tests
  passing.
- On that copy `check_explicit_any.py` reports 0 occurrences in 0 files
  with one `[RATCHET]` advisory for `config.py` (type-argument 0 below
  baseline 1); `--update` writes `{}`.

## Goals / Non-Goals

**Goals:**

- Remove the final explicit-`Any` baseline entry by making `ConfigDict`
  values `object`.
- Preserve every runtime check, mutation, lookup order and cast result.
- Keep all test edits annotation/cast-only, with existing assertions intact.

**Non-Goals:**

- Introducing a full `TypedDict` or typed key schema for configuration.
- Changing `ConfigDict` warning behaviour, JSON loading, migration rules or
  runtime validation.
- Extending the explicit-Any gate to further AST syntax forms.
- Touching configuration values not required by the `object` retyping.

## Decisions

### 1. Inherit from `dict[str, object]`

`ConfigDict` remains a mutable `dict` subclass with its `load_warnings`
attribute; only its value type changes from `Any` to `object`. The
configuration is heterogeneous JSON data with dynamic keys, so a complete
`TypedDict` would be large and would compete with the existing runtime
normalisation code. `Mapping` would lose the mutation operations callers
use.

### 2. Narrow at each validated read

- In `_deserialise_and_migrate()`, bind
  `device_list = config.get("device list")`, keep the existing
  `isinstance(..., list)` and non-empty/first-dict checks, then cast the
  list to `list[dict[str, object]]` for the existing
  `SimpleNamespace(**x)` conversion.
- Bind `offset = config.get("datetime offset")`, keep the list and
  `TIMEDELTA_FIELDS` length checks, cast the validated list to `list[int]`
  and read the four fields from that local.
- In `_migrate_threshold_tool()`, cast `config.get("version")` to
  `str | None` for `_version_tuple()`.
- In `_migrate_pdf_compression()`, keep the membership test on the raw
  value and cast the successfully matched key to `str` for dictionary
  indexing; this preserves the existing behaviour for non-string values.
- In `app_window.py`, cast the `Paper` settings value to
  `dict[str, object]` for `remove_invalid_paper()`.

These casts state the shapes the existing code already assumes; they do
not add or remove runtime checks.

### 3. Keep test casts explicit

In `tests/test_config.py`, cast nested profile, scan-options and
device-list reads to the exact mappings/lists the assertions inspect, and
wrap the two dictionary-to-`ConfigDict` test casts in
`cast("ConfigDict", cast("object", ...))` to satisfy dict invariance, as
existing tests already do for `write_config`. In
`tests/test_dialog_scan_sane.py`, cast `default-scan-options` to
`dict[str, object]` at the membership assertion and `Profile`
constructor call.

### 4. Lower the baseline last

Run `python3 dev/check_explicit_any.py --update` only after the source and
test edits pass type checking, so the expected diff removes the
`config.py` entry and leaves `{}`. Verify the clean gate exits 0 with no
ratchet advisory and no other file entry changed.

## Risks / Trade-offs

- [Casts could hide an unexpected config value shape.] → Every cast mirrors
  the shape the previous `Any` handling and runtime checks accepted; the
  full test suite and coverage audit remain mandatory.
- [Local device-list/timedelta variables could change lookup timing.] →
  Both locals are read where the original first read occurred, the mapping
  is a plain dict and no mutation occurs between the checked accesses.
- [Test casts could weaken assertions.] → Casts are annotation-only and
  all existing value assertions remain unchanged.
- [Other type-expression syntax remains outside the gate.] → Documented as
  a non-goal; this change only retires the known class-base occurrence.

## Migration Plan

- Land the source, test and empty-baseline changes as one reviewable
  ratchet; rollback is reverting those four files and re-running
  `--update`.
- There is no runtime, configuration file or data migration.
