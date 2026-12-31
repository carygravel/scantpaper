# Proposal

## Why

Ten more occurrences of the 211 in the baseline are replaceable with
honest `object`-based types, verified on a full copy of the source tree so
cross-file imports resolve to the modified files. This keeps the ratchet
going without suppressions, dishonest mock types or a wider payload
redesign.

## What Changes

- Retype the three `cast("dict[str, dict[str, Any]]", ...)` targets in
  `unpaper.py` to `dict[str, dict[str, object]]` — the only sweep with
  zero ty diagnostics.
- Retype the four `list[Any]` annotations in `tests/test_bboxtree.py` to
  `list[object]`.
- Give `window_contract.py` two concrete list types:
  `_ocr_engine: list[list[str] | str]` and
  `_crashed_session_locks: list[object]`.
- Retype `do_get_options` in `frontend/image_sane.py` to return
  `list[object]` with one cast for the `Unknown` SANE value, and remove
  its now-unused `Any` import.
- Bridge list invariance in `session_mixins.py` with
  `cast("list[object]", cast("object", locks))`, matching the existing
  pattern in `scan_mocks.py`.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  211 → 201 occurrences in 24 files (99 → 96 cast, 77 → 70
  type-argument, 35 bare unchanged); one file entry disappears and
  three shrink.

No changes to `dev/check_explicit_any.py`, its CI steps, the ruff or ty
configuration, dependencies, or user-visible behaviour.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `unpaper.py`, `window_contract.py`,
  `frontend/image_sane.py` and `session_mixins.py`.
- Test code: `tests/test_bboxtree.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
