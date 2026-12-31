# Proposal

## Why

Per-site full-copy ty probes show 15 `cast("Any", ...)` sites in test
infrastructure are now redundant — `missing-attribute` and
`missing-union-attribute` are ignored, so those attribute assignments
and reads pass without a cast — and one `dict[str, Any]` annotation has a
clean `dict[str, object]` replacement. This is the last mechanical
ratchet: 192 → 176 occurrences with pure deletions.

## What Changes

- Delete six redundant casts in `src/scantpaper/tests/test_canvas.py`
  (lines 2489, 3171, 3267, 3285, 4423, 4427), seven in
  `src/scantpaper/tests/test_layer.py` (1782, 1820, 1875, 1910, 1938,
  1968, 2003), one in `src/scantpaper/conftest.py` (89) and one in
  `src/scantpaper/tests/test_dialog_scan.py` (1863).
- Retype `call_kwargs: dict[str, Any]` to `dict[str, object]` in
  `src/scantpaper/tests/tool_mocks.py`, removing its unused `Any`
  import, and run `ruff format` on `test_canvas.py` where the shortened
  expressions fit on one line.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  192 → 176 occurrences in 23 files (95 → 80 cast, 62 → 61
  type-argument, 35 bare unchanged); one file entry disappears and
  four shrink.

After this, the remaining work is designed rather than mechanical:
typing `window_contract.py`'s 35 bare attributes (20 diagnostics with
`object`, or the `gi.repository` documentation loophole), an options
payload `TypedDict`/Protocol (60 `dict[str, Any]` annotations, 365
diagnostics for a bare `object` sweep), and the dishonest `MagicMock`
sweep of the remaining 71 bare casts.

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
  `src/scantpaper/tests/test_canvas.py`,
  `src/scantpaper/tests/test_layer.py`,
  `src/scantpaper/tests/test_dialog_scan.py` and
  `src/scantpaper/tests/tool_mocks.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
