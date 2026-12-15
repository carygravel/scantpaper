# Design

## Context

See `proposal.md` for motivation. Two independent maintainer tools are
involved: `dev/rosetta_import.py` merges a downloaded `.po` into a catalog,
and `dev/check_launchpad.py` samples public Launchpad state and compares it
with `po/launchpad-state.json`.

Both defects were observed during the 2026-12-13 German refresh. The catalog
held `%` only as an obsolete `#~` entry; `polib.POFile.find()` skips obsolete
entries by default, so the import appended a second active `%` and `msgfmt`
rejected the catalog. In the same window, the series page was served from an
intermediary cache with an `Age` of several minutes, and the settle window's
lower bound was the `--record-pot` stamp (07:32:37) rather than the tarball
upload (07:09:33), so the import timestamps fell outside it.

## Goals / Non-Goals

**Goals:**

- Make export merging idempotent and duplicate-free, including revival of an
  obsolete entry and healing a catalog that already contains both forms.
- Make every Launchpad read return the origin's current state.
- Bound the import-fallout window with the pot's public upload time when it
  can be read, without making `--record-pot` require the network.
- Preserve every existing baseline and catalog unchanged.

**Non-Goals:**

- Fetching or decrypting catalogs; Launchpad export still needs a login.
- Changing the settle margin, the import fallback to `captured`, or the
  reporting mode's two-request budget.
- Re-merging the 44 catalogs that are still behind the template.

## Decisions

### Revive the obsolete entry with polib's own lookup

The merge will look for an active entry by source key
(`msgctxt`, `msgid`, `msgid_plural`), then for an obsolete one, and clear
`entry.obsolete` when it matches. Matching on the key rather than
`find()`'s default context-loose lookup avoids reviving an entry with a
different context. Translation and plural forms come from the export, and a
revived entry's `occurrences` are refreshed, so its references are current.

If a catalog already holds both an active and an obsolete entry for the key
(the state the old tool produced), the active entry wins and the obsolete
duplicate is removed. That makes the merge self-healing and keeps the
one-entry-per-key invariant that `msgfmt` requires.

_Alternative:_ append the export entry and let `msgmerge` collapse duplicates
later. Rejected: the import tool must leave a valid catalog on its own, and
`msgmerge` is not part of the import path.

### Ask intermediaries to revalidate

`_request` will send `Cache-Control: no-cache` on every HTTP(S) GET, in
addition to the existing `User-Agent`, `Accept` and `If-None-Match` headers.
Revalidation lets Launchpad answer `304` for the unchanged template, so the
conditional request keeps its transfer saving. A `file://` fixture bypasses
`_request`, so the header is tested through a small helper rather than a live
request.

_Alternative:_ append a random query parameter. Rejected: it defeats
conditional requests and changes the URL the parser sees.

### Record the pot's public upload time

The import queue already names each uploaded file and the moment it was
uploaded (`Uploaded by … on <span>… UTC</span>`). The queue parser will expose
a source-name to upload-time mapping alongside the existing status counts.
`--record-pot` will read the queue best-effort and record the latest
`scantpaper.pot` upload time not later than the stamp time as
`uploaded_pot.uploaded_at`.

`_upload_lower_bound` will prefer `uploaded_at`, then `recorded_at`, then the
existing `captured` fallback. The field is optional, so baselines written
before this change keep working. If the queue is unreadable, absent, or does
not list the pot, recording still succeeds and `uploaded_at` is omitted; the
stamp time remains the fallback.

_Alternative:_ make `--record-pot` require a readable queue and fail
otherwise. Rejected: recording a pot is useful offline, and a missing field
degrades to today's behavior instead of blocking the maintainer.

_Alternative:_ pass the upload time explicitly as an option. Rejected: it is
easy to get wrong, and the public queue already carries the value.

### Keep the reporting mode at two requests

The daily check computes the window from baseline data only; it does not read
the import queue. Only the baseline-advancing modes (`--update`, and now
`--record-pot`) may read the queue, which the existing request-budget
requirement already permits.

## Risks / Trade-offs

- [The queue page may not list the pot yet when recording runs immediately
  after upload] → The no-cache header makes the read current; if the entry is
  still absent, recording falls back to the stamp time and the window keeps
  today's behavior.
- [`--record-pot` can now make one network request] → It is best-effort and
  never fails the recording; offline use is unchanged apart from a printed
  note.
- [A cached page could still be served if an intermediary ignores
  `Cache-Control`] → Launchpad's CDN was observed to honour it (`MISS` versus
  `HIT`); the corrected lower bound is an independent second defence.
- [Reviving an entry could resurrect a translation a translator had retired]
  → The exported text replaces it, and an export is only accepted when its
  messages belong to the current template.

## Migration Plan

No migration is required. Old baselines without `uploaded_at` behave as
before. The next `--record-pot` after an upload adds the field.
