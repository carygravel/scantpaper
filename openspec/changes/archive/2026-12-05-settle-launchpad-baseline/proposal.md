# Proposal

## Why

On 2026-11-27 the release upload added a new pot and every catalog to
Launchpad. Launchpad's import queue took roughly two and a half hours to
rewrite the template and every language file. The next daily check compared
those import writes with a baseline captured just before the upload and
reported 42 languages as upstream changes, even though only `ru` (seven
entries) and `ie` (a new language) had genuine human activity, both on
2026-11-30.

The check answers "has anything moved since the last sync?" by comparing
last-changed times. A pot or catalog import moves every last-changed time, so
the answer is wrong whenever the maintainer's own upload is still being
imported, or was imported after the baseline was advanced. The baseline is
advanced before the upload but never re-advanced after the import, so the
import is guaranteed to look like upstream work.

## What Changes

- Record the time a pot is stamped as uploaded in the baseline, beside the
  uploaded-pot fingerprint.
- Treat a template change as self-inflicted when the live template's message
  count equals the recorded uploaded pot's msgid count; only a different
  message set is an upstream template change.
- Treat a language change (including a newly appeared language) as expected
  import fallout when its last-changed time falls between the recorded upload
  and the live template's `date_last_updated` plus a settle margin. Report that
  fallout separately and do not count it as an upstream change.
- Preserve the existing behaviour when no upload time is recorded, using the
  baseline's `captured` time as the lower bound when the live template matches
  the recorded pot, so the current stale baseline stops producing a false
  positive.
- Add a settle-aware baseline advance: `--update` refuses while the public
  import queue still has pending entries, and `--wait` polls the queue and the
  template until the upload has landed before advancing the baseline.
- Keep the normal report at one template API request and one series-page
  request; the import queue is read only by the baseline-advancing modes.
- Update the release procedure to add a settle step after the upload, keeping
  the pre-upload advance that records the downloaded state.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `translations`: upstream-change detection now distinguishes a recorded
  self-upload import from translator activity; the uploaded-pot stamp records
  the upload time; baseline advancement waits for the import queue to settle.

## Impact

- `dev/check_launchpad.py`: baseline schema, change classification, report and
  JSON payload, `--record-pot`, `--update` and `--wait`.
- `dev/tests/test_launchpad.py`: slow-import, post-window, new-language,
  template-mismatch, fallback and settle tests with `file://` fixtures.
- `po/launchpad-state.json`: an optional `recorded_at` in `uploaded_pot`.
- `.github/workflows/translations-check.yml`: no new action is expected,
  because the workflow already files the upstream issue from `changed`; the
  report gains an import-fallout section.
- `README.md` and `release_procedure.md`: the upload/settle procedure.
- `openspec/specs/translations/spec.md`: the modified and added requirements.
