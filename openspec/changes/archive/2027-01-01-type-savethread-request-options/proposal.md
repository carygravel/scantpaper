# Proposal

## Why

The explicit-Any ratchet stands at 3 sanctioned occurrences in 3 files:
`docthread.py` 1, `savethread.py` 1 and `window_contract.py` 1.
`savethread.py` holds one remaining occurrence: `_options_from_request`
returns `defaultdict[str, Any]` although it only copies a save
Request's first positional argument, and the four save handlers that
call it read keys of known shapes. Retyping it to `dict[str, object]`
removes the savethread entry from the baseline with no new `Any`,
suppressions, test edits or behaviour changes.

## What Changes

- In `src/scantpaper/savethread.py`, retype `_options_from_request` to
  return `dict[str, object]` while keeping the existing typed
  `defaultdict(None)` copy, and retype `_need_temp_pdf` to accept
  `Mapping[str, object] | None`.
- Add narrow casts in `do_save_pdf`, `do_save_image`, `do_save_text`
  and `do_save_hocr` for paths, metadata, page IDs, nested option
  mappings and pidfiles, and remove the now-unused `Any` import.
- Re-record `dev/explicit-any-baseline.json` with `--update`:
  3 -> 2 occurrences in 3 -> 2 files (0 cast, 2 type-argument,
  0 bare), removing the `savethread.py` entry while leaving
  `docthread.py` and `window_contract.py` unchanged.

No new `Any`, `noqa`, ruff ignore or ty blacklist entries, dependencies
or runtime behaviour: annotations and casts are typing-only, and the
existing lookup order, `defaultdict(None)` copy and `options` `None`
assignment are preserved.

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
