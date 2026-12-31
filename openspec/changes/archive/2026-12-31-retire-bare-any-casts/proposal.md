# Proposal

## Why

The ratchet stands at 58 sanctioned `Any` occurrences in 19 files after
`introduce-typed-request-payloads`: 23 bare `cast("Any", ...)` escape
hatches in test fixtures and helper boundaries, plus 35 `dict[str, Any]`
annotations. The cast sites are now the cheapest increment: a full-copy
probe retypes all 23 with concrete, consumer-derived types and is
`ty check`-clean, whereas no annotation site has a clean mechanical swap.

## What Changes

- Retire all 23 bare `cast("Any", ...)` occurrences in 11 modules.
  Fifteen become narrow concrete types (`Callable[..., object]`,
  `dict[tuple[int, int], ...]` for PIL pixel access, `_CanvasRoot`,
  `ConfigDict`, `pytest.Config`, `Request`, `ResponseInfo`); five casts in
  `tests/test_bboxtree.py` are deleted outright by annotating the
  `expected` fixture list.
- Replace the three `**cast("Any", kwargs)` forwarding sites in
  `helpers.py`, `importthread.py` and `savethread.py` with call-through
  casts on the callable being invoked, the only designed part of the
  increment.
- Add the needed `TYPE_CHECKING` imports and remove the ten `Any` imports
  that become unused; no new `Any`, `noqa`, ruff ignore entries, ty rule
  blacklist entries, dependencies or runtime behaviour changes. `cast` is
  a static assertion and the annotations are typing-only.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  58 → 35 occurrences in 19 → 9 files (0 cast, 35 type-argument, 0 bare);
  ten file entries disappear and `savethread.py` drops 12 → 11.

Deferred to later designed changes: the 35 `dict[str, Any]` annotation
sites (0 clean per-site swaps; joint sweeps give 228 `dict[str, object]`
and 77 `Mapping[str, object]` diagnostics) and the uncounted
`class ConfigDict(dict[str, Any])` base in `config.py:186` (22 diagnostics
to convert to `object`).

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

- Shipped code: `conftest.py`, `file_menu_mixins.py`, `helpers.py`,
  `importthread.py`, `savethread.py`; test code: `test_bboxtree.py`,
  `test_canvas.py`, `test_conftest_helpers.py`, `test_docthread.py`,
  `test_document.py`, `test_layer.py` (all under `src/scantpaper/tests/`).
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
