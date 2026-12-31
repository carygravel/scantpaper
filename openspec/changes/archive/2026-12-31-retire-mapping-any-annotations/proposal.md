# Proposal

## Why

The earlier annotation sweeps failed because `dict` is invariant:
callers pass `dict[str, str]` or `dict[str, datetime | str]` into
parameters typed `dict[str, object]`. `Mapping` is covariant, so it
accepts those callers while still forbidding `Any` values. A per-site
probe with this new strategy found four honest replacements that are
jointly ty-clean.

## What Changes

- Retype four `dict[str, Any]` annotations as
  `Mapping[str, object]` in `src/scantpaper/document.py:298`
  (`_post_process_scan`), `src/scantpaper/page.py:1008` (`opts` in
  `write_image_for_pdf`), `src/scantpaper/savethread.py:1224`
  (`_jbig2_requested`) and `src/scantpaper/savethread.py:1437`
  (`prepare_output_metadata`), completing the site deferred twice.
- Add `Mapping` type-only imports under `TYPE_CHECKING` in those three
  files (`TYPE_CHECKING` itself in `page.py`), sort the import blocks and
  run `ruff format` where the longer annotations change line wrapping.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  105 → 101 occurrences in 23 unchanged files (66 cast, 39 → 35
  type-argument, 0 bare); three file entries shrink.

After this, five per-site strategies are exhausted (bare-cast deletion,
`dict[str, object]` cast swap, `Mapping[str, object]` cast swap,
`dict[str, object]` annotation swap, `Mapping[str, object]` annotation
swap). The remaining designed work is the options payload
`TypedDict`/Protocol (356 diagnostics for a blanket `object` sweep); the
`MagicMock` sweep of the 51 bare casts has 4 diagnostics but remains a
suppression in disguise.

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

- Shipped code: `document.py`, `page.py` and `savethread.py`.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
