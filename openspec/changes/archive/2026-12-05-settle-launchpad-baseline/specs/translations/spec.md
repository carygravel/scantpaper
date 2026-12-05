# Spec Delta

## MODIFIED Requirements

### Requirement: Upstream changes are detected against a baseline

The check SHALL compare the public Launchpad state of the `scantpaper`
translation template and each language against a committed baseline,
reporting every unit changed since it was advanced except changes attributable
to the maintainer's own recorded pot or catalog upload. It SHALL NOT
authenticate or download a catalog, because export requires a logged-in
session.

#### Scenario: Nothing changed

- **WHEN** the template matches the baseline and every language's last-changed
  time equals its value in the baseline
- **THEN** the check reports that there is nothing new and exits successfully

#### Scenario: No catalog is downloaded

- **WHEN** the check runs, whether or not a change is detected
- **THEN** it sends no request to any Launchpad catalog export endpoint and
  provides no credentials

### Requirement: The baseline is advanced only on request

The baseline SHALL record the values Launchpad reported at the last sync and
SHALL be advanced only by a distinct, explicit action, after the maintainer's
upload has finished importing, so it continues to represent the state the
catalogs were last synced from rather than the latest state observed.

#### Scenario: Baseline is advanced only when asked

- **WHEN** the check runs without the explicit baseline-advancing option and a
  change is present
- **THEN** the committed baseline is left unchanged and the next run reports the
  same change again

#### Scenario: Baseline is advanced after a sync

- **WHEN** the check runs with the explicit baseline-advancing option after the
  catalogs have been synced and the upload import has settled
- **THEN** the baseline records the current template and per-language values,
  and a subsequent run reports that there is nothing new

#### Scenario: Advancing during an import is refused

- **WHEN** the check is asked to advance the baseline while the public import
  queue still lists pending entries for the upload
- **THEN** it refuses, leaves the baseline unchanged, and exits non-zero

### Requirement: The uploaded-pot fingerprint is stamped explicitly

The baseline SHALL record the fingerprint of the last uploaded pot and the
time that upload was recorded, and SHALL be advanced only by a distinct,
explicit stamping action taken after a pot has been uploaded, mirroring the
upstream `--update` action. When no pot has been recorded yet, the check SHALL
report the local state as not determined rather than unchanged.

#### Scenario: Local fingerprint is stamped after an upload

- **WHEN** the check runs with the explicit stamp-after-upload option after a
  new pot has been uploaded
- **THEN** the baseline records the fingerprint of the uploaded pot and the
  time the stamp was taken, and a subsequent run reports no local template
  change

#### Scenario: No pot recorded yet is not unchanged

- **WHEN** the baseline contains no recorded uploaded-pot fingerprint and the
  check runs
- **THEN** the check reports the local template state as not determined rather
  than as unchanged

### Requirement: Requests are identified and bounded

Requests issued by the check SHALL identify the tool with a descriptive
`User-Agent` and SHALL be limited to those needed to answer the question. The
reporting mode SHALL issue one request to the API for the template and one to
the series translation page. The baseline-advancing mode MAY also read the
public import queue to learn whether the upload has settled, and its wait
option MAY poll that queue.

#### Scenario: Requests are identified and bounded

- **WHEN** the check runs in its reporting mode
- **THEN** each request carries a `User-Agent` naming the tool, and the run
  issues exactly one API request and one translation-page request

#### Scenario: Settling reads the import queue

- **WHEN** the check runs in a baseline-advancing mode
- **THEN** it may additionally read the public import queue to determine
  whether the upload has finished importing

## ADDED Requirements

### Requirement: A recorded upload's import is not an upstream change

The check SHALL classify a change caused by the maintainer's own recorded
upload as expected import fallout. A template change is self-inflicted when
the live message count equals the recorded pot's msgid count. A language
change, including a new language, is expected when its last-changed time is
between the upload time and the live template's `date_last_updated` plus the
settle margin. Fallout SHALL be reported separately and SHALL NOT count as an
upstream change.

#### Scenario: A slow import appears as expected fallout

- **WHEN** the baseline predates a recorded upload, the live template message
  count matches the recorded uploaded pot, and the import then moves every
  language's last-changed time inside the settle window
- **THEN** the check reports the template and every moved language as expected
  fallout, reports no upstream change, and files no upstream-change issue

#### Scenario: A translation after the settle window is reported

- **WHEN** a language's last-changed time is later than the live template's
  `date_last_updated` plus the settle margin
- **THEN** the check reports that language as an upstream change with its new
  untranslated and unreviewed counts

#### Scenario: A new language after the settle window is reported

- **WHEN** a language absent from the baseline first appears with a
  last-changed time later than the settle window
- **THEN** the check reports that language as new

#### Scenario: A new language inside the settle window is expected fallout

- **WHEN** a language absent from the baseline first appears with a
  last-changed time inside the settle window after a recorded upload
- **THEN** the check reports that language as expected fallout rather than as
  an upstream new language

#### Scenario: A template with a different message set is upstream

- **WHEN** the live template's message count differs from the recorded
  uploaded pot's msgid count
- **THEN** the check reports the template change as an upstream change rather
  than as expected fallout

#### Scenario: An older baseline still suppresses its own upload

- **WHEN** the baseline has no recorded upload time but the live template
  message count matches the recorded uploaded pot
- **THEN** the check uses the baseline's `captured` time as the lower bound of
  the settle window and reports the upload's fallout as expected

### Requirement: The baseline is advanced only after the import settles

The check SHALL NOT advance the baseline while the public import queue lists
pending entries. Its wait option SHALL poll the public import queue and the
template until the queue is empty and the live template's message count equals
the recorded uploaded pot's msgid count, and then advance the baseline. A
timeout, an unreadable queue, or an unreadable template SHALL exit non-zero
and leave the baseline unchanged.

#### Scenario: Waiting advances the baseline after the queue drains

- **WHEN** the check is asked to wait and then advance while an import is
  pending
- **THEN** it polls until the import queue is empty and the template matches
  the recorded pot, then writes the settled baseline

#### Scenario: A wait that times out writes nothing

- **WHEN** the import queue does not drain or the template does not reach the
  recorded message count before the wait timeout
- **THEN** the check exits non-zero and leaves the committed baseline unchanged
