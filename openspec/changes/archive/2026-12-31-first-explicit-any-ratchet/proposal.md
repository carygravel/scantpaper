# Proposal

## Why

`dev/explicit-any-baseline.json` sanctions 275 explicit `Any` occurrences
in 35 files, but an audit with the project's ty configuration shows 28 of
them are removable without new types or suppressions: 21 `cast("Any", ...)`
sites in four test modules became redundant when `missing-attribute` and
`missing-union-attribute` were ignored, and seven other sites need only
`object` in place of `Any`. This is the lowest-risk first ratchet of the
baseline that `dev/check_explicit_any.py` now enforces.

## What Changes

- Delete 21 redundant `cast("Any", ...)` sites from
  `test_basedocument.py` (9), `test_app_window.py` (6),
  `test_frontend_image_sane.py` (4) and `test_save_orchestration.py` (2).
- Retype three `metadata_cb(response: dict[str, Any])` callbacks to
  `dict[str, object]` (their bodies only compare values), and two
  `ClassVar[dict[str, tuple[Any, ...]]]` signal tables to
  `tuple[object, ...]`.
- Change two `cast("dict[str, Any]", ...)` targets to
  `cast("dict[str, object]", ...)` where the value is used only for
  membership or `str()`, and drop the cast that becomes redundant in
  `test_import_multipage_pdf.py`.
- Remove the now-unused `Any` and `cast` imports in six files.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  275 → 247 occurrences in 29 files (151 → 128 cast, 89 → 84
  type-argument, 35 bare unchanged); six file entries disappear and two
  shrink.

No changes to `dev/check_explicit_any.py`, the gate's CI steps, the ruff or
ty configuration, or user-visible behaviour.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Test code: six modules under `src/scantpaper/tests/`.
- Shipped code: `src/scantpaper/app_window.py` and
  `src/scantpaper/savethread.py` (cast target only).
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
