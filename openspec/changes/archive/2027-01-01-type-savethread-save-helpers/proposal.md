# Proposal

## Why

The explicit-Any ratchet stands at 13 sanctioned occurrences in 3 files:
`docthread.py` 1, `savethread.py` 11 and `window_contract.py` 1.
`savethread.py` holds seven near-top-level save helpers whose only
`Any` is the `options`/`opts` mapping they read. They never mutate
that mapping, and typing it as `Mapping[str, object]` lets a full-copy
candidate reach `ty check`-clean with no new `Any`, suppressions,
test edits or behaviour changes. The four remaining savethread sites
need a designed save payload and are deferred.

## What Changes

- In `src/scantpaper/savethread.py`, retype seven read-only option
  mapping annotations from `dict[str, Any]` to `Mapping[str, object]`:
  `_embed_djvu_payload`, `_add_metadata_to_djvu`,
  `_do_user_defined_batch`, `_estimate_page_pdf_size`, `_append_pdf`,
  `_set_timestamp` and `_encrypt_pdf`.
- Fix the resulting 17 `ty` diagnostics with narrow casts at value
  reads, including `str`, `str | None`, `float | None`,
  `TextIO | None`, `dt.datetime` and nested `Mapping[str, object]`
  views, preserving every existing lookup and truthiness test.
- Re-record `dev/explicit-any-baseline.json` with `--update`:
  13 -> 6 occurrences in 3 -> 3 files (0 cast, 6 type-argument,
  0 bare), with the `savethread.py` entry lowered from 11 to 4 and no
  other entry changed.

No new `Any`, `noqa`, ruff ignore or ty blacklist entries, dependencies
or runtime behaviour: annotations and casts are typing-only, and the
local `suboptions` variables plus the `_set_timestamp` `or {}`
expression preserve runtime semantics.

## Capabilities

_This change is pure code-quality work: it alters no user-visible
behaviour, so `skip_specs: true` is set in `.openspec.yaml` and no
capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- Shipped code: `src/scantpaper/savethread.py` only.
- `dev/explicit-any-baseline.json` (lowered, never raised).
- No test, dependency, API, data-model or runtime-logic changes.
