# Proposal

## Why

Nine more of the 201 baseline occurrences sit in three small annotation
families whose `object`-based replacements need only local fixes for
`list`/`dict` invariance. This is a modest, honest ratchet that keeps
the sequence going without suppressions or a payload redesign.

## What Changes

- Retype `cast("tuple[Profile, Any]", args)` to
  `cast("tuple[Profile, Iterator[int]]", args)` in
  `tests/test_dialog_scan.py`, with the `Iterator` type-only import.
- Retype four `dict[str, Any] | None` annotations to
  `dict[str, object] | None` in `unpaper.py`, `savethread.py` (2) and
  `page.py`.
- Retype four `list[dict[str, Any]]` annotations to
  `list[dict[str, object]]` in `document.py`.
- Resolve the resulting ty diagnostics without `Any`: remove one
  redundant `cast("bool", ...)` in `savethread.py` and add eight
  test-only casts through `object` at invariance-sensitive call sites
  in `test_page.py`, `test_save_orchestration.py` and
  `test_document.py`; apply `ruff format` where the new expressions wrap.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  201 → 192 occurrences in 24 unchanged files (96 → 95 cast, 70 → 62
  type-argument, 35 bare unchanged); five file entries shrink.

Deferred: typing `window_contract.py`'s 35 bare attributes (20
diagnostics with `object`, or a `gi.repository` documentation change),
the `MagicMock` sweep of 71 bare casts, and a `TypedDict`/Protocol
design for the `dict[str, Any]` options plumbing (365 diagnostics).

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

- Shipped code: `unpaper.py`, `savethread.py`, `page.py` and `document.py`.
- Test code: `tests/test_dialog_scan.py`, `tests/test_page.py`,
  `tests/test_save_orchestration.py` and `tests/test_document.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
