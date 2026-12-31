# Proposal

## Why

The mechanical ratchets are exhausted: per-site deletion, per-site cast
swap and per-file annotation probes find no clean sites on the current
tree. The largest remaining block is `window_contract.py`'s 35 bare
`Any` attributes, which exist only because GTK widgets have no type
stubs. Typing them with `object` and fixing the 20 resulting ty
diagnostics in the four mixins is a bounded, honest way to retire that
block and make the shared window contract meaningful.

## What Changes

- Replace the 35 bare `: Any = None` annotations in
  `src/scantpaper/window_contract.py` with `: object = None`; keep the
  three `dict[str, Any]` entries (`settings`, `_actions`,
  `_dependencies`) for the later payload design.
- Resolve the 20 ty diagnostics this exposes with narrow, accurate
  types at the use sites — project protocols such as
  `MetadataDialogLike`, concrete project classes such as `DropDown`,
  and small casts — without reintroducing `Any`, adding suppressions,
  or using the `gi.repository` loophole.
- Keep the `TYPE_CHECKING` import block for any new type-only imports
  and leave runtime behaviour unchanged: annotations are lazy and casts
  are static assertions.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  162 → 127 occurrences in 23 unchanged files (66 cast, 61
  type-argument, 35 → 0 bare); one file entry shrinks.

Deferred: an options payload `TypedDict`/Protocol for the 60
`dict[str, Any]` annotations and 15 remaining `dict[str, Any]` cast
targets (356 diagnostics for a bare `object` sweep), the `MagicMock`
sweep of the 51 bare casts (a suppression in disguise), and the
`gi.repository` documentation-only route (zero diagnostics because
GTK resolves to `Unknown`).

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

- Contract: `src/scantpaper/window_contract.py`.
- Consumers: `edit_menu_mixins.py`, `file_menu_mixins.py`,
  `scan_menu_item_mixins.py` and `session_mixins.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
