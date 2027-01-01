# Proposal

## Why

The explicit-Any ratchet stands at 30 sanctioned occurrences in 5 files,
all of them option-payload annotations. `document.py` holds 7 and is the
cheapest remaining cluster: a per-domain `DocumentOptions` candidate on
a full copy is `ty check`-clean with no new `Any`, suppressions or
behaviour changes. The remaining sites cannot be retired by generic
`dict[str, object]` swaps (a blanket probe costs 195 diagnostics across
the domain), so they need per-domain `TypedDict` designs.

## What Changes

- Add `DocumentOptions`, a `total=False` `TypedDict` in
  `src/scantpaper/payload.py` with the 27 option keys read or copied by
  `Document`'s import and post-processing chains, including typed
  callbacks and `Unpaper`.
- Retype the seven `options: dict[str, Any]` annotations in
  `src/scantpaper/document.py` as `DocumentOptions` and drop the unused
  `Any` import.
- Add six narrow cast expressions at the plain-dict, `defaultdict` and
  `create_pidfile`/`_post_process_scan` boundaries, and wrap the eight
  optional-key truthiness tests in `bool` with explicit `.get` defaults
  so ty's optional checks stay clean without changing runtime
  semantics.
- Annotate the seven test-local `options` dicts in
  `tests/test_document.py` as `DocumentOptions` so their existing call
  sites type-check without casts.
- Re-record `dev/explicit-any-baseline.json` with `--update`:
  30 -> 23 occurrences in 5 -> 4 files (0 cast, 23 type-argument,
  0 bare), with the `document.py` entry deleted and no other entry
  changed.

No new `Any`, `noqa`, ruff ignore or ty blacklist entries, dependencies
or runtime behaviour: the declarations and casts are typing-only.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `src/scantpaper/payload.py`,
  `src/scantpaper/document.py`.
- Test code: `src/scantpaper/tests/test_document.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
