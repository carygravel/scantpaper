# Proposal

## Why

The ratchet stands at 35 sanctioned occurrences in 9 files, all of them
`dict[str, Any]` annotations; no single-site mechanical swap is clean.
A joint probe shows the five isolated sites are the last cheap honest
increment: swapping them produces only 8 diagnostics, all narrow-castable,
and a full-copy candidate is `ty check`-clean. The remaining clusters
need per-domain `TypedDict` designs.

## What Changes

- Retype five annotations: `_boxed_text` in `canvas.py:1400` and the two
  `Page` writers in `page.py:1110,1149` as `dict[str, object]`;
  `extract_metadata` in `doc_policy.py:210` as `Mapping[str, object]`
  (covariant, because callers pass concrete dicts); and `_run_with_fake`
  in `tests/test_frontend_image_sane.py:769` as `object`.
- Add eight narrow casts at the consumers ty flags: `str` for metadata
  values, `TextIO | None` for a pidfile, `dict[str, object]` and `str` for
  nested TIFF options, `Iterator[tuple[object, object]]` for the canvas
  iterator, and one double cast through `object` at the `_boxed_text`
  caller in `tests/test_canvas.py:3096`. Add the needed `TYPE_CHECKING`
  imports and drop four now-unused `Any` imports.
- Re-record the baseline with `python3 dev/check_explicit_any.py --update`:
  35 → 30 occurrences in 9 → 5 files (0 cast, 30 type-argument, 0 bare);
  four file entries disappear, none reduced, added or raised.

Deferred to later designed changes: the 30 clustered annotations in
`savethread.py` (11), `unpaper.py` (9), `document.py` (7),
`window_contract.py` (2) and `docthread.py` (1), plus the uncounted
`class ConfigDict(dict[str, Any])` base in `config.py:186`.

No new `Any`, `noqa`, ruff ignore entries, ty rule blacklist entries,
dependencies or runtime behaviour: the annotations are typing-only and
`cast` is a static assertion. No changes to `dev/check_explicit_any.py`,
its CI steps, the ruff or ty configuration, or user-visible behaviour.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `canvas.py`, `doc_policy.py`, `page.py`; test code:
  `tests/test_frontend_image_sane.py`, `tests/test_canvas.py` (one call
  site).
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No dependency, API, data-model or runtime-logic changes.
