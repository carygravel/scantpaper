# Proposal

## Why

The mechanical ratchets are exhausted at 73 sanctioned occurrences
(−202 from the original 275), and every remaining site belongs to the
options-payload surface: untyped `cast("dict[str, Any]", ...)` at thread
boundaries and `dict[str, Any]` annotations on config/options mappings.
A single global payload type is infeasible (892 diagnostics for a
460-key TypedDict probe; 348 for a blanket `object` sweep), so the honest
path is per-domain `TypedDict`s, starting with thread request/response
payloads.

## What Changes

- Add `src/scantpaper/payload.py` with four `total=False` `TypedDict`s
  covering the observed keys of the thread payload domain:
  `ResponseInfo`, `SaveOptions`, `ImportOptions` and `SubOptions`.
  Fields are typed from their consumers; keys that are not identifiers
  use functional `TypedDict` syntax.
- Replace the 15 `cast("dict[str, Any]", ...)` targets with the matching
  payload type in `document.py` (3), `file_menu_mixins.py` (3),
  `importthread.py` (4), `page.py` (1), `savethread.py` (3) and
  `tests/test_user_defined.py` (1).
- Add narrow casts only at use sites whose values are genuinely
  heterogeneous, so `ty check .` stays clean; no new `Any`, `noqa`,
  ruff ignore entries or ty rule blacklist entries.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  73 → 58 occurrences in 19 files (23 cast, 35 type-argument, 0 bare);
  one file entry disappears and five shrink.

Deferred to later designed changes: the 23 remaining bare casts in test
fixtures and the `dict[str, Any]` annotation sites in the config/options
domain (`unpaper.py`, `window_contract.py`, `savethread.py`,
`document.py` and others). The `MagicMock` sweep remains declined.

No changes to `dev/check_explicit_any.py`, its CI steps, the ruff or ty
configuration, dependencies, or user-visible behaviour: `TypedDict` is
typing-only and `cast` is a static assertion.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- New module: `src/scantpaper/payload.py`.
- Shipped code: `document.py`, `file_menu_mixins.py`, `importthread.py`,
  `page.py` and `savethread.py`; test code: `tests/test_user_defined.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
