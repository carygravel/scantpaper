# Proposal

## Why

`object` is an accurate gradual boundary for values that ty only needs
to narrow at use sites, and a per-site probe shows 28 bare
`cast("Any", ...)` targets can become `cast("object", ...)` with no
diagnostics. This is the largest honest ratchet left: 101 → 73
occurrences with no new casts or suppressions.

## What Changes

- Retype 28 `cast("Any", ...)` targets as `cast("object", ...)` in
  `src/scantpaper/conftest.py`, `src/scantpaper/page.py`,
  `tests/test_canvas.py`, `tests/test_dialog_scan.py`,
  `tests/test_dialog_scan_sane.py`, `tests/test_imageview.py` and
  `tests/test_layer.py`: the exact per-site-verified lines enumerated in
  `design.md`.
- Remove the now-unused `Any` imports in `tests/test_dialog_scan.py`,
  `tests/test_dialog_scan_sane.py` and `tests/test_imageview.py`.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  101 → 73 occurrences in 20 files (66 → 38 cast, 35 type-argument,
  0 bare); three file entries disappear and four shrink.

After this, six per-site strategies are exhausted. The remaining designed
work is the options payload `TypedDict`/Protocol (356 diagnostics for a
blanket `object` sweep); the `MagicMock` sweep of the remaining bare casts
is a suppression in disguise and remains declined.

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

- Test infrastructure and test code: `src/scantpaper/conftest.py`,
  `src/scantpaper/page.py` and five test modules under
  `src/scantpaper/tests/`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
