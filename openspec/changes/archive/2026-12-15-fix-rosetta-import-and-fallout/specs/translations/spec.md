## MODIFIED Requirements

### Requirement: Requests are identified and bounded
Requests issued by the check SHALL identify the tool with a descriptive
`User-Agent` and SHALL be limited to those needed to answer the question. The
reporting mode SHALL issue one request to the API for the template and one to
the series translation page. A baseline-advancing mode MAY also read the
public import queue to learn whether the upload has settled or when the pot
was uploaded, and the wait option MAY poll that queue.

#### Scenario: Requests are identified and bounded
- **WHEN** the check runs in its reporting mode
- **THEN** each request carries a `User-Agent` naming the tool, and the run
  issues exactly one API request and one translation-page request

#### Scenario: Settling reads the import queue
- **WHEN** the check runs in a baseline-advancing mode
- **THEN** it may additionally read the public import queue to determine
  whether the upload has finished importing or when it was uploaded

## ADDED Requirements

### Requirement: Upstream reads revalidate cached copies
Every HTTP request the check issues SHALL ask intermediaries to revalidate
their cached copy with Launchpad, so a snapshot sampled while an import was
still running is not reused after the import completes. A conditional
template read SHALL keep sending its entity tag, so an unchanged template
still answers `304` without a response body.

#### Scenario: A cached snapshot is not reused
- **WHEN** the check reads the series translation page or the template
- **THEN** the request asks intermediaries to revalidate with Launchpad
- **AND** a copy cached before a partial import completed is not used

#### Scenario: A conditional template read stays conditional
- **WHEN** the baseline holds the template's entity tag
- **THEN** the request carries `If-None-Match` together with the revalidation
  directive
- **AND** an unchanged template may answer `304`

### Requirement: The pot's public upload time is recorded with its fingerprint
When the public import queue can be read at stamp time, the baseline SHALL
record the latest upload time of the pot that is not later than the stamp
time, alongside the fingerprint and the stamp time. An unreadable queue or a
missing pot entry SHALL NOT block recording: the upload time is left absent
and the stamp time is the fallback.

#### Scenario: The upload time comes from the import queue
- **WHEN** the import queue lists the pot with an upload timestamp
- **THEN** the baseline records that timestamp as the pot's upload time

#### Scenario: An unreadable queue does not block recording
- **WHEN** the import queue cannot be read or does not list the pot
- **THEN** the baseline still records the fingerprint and the stamp time
- **AND** the upload time is left absent so the stamp time is used instead

### Requirement: The settle window starts at the pot's upload time
The lower bound of a recorded upload's settle window SHALL be the pot's
recorded public upload time when present, then the time the fingerprint was
recorded, then the baseline's `captured` time under the existing self-upload
condition.

#### Scenario: A pot recorded after its import still suppresses fallout
- **WHEN** the pot fingerprint was recorded after the import had already moved
  the languages' last-changed times, and the recorded upload time precedes
  those movements
- **THEN** the check reports those languages as expected fallout rather than as
  upstream changes

#### Scenario: A baseline without an upload time uses the stamp time
- **WHEN** the baseline records the pot's stamp time but no public upload time
- **THEN** the settle window starts at the stamp time, as it did before

### Requirement: Downloaded exports revive obsolete catalog entries
Merging a downloaded Rosetta export SHALL match each exported message to the
catalog by source key, including obsolete entries. When the catalog holds the
key only as an obsolete entry, the merge SHALL revive that entry in place,
adopting the export's translation, references and plural forms, and SHALL NOT
append a second entry for the same key, because a duplicate msgid makes the
catalog fail `msgfmt --check`. A repeated merge of the same export SHALL leave
the catalog unchanged.

#### Scenario: An export message matches an obsolete entry
- **WHEN** the catalog stores the exported msgid only as an obsolete entry
- **THEN** the merge turns that entry active and adopts the exported
  translation
- **AND** the catalog holds one entry for the msgid
- **AND** `msgfmt --check` passes

#### Scenario: An export message matches an active entry
- **WHEN** the catalog already holds the exported msgid as an active entry
- **THEN** the merge updates that entry in place without adding another

#### Scenario: A catalog already holds both forms
- **WHEN** the catalog contains an active entry and an obsolete entry for the
  same source key
- **THEN** the merge keeps the active entry and drops the obsolete duplicate
- **AND** the catalog holds one entry for the key

#### Scenario: Repeating the merge is idempotent
- **WHEN** the same export is merged a second time
- **THEN** the catalog is unchanged
