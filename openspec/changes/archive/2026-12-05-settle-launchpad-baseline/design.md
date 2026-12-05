# Design

## Context

See `proposal.md` for the motivation. The relevant constraints are:

- Launchpad's import is asynchronous. In the 2026-11-27 release the upload
  was recorded at 18:28Z, the first language file changed at 20:51Z, the
  template's `date_last_updated` became 21:03Z, and the last language file
  changed at 21:06Z.
- A pot import rewrites every language file, and a catalog import rewrites
  the files it carries. Every rewritten file changes its `last_changed` time,
  so the existing per-language timestamp trigger cannot distinguish an import
  from a translator.
- The only public template facts are `message_count`, `date_last_updated` and
  `http_etag` on the JSON API resource. The per-language timestamps and counts
  are on the series page. Catalog exports need a login and stay out of the
  check.
- The public import queue page lists entries in every state and currently
  reports "no entries" once the queue is empty. It is readable without a
  login, but its markup is a presentation surface and can change.

The current `po/launchpad-state.json` has an `uploaded_pot` fingerprint but no
upload time. Its `captured` value is 2026-11-27T18:28Z, which is the
pre-upload snapshot that exposed the false positive.

## Goals / Non-Goals

**Goals:**

- Stop a recorded pot/catalog upload from being reported as an upstream
  change after the import queue finishes.
- Keep a genuinely later translation (`ru`, `ie` on 2026-11-30) visible.
- Keep the normal reporting run at its existing two requests and keep it
  advisory.
- Prevent a baseline from being advanced in the middle of an import.

**Non-Goals:**

- Downloading or comparing catalog content. That still needs a logged-in
  export and remains a manual release step.
- Detecting a translator who works during the upload's import window. That
  change is indistinguishable from the import on the public surfaces; the
  fallout report keeps it visible for review.
- Auto-advancing or committing the baseline from CI.
- Changing the local-pot staleness check or its issue.

## Decisions

### Record the upload time beside the pot fingerprint

`--record-pot` already stamps the uploaded pot's fingerprint. It will also
record `recorded_at`, an ISO-8601 UTC timestamp, inside `uploaded_pot`:

```json
"uploaded_pot": {
  "msgid_count": 676,
  "digest": "...",
  "msgids": ["..."],
  "recorded_at": "2026-11-27T18:28:42.472960+00:00"
}
```

The time belongs with the fingerprint because both describe the same event:
the maintainer said "this is what I uploaded". A top-level field would allow
the two to drift apart.

When the field is absent, the check uses the baseline's `captured` time as
the lower bound, but only when the live template count matches the recorded
pot. That keeps the current stale baseline useful without inventing a time.
The fallback can mask a real change between `captured` and the upload; the
fallout report shows every language it applies to, so the change is not lost
from view.

### Classify a template change by its message count

The only public proxy for "is this the pot I uploaded?" is the live
`message_count`. If it equals `uploaded_pot.msgid_count`, the live template is
the recorded upload and any difference from the baseline template is
self-inflicted. If the count differs, the live template is a different message
set and is reported as an upstream change.

The count is not a cryptographic identity. Only the maintainer uploads this
project's pot, so a coincidental upstream upload with the same count is not a
realistic failure mode. A count mismatch is always reported, which is the safe
direction.

### Treat a bounded window after the upload as import fallout

A language change is expected fallout when its `last_changed` time lies in:

```text
[uploaded_pot.recorded_at (or captured), live_template.date_last_updated + 24h]
```

The lower bound covers the queue's delay between the upload and the first
processed file. The upper bound covers the tail after the template update.
The observed tail was three minutes; 24 hours is deliberately generous
because the queue is best-effort and the cost of a false positive is an issue
that names dozens of innocent languages. The fallout section still lists every
language, so a human can spot a suspicious change.

A new language uses the same window. `ie` appeared on 2026-11-30, outside the
window, so it remains a real new language; a catalog uploaded with the pot
would appear inside the window and be treated as fallout.

### Report fallout separately and keep `changed` truthful

The top-level `changed` flag and each language's `changed` flag will continue
to mean "an upstream change needs attention". The JSON report gains an
`import_fallout` section naming the template and languages that were
suppressed, plus the window bounds. The human-readable report prints the same
section under a heading such as "Expected upload import (no action)".

This keeps the workflow unchanged: it already files the upstream issue from
`changed`, so fallout no longer files one. The separate stale-pot issue is
untouched.

### Advance the baseline only after the queue settles

`--update` keeps its explicit, deliberate semantics but refuses while the
public import queue lists an entry that is still pending. The new `--wait`
modifier polls the queue and the template until:

- the queue has no pending entries, and
- the live template's `message_count` equals the recorded uploaded pot's
  `msgid_count`.

It then advances the baseline. The poll interval and timeout are options; the
default timeout is six hours, and the process exits non-zero without writing
on a timeout, an unreadable queue, or an unreadable template.

The queue parser treats `Approved` as pending. `Imported` and `Deleted` are
settled and ignored. `Failed`, `Blocked`, `Needs review` and `Needs
information` are settled but not successful; the wait exits non-zero and
names them rather than advancing over a failed upload.

The queue is read only by the baseline-advancing modes. The daily reporting
run still makes exactly one template API request and one series-page request,
so its existing bounded-request behaviour and failure modes are unchanged.

### Alternatives considered

- **Content comparison from an export.** Rejected: exports require a login,
  so the check cannot do it, and the manual export would have to be part of a
  release step the check cannot rely on.
- **Suppress every language change whenever the template changed.** Rejected:
  it would have hidden `ru` and `ie` in this very cycle, and any translator
  who works immediately after a release.
- **Infer the change from `untranslated` or `suggestions` counts.** Rejected:
  an import changes those counts too, and the local catalogs make the expected
  post-import counts depend on fuzzy handling and on which files were
  uploaded.
- **Auto-advance the baseline in CI.** Rejected: it hides real work and needs
  repository write access. The baseline stays a deliberate, committed sample.
- **Poll the import queue in the reporting run.** Rejected: it adds a third
  presentation surface and a third failure mode to every daily run for
  information that the settle window already provides.

## Risks / Trade-offs

- **A real translation inside the 24-hour window is classified as fallout.**
  Mitigation: the fallout section lists every affected language and its
  timestamp, so it remains visible, and the next sync/review step sees it. A
  shorter margin narrows the blind spot but risks a false positive when the
  queue is slow.
- **The import queue markup changes.** Mitigation: the queue is read only by
  `--update`/`--wait`, and an unparseable page is a non-zero "could not
  determine" that leaves the baseline unchanged, not a silent success.
- **The live `message_count` coincides with a different pot.** Mitigation:
  only the maintainer uploads this project's pot; a count mismatch is always
  reported.
- **An older baseline has no `recorded_at`.** Mitigation: fall back to
  `captured` only when the template count matches, and show the fallout
  explicitly. The next `--record-pot` writes a real timestamp.

## Migration Plan

1. Ship the check with the fallback. The committed baseline needs no edit; its
   `captured` time bounds the 2026-11-27 upload, so the existing 42-language
   fallout is classified as expected and only `ru` and `ie` remain upstream.
2. At the next upload, run `--record-pot` as usual; it now writes
   `recorded_at`. Run `--update --wait` after the upload so the baseline is
   advanced only once the queue settles.
3. Update `release_procedure.md` to keep the advance that records the
   downloaded state, then add the post-upload `--update --wait` settle step
   and describe the new baseline field.
4. Rollback is a code revert; the extra baseline field is optional and is
   ignored by the current code until the new version runs.

## Open Questions

None.
