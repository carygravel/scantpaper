# Proposal

## Why

The explicit-Any ratchet stands at 14 sanctioned occurrences in 3 files:
`docthread.py` 1, `savethread.py` 11 and `window_contract.py` 2.
`window_contract.py`'s `_dependencies` is the cheapest remaining cluster:
it is an exact mapping of dependency probe results, and a full-copy
candidate is `ty check`-clean with no new `Any`, suppressions or
behaviour changes. Its other annotation, `settings`, is a wider config
surface that needs a separate design.

## What Changes

- Retype `_dependencies: dict[str, Any]` in
  `src/scantpaper/window_contract.py` as
  `dict[str, str | bool | None]`; keep the `Any` import because
  `settings` still uses it.
- Wrap five truthiness tests in `bool(...)` across
  `file_menu_mixins.py` (3), `scan_menu_item_mixins.py` (1) and
  `session_mixins.py` (1), preserving the original truthiness
  semantics.
- Add four narrow casts to test assignments of concrete `dict[str,
  bool]` values: three in `tests/test_app_window.py` and one in
  `tests/test_file_menu_mixins.py`; add `cast` to the latter file's
  `typing` import (`test_app_window.py` already imports it).
- Re-record `dev/explicit-any-baseline.json` with `--update`:
  14 -> 13 occurrences in 3 -> 3 files (0 cast, 13 type-argument,
  0 bare), with `window_contract.py` reduced from 2 to 1 and no other
  entry changed.

No new `Any`, `noqa`, ruff ignore or ty blacklist entries, dependencies
or runtime behaviour: the annotation and casts are typing-only, and
each `bool(...)` wrapper applies the same truthiness test the `if`
already used.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `src/scantpaper/window_contract.py`,
  `src/scantpaper/file_menu_mixins.py`,
  `src/scantpaper/scan_menu_item_mixins.py`,
  `src/scantpaper/session_mixins.py`.
- Test code: `src/scantpaper/tests/test_app_window.py`,
  `src/scantpaper/tests/test_file_menu_mixins.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
