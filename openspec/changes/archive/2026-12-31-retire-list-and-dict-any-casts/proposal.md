# Proposal

## Why

Two verified clusters can retire 19 more explicit `Any` occurrences using
only `object`-based types: the SANE option-constraint annotations and casts
already narrow with `isinstance`, and four `dict[str, Any]` cast targets
only need membership or stringification. Both are verified with the
project's rule set, so this is the next safe ratchet.

## What Changes

- Retype `constraint: list[Any] | tuple[Any, ...] | None` in
  `scanner/options.py` and the two test mirrors to
  `list[object] | tuple[object, ...] | None`.
- Retype the four `cast("list[Any]", ...)` constraint casts in
  `dialog/sane.py` and `dialog/scan.py` to `list[object]`, and use
  `d_sane(str(constraint))` where narrowing leaves a non-string branch.
- Retype three clipboard casts in `test_document.py` to
  `cast("list[list[object]]", clipboard)`.
- Retype four `cast("dict[str, Any]", ...)` targets to
  `dict[str, object]` in `canvas.py` (1), `unpaper.py` (2) and the
  `_request_options` helper in `docthread.py` (1).
- Add two test-only casts in `scan_mocks.py` that bridge list
  invariance at the `Option` constructors, and remove the now-unused `Any`
  imports in four files. The other two test modules keep their `Any`
  import for the remaining `cast("Any", ...)` forward references.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  230 → 211 occurrences in 25 files (110 → 99 cast, 85 → 77
  type-argument, 35 bare unchanged); four file entries disappear and five
  shrink.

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

- Shipped code: `scanner/options.py`, `dialog/sane.py`, `dialog/scan.py`,
  `canvas.py`, `unpaper.py` and `docthread.py`.
- Test code: `tests/scan_mocks.py`, `tests/test_dialog_scan_sane.py` and
  `tests/test_document.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
