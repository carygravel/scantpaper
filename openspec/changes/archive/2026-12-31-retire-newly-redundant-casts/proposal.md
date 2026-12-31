# Proposal

## Why

The last ratchet deleted casts that changed ty's inference nearby, and
fresh per-site probes on full-repo copies reveal 14 more honest sites:
5 bare casts that are now redundant and 9 `dict[str, Any]` cast targets
with clean `dict[str, object]` replacements. Verified jointly with zero
ty diagnostics, this continues the ratchet with no suppressions.

## What Changes

- Delete five redundant `cast("Any", ...)` sites: four in
  `src/scantpaper/tests/test_dialog_scan_sane.py` (2015, 2074, 5374,
  5424) and one in `src/scantpaper/tests/test_docthread.py` (3137).
- Change nine `cast("dict[str, Any]", ...)` targets to
  `cast("dict[str, object]", ...)` in `src/scantpaper/document.py`
  (63, 402, 433), `src/scantpaper/importthread.py` (583),
  `src/scantpaper/page.py` (1146) and `src/scantpaper/savethread.py`
  (1187, 1465, 1473, 1550).
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  176 → 162 occurrences in 23 unchanged files (80 → 66 cast, 61
  type-argument and 35 bare unchanged); six file entries shrink.

Deferred designed work: typing `window_contract.py`'s 35 bare
attributes (20 diagnostics with `object`, or the `gi.repository`
documentation loophole), an options payload `TypedDict`/Protocol
(60 `dict[str, Any]` annotations, 365 diagnostics for a bare `object`
sweep), and the dishonest `MagicMock` sweep. Note that per-site probing
can reveal new redundancies after each ratchet, so it is worth repeating
before declaring the mechanical phase finished.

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

- Shipped code: `document.py`, `importthread.py`, `page.py` and
  `savethread.py`.
- Test code: `tests/test_dialog_scan_sane.py` and
  `tests/test_docthread.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
