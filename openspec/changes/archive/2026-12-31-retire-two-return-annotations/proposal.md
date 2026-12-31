# Proposal

## Why

A per-site annotation probe on the current tree found exactly two clean
`dict[str, object]` replacements left: the return annotations of
`extract_metadata` and `prepare_output_metadata`. They are jointly
ty-clean with no new casts, so this is the last small honest ratchet
before the remaining work needs a payload design.

## What Changes

- Change the return annotation of `extract_metadata` in
  `src/scantpaper/doc_policy.py:210` from `dict[str, Any]` to
  `dict[str, object]`, leaving its parameter annotation alone.
- Change the return annotation of `prepare_output_metadata` in
  `src/scantpaper/savethread.py:1437` from `dict[str, Any]` to
  `dict[str, object]`, leaving its parameter annotation alone. This
  resolves the deferred site from the previous change without the test
  cast that replacing the whole line would require.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  107 → 105 occurrences in 23 unchanged files (66 cast, 41 → 39
  type-argument, 0 bare); two file entries shrink.

After this, the remaining designed work is the options payload
`TypedDict`/Protocol for the other 37 `dict[str, Any]` annotations and
15 `dict[str, Any]` cast targets (356 diagnostics for a blanket `object`
sweep), plus the `MagicMock` sweep of the 51 bare casts (4 diagnostics
but a suppression in disguise). A per-site deletion, per-site cast swap
and per-file annotation sweep now find no other clean site.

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

- Shipped code: `doc_policy.py` and `savethread.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
