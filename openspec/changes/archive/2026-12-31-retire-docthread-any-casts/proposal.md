# Proposal

## Why

`src/scantpaper/docthread.py`'s entire baseline entry is 19 copies of one
`cast("dict[str, Any]", request.args[0])` expression, one per `do_*`
handler. A typed accessor can concentrate that `Any`-shaped cast into a
single site while returning the exact same mapping, so this is a DRY fix
and the smallest verified next ratchet of the baseline.

## What Changes

- Add `_request_options(request: Request) -> dict[str, Any]` to
  `docthread.py`, returning `cast("dict[str, Any]", request.args[0])`.
  It returns the original object, not a copy, so the 19 handlers keep
  their current semantics.
- Replace the 19 identical casts with `_request_options(request)`.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  247 → 230 occurrences in 29 unchanged files (128 → 110 cast, 84 → 85
  type-argument, 35 bare unchanged). The `docthread.py` entry becomes
  `{"cast": 1, "type-argument": 1}`.
- Keep `do_import_page`'s `kwargs.pop("insert_after", None)` working on
  the request's own mapping, as it does today.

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

- Shipped code: `src/scantpaper/docthread.py` only.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
