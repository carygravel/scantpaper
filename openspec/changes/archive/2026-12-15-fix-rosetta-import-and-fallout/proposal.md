# Proposal

## Why

The translation refresh on 2026-12-13 exposed two defects in the maintainer
tooling. `dev/rosetta_import.py` appends a second active entry when a
downloaded Rosetta export contains a msgid that the catalog holds only as an
obsolete entry, so the merged catalog fails `msgfmt --check`; this happened
to German and had to be fixed by hand. `dev/check_launchpad.py` can report
the maintainer's own upload as upstream work: it samples the series page
through an intermediary cache, which can return a half-imported view, and
its fallout window starts when the pot was recorded rather than when it was
uploaded, so an import that lands before the recording falls outside the
window. That combination filed the false positive in issue #127.

## What Changes

- A downloaded export revives an obsolete catalog entry in place instead of
  appending a duplicate active entry, and a repeated merge is idempotent.
- The Launchpad check asks HTTP intermediaries to revalidate every request,
  so a series page sampled after a partial import is not reused.
- The baseline records the pot's public upload time when the import queue can
  be read, and the fallout window starts there rather than at the recording
  time; an older baseline or an unreadable queue falls back to the current
  behavior.
- Tests cover the revival, the cache directive and the corrected window;
  the release procedure and translation README describe the new fallback.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `translations`: downloaded exports merge without duplicate entries;
  upstream reads revalidate; and expected import fallout is bounded by the
  pot's upload time.

## Impact

`dev/rosetta_import.py`, `dev/check_launchpad.py`, the
`po/launchpad-state.json` schema (one optional `uploaded_at` field),
`dev/tests/test_rosetta_import.py`, `dev/tests/test_launchpad.py`,
`release_procedure.md` and `po/README.md`. No application runtime, UI,
dependency or shipped-catalog behavior changes.
