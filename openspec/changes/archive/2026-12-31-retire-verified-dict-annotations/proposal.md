# Proposal

## Why

Typing `window_contract.py` with `object` changed ty's inference again.
A per-site probe of the 60 `dict[str, Any]` annotations — rather than the
per-file sweeps that showed a wall — found 21 individually clean
`dict[str, object]` replacements. Twenty of them are jointly clean with
no new casts, so this is the next honest ratchet.

## What Changes

- Replace 20 `dict[str, Any]` annotations with `dict[str, object]` in
  `canvas.py`, `doc_policy.py`, `document.py`, `page.py`,
  `savethread.py`, `unpaper.py` and `window_contract.py`: the exact
  per-site-verified lines enumerated in `design.md`.
- Leave `savethread.py:1437` (`prepare_output_metadata`, whose parameter
  and return share one line) out of this change: including it needs one
  test-only cast in `test_savethread.py:1475` for `dict` invariance.
  That is the deferred -2 variant.
- Run `ruff format` on `document.py` and `unpaper.py`, where the shorter
  annotations change line wrapping.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  127 → 107 occurrences in 23 unchanged files (66 cast, 61 → 41
  type-argument, 0 bare); seven file entries shrink.

Deferred: the `prepare_output_metadata` site plus its test cast (would
reach 105), the full options payload `TypedDict`/Protocol design (356
diagnostics for a blanket `object` sweep), and the `MagicMock` sweep of
the 51 remaining bare casts (a suppression in disguise).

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

- Shipped code: `canvas.py`, `doc_policy.py`, `document.py`, `page.py`,
  `savethread.py`, `unpaper.py` and `window_contract.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
