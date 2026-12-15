# translations

## Purpose

Defines how scantpaper's translations are produced, marked, and shipped:
fuzzy-marked translations are treated as untranslated until a human confirms
them, and only non-fuzzy translations reach end users.

## Requirements

### Requirement: Fuzzy translations fall back to English
The system SHALL treat a `#, fuzzy` translation as untranslated, so users see
the English source string for that message until the fuzzy flag is cleared.

#### Scenario: Fuzzy string is displayed to user
- **WHEN** a catalog contains a `#, fuzzy` entry for a message and the user
  runs the application in that language
- **THEN** the user sees the English source text for that message, not the
  fuzzy translation

#### Scenario: Non-fuzzy translation is displayed to user
- **WHEN** a catalog contains a non-fuzzy entry for a message and the user
  runs the application in that language
- **THEN** the user sees the translated text for that message

### Requirement: Only non-fuzzy translations ship
Release builds SHALL include only non-fuzzy translations that carry a valid
approval in the translation ledger. Fuzzy entries SHALL never be compiled into
a released catalog, and a non-fuzzy entry without a valid approval SHALL fall
back to English.

#### Scenario: Release with fuzzy entries present
- **WHEN** a release is built while a catalog still contains fuzzy entries
- **THEN** the release is built successfully with those messages falling back
  to English, and the release is not blocked by the fuzzy entries

#### Scenario: Fuzzy entries never appear in released output
- **WHEN** a released catalog is inspected for a message that is fuzzy in the
  source catalog
- **THEN** the fuzzy translation is absent from the released output and the
  English fallback is used instead

#### Scenario: An unapproved non-fuzzy entry falls back
- **WHEN** a catalog contains a non-fuzzy translation with no valid ledger
  approval
- **THEN** the release uses the English source text for that message

### Requirement: Missing translations may be added as fuzzy
Missing translations SHALL be added as `#, fuzzy` proposals. A fuzzy entry
SHALL become shipped only when a human clears it or the machine gate approves
it under the standing policy; an unreviewed entry SHALL continue to fall back
to English.

#### Scenario: Translator confirms a fuzzy string
- **WHEN** a human translator reviews a fuzzy entry and clears its fuzzy flag
- **THEN** the entry becomes a shipped translation for the next release

#### Scenario: The machine gate approves a fuzzy string
- **WHEN** the machine gate approves a fuzzy entry under the policy
- **THEN** the entry becomes a shipped translation for the next release and
  the approval is recorded in the ledger

#### Scenario: Fuzzy entry remains unreviewed
- **WHEN** a fuzzy entry has been neither reviewed by a human nor approved by
  the machine gate
- **THEN** it continues to fall back to English and is excluded from releases

### Requirement: Translation updates flow through Rosetta
Rosetta SHALL remain a supported source of translations, but it SHALL NOT be
required for a release. A sync MAY use a locally authorized read-only
Launchpad credential to request one-off catalog exports; it SHALL NOT be a CI
dependency, and a release SHALL proceed when no sync has run.

#### Scenario: Translated catalog downloaded from Rosetta
- **WHEN** an authorized sync downloads translated `.po` files from Rosetta
  before a release
- **THEN** the confirmed translations are included in the release and
  unreviewed fuzzy entries continue to fall back to English

#### Scenario: No Rosetta sync has run
- **WHEN** a release is cut without a Launchpad export
- **THEN** the release uses the catalogs already in the repository and is not
  blocked by the missing sync

#### Scenario: CI does not authenticate
- **WHEN** CI runs any translation check
- **THEN** it sends no Launchpad credential and downloads no catalog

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

### Requirement: Translation catalogs are mechanically validated
The system SHALL validate every translation catalog mechanically before it
is accepted: each `po/*.po` SHALL pass `msgfmt --check` (format-specifier
consistency between `msgid` and `msgstr`, escape-sequence correctness, and
plural-entry counts) and SHALL declare a `Plural-Forms` header that matches
the CLDR plural rules for its language (e.g. `nplurals=3` for
ru/uk/pl/be/sr/cs/sk, `nplurals=4` for sl, `nplurals=6` for ar). The check
SHALL run in CI and fail the build on any violation.

#### Scenario: Catalog with placeholder drift is rejected
- **WHEN** a catalog contains a translated string whose format specifiers
  do not match its source string
- **THEN** the mechanical validation fails and CI fails the build

#### Scenario: Catalog with wrong plural forms is rejected
- **WHEN** a catalog declares a `Plural-Forms` header that does not match
  the CLDR plural rules for its language
- **THEN** the mechanical validation fails and CI fails the build

#### Scenario: Valid catalog passes
- **WHEN** a catalog passes `msgfmt --check` and declares the correct
  `Plural-Forms` header for its language
- **THEN** the mechanical validation succeeds

### Requirement: `printf` format placeholders are validated
For entries carrying a `*-format` flag, a `msgstr` SHALL NOT contain a `%`
separated from its conversion letter by whitespace (e.g. `"% s"`, `"% d"`),
which `msgfmt --check` accepts but which renders incorrectly at runtime.
Legitimate positional reordering such as `%2$s ... %1$d` and the literal `%%`
escape SHALL be ignored. A violation SHALL fail the build in CI.

#### Scenario: python-format entry with a spaced token is rejected
- **WHEN** a catalog contains a `#, python-format` entry whose `msgstr` is
  `"...% s..."` while the `msgid` is `"...%s..."`
- **THEN** the mechanical validation fails and CI fails the build

#### Scenario: printf positional reordering passes
- **WHEN** a `python-format` entry's `msgstr` uses only well-formed printf
  tokens, including a legitimate positional reordering such as `%2$s ... %1$d`
- **THEN** the format-placeholder check succeeds for that entry

### Requirement: `str.format` placeholders are validated
For entries whose `msgid` contains a `{...}` replacement field (gettext has no
flag for these, so `msgfmt` validates nothing), each non-empty `msgstr` SHALL
parse without error under `string.Formatter().parse()` and SHALL carry the same
multiset of replacement-field names as the `msgid`. A renamed,
whitespace-corrupted (`"{ count }"` vs `"{count}"`), dropped or extra field
SHALL fail validation. The literal `{{`/`}}` escapes SHALL NOT be counted as
fields. A violation SHALL fail the build in CI.

#### Scenario: format entry whose msgstr renames a field is rejected
- **WHEN** a `msgid` is `"{count} in {dir}"` and its `msgstr` is
  `"{ count } dans {dir}"`
- **THEN** the field-name multiset differs, validation fails, and CI fails
  the build

#### Scenario: format entry with a malformed brace is rejected
- **WHEN** an entry's `msgid` contains a `{...}` field and its `msgstr` has
  an unbalanced brace such as `"{value"`
- **THEN** `string.Formatter().parse()` errors and validation fails the build

#### Scenario: format entry with matching fields passes
- **WHEN** a `msgid` is `"{0} and {1}"` and its `msgstr` reorders to
  `"{1} et {0}"` (indexed fields)
- **THEN** the field-name multisets match and validation succeeds

### Requirement: Validation ignores obsolete and placeholder-free entries
Obsolete (`#~`) entries never compile into a released catalog, so the
validation SHALL ignore them: only shipped (non-obsolete) entries are checked,
and an obsolete entry that a parser surfaces among active ones SHALL be
excluded. An entry whose `msgid` contains no placeholder SHALL NOT be reported,
even when its `msgstr` introduces a stray `%` or `{`.

#### Scenario: entry with no placeholders is unaffected
- **WHEN** an entry's `msgid` contains neither a printf token nor a `{}`
  field and the `msgstr` introduces a stray `%` or `{`
- **THEN** this check does not report the entry and the validation outcome is
  unchanged

### Requirement: Untranslatable plural-hack msgids fail validation
The validation SHALL reject any source msgid that embeds a parenthesised plural
suffix immediately following a word character, such as `Open image file(s)` or
`Save page(s)`. Such a string is not a counted message, so it cannot be
expressed with `ngettext()`, yet no portable equivalent exists for languages
whose plural morphology the bare `(s)` cannot represent. The validation SHALL
fail the build in CI on any such msgid.

#### Scenario: msgid with a parenthesised plural suffix is rejected
- **WHEN** the source msgid set contains a msgid such as
  `"Open image file(s)"`
- **THEN** the mechanical validation fails and CI fails the build, naming the
  offending msgid

#### Scenario: counted text expressed with ngettext passes
- **WHEN** a message requires plural forms and is expressed as a counted
  msgid with a plural msgid and per-form msgstr entries rather than with a
  parenthesised suffix
- **THEN** the plural-hack check succeeds for that message

### Requirement: Parenthesised units and glosses are not plural hacks
Parenthesised text that is not a bare plural suffix SHALL NOT be flagged. In
particular a parenthesised unit, abbreviation or gloss such as `(Mb)`, `(DCT)`
or `(regular expression)` is a legitimate construction.

#### Scenario: parenthesised unit or gloss is not flagged
- **WHEN** a msgid contains a parenthesised unit, abbreviation or gloss such
  as `"Warn if available space less than (Mb)"` or
  `"Compress output with JPEG (DCT) encoding."`
- **THEN** the plural-hack check does not report it and the validation
  outcome for that string is unchanged

### Requirement: Per-catalog hygiene counts are reported
Per catalog, the mechanical validation SHALL report, without failing the
build: (a) the count of obsolete `#~` entries; (b) `#, fuzzy` entries whose
`msgstr` is empty; (c) any `msgstr` not normalised to Unicode NFC. The count
in (a) SHALL be subject to a configurable ceiling initialised at or above the
current total, so the build fails only when the backlog *grows*, not because
it pre-exists.

#### Scenario: hygiene issues are reported without failing
- **WHEN** a catalog contains obsolete entries, empty-fuzzy entries or
  out-of-NFC text, and is within the configured obsolete ceiling
- **THEN** validation prints the per-catalog counts and exits successfully

#### Scenario: obsolete backlog growth is rejected
- **WHEN** a change adds obsolete `#~` entries such that a catalog's count
  exceeds its configured ceiling
- **THEN** validation fails the build, signalling a regression rather than
  the existing backlog

### Requirement: Per-catalog translation defects are reported
Per catalog, the validation SHALL report, without failing: (d) a bare `{}`
field in a `msgid` with other fields, unsafe to reorder; (e) a `msgstr` equal
to a *different* msgid, the signature of a bad `msgmerge` fuzzy binding;
(f) sibling msgids that must differ (e.g. `Select Odd`, `Select Even`) with
identical translations. Conditions (e) and (f) are advisory: they flag a
string for review. A `msgstr` in (e) differing from its own msgid only by case
or accelerator position SHALL NOT be reported.

#### Scenario: mistranslation copied from another msgid is reported
- **WHEN** a catalog translates `Select Odd` as the same text it uses for
  `Select Even`, and that text is the `msgstr` of a different entry
- **THEN** the condition is reported for that catalog and validation exits
  successfully

#### Scenario: msgstr differing only in case from its own msgid is not reported
- **WHEN** an entry's msgid is `"_Ok"` and its `msgstr` is `"_OK"`, which is
  also a msgid in the same catalog
- **THEN** the mistranslation condition is not reported for that entry,
  because the difference from its own msgid is case only

### Requirement: Source-wide msgid defects are reported once
Reported once over the source msgid set: case-only duplicates (e.g.
`Scan Options`/`Scan options`); colon-terminated concatenation fragments with
no placeholder (e.g. `"Error opening device: "`), which pin English word
order; doubled spaces not marking a sentence break; U+03BC where U+00B5 MICRO
SIGN is meant; and msgids over 200 characters (effort warning). The set SHALL
be generated on demand, not read from a committed file, so checks reflect
current source even when the template is stale.

#### Scenario: source msgid defects are reported once
- **WHEN** the source msgid set contains both `"Scan Options"` and
  `"Scan options"`, a log prefix `"Error opening device: "`, and a msgid such
  as `"The following paper sizes are too big to scan:"` that a caller
  concatenates with a list
- **THEN** each condition is reported once for the source msgid set, without
  being repeated per catalog, and validation exits successfully

#### Scenario: concatenation fragment detected with or without trailing space
- **WHEN** the source msgid set contains a msgid ending in `": "` and one
  ending in `":"` with no trailing space
- **THEN** the concatenation-fragment condition is reported for both, because
  both are intended to be followed by a runtime value or list

#### Scenario: legitimate label and tooltip pairs are not reported
- **WHEN** the source msgid set contains `"Both sides"` and
  `"Both sides."`, which are a label and its tooltip rather than a
  near-duplicate defect
- **THEN** no near-duplicate condition is reported for that pair

### Requirement: Keyboard accelerator mismatches are not checked
Keyboard accelerator conditions SHALL NOT be checked: a translation may
relocate its mnemonic onto a character in its own script. Measured against 44
catalogs, requiring the letter to match flagged 558 correct translations, and
treating an absent marker as a defect produced 315 entries whose review status
could not be established. No accelerator check is specified.

#### Scenario: a relocated mnemonic is not reported
- **WHEN** a translation moves a keyboard mnemonic to a different character
- **THEN** no accelerator condition is reported for that entry

### Requirement: The message template is generated with a vendored ITS rule set
The message template generator SHALL extract translatable strings from the
project's Glade/GtkBuilder `.ui` files using gettext's ITS extraction rules for
GtkBuilder XML, taken from a copy vendored in the repository rather than from
the system copy. Generation SHALL NOT require `intltool`, and `gettext` SHALL
be the only external tool the catalog checks need. The generated msgid set
SHALL be unchanged: no msgid may be added or removed relative to the
`intltool` pipeline it replaces.

#### Scenario: generation succeeds without intltool installed
- **WHEN** the message template is generated on a system with `xgettext`,
  `msgcat` and `msgfmt` present but `intltool-extract` absent
- **THEN** generation succeeds and the resulting msgid set contains the
  translatable strings from the `.ui` files

#### Scenario: the extracted msgid set is unchanged by the mechanism
- **WHEN** the msgid set generated with the vendored ITS rules is compared
  with the set produced by the `intltool`-based pipeline it replaces
- **THEN** the two sets contain exactly the same msgids, with none present in
  only one of them

#### Scenario: `.ui` strings are missing from the generated set
- **WHEN** the generated msgid set contains none of the translatable strings
  from the `.ui` files, for instance because the ITS rules cannot be resolved
- **THEN** validation fails, rather than reporting a clean result over a set
  that silently omits every string from the user interface definition

### Requirement: Metadata strings are extracted into the message template

The message template SHALL extract translatable strings from the AppStream
metainfo using a vendored `metainfo.its`, and from the desktop entry using
gettext's Desktop parser. The desktop `Name` and `Keywords` SHALL be excluded.
Every extracted msgid SHALL name its metadata source, and the template SHALL
still be generated with gettext alone.

#### Scenario: Metainfo strings are extracted
- **WHEN** the message template is generated
- **THEN** it contains the translatable metainfo summary and description
  strings

#### Scenario: The desktop comment is extracted
- **WHEN** the message template is generated
- **THEN** it contains the desktop entry's `Comment` value

#### Scenario: The desktop brand and keywords are excluded
- **WHEN** the message template is generated
- **THEN** it contains neither the desktop `Name` value nor the `Keywords`
  value as a msgid from the desktop file

#### Scenario: Metadata references are recorded
- **WHEN** a msgid is extracted from the metainfo or the desktop entry
- **THEN** its template entry names the metadata file it came from

#### Scenario: A missing metadata source fails generation
- **WHEN** the metainfo or desktop source file is absent
- **THEN** generation exits non-zero rather than silently omitting its strings

### Requirement: Vendored ITS rules are compared with the installed copy

Because a vendored copy can drift from upstream, the validation SHALL compare
each vendored pair against the installed copy and report any difference. The
comparison SHALL be advisory and SHALL NOT fail the build: a difference means
this project's copy may be behind, not that the generated template is wrong.
The report SHALL name the files and state whether the installed copy is
absent, so an absent copy is distinguishable from an identical one.

#### Scenario: vendored rules differ from the installed copy
- **WHEN** the ITS rules installed on the system differ in content from a
  vendored copy
- **THEN** the difference is reported, naming both files, and validation exits
  successfully

#### Scenario: no ITS rules are installed on the system
- **WHEN** the system has no copy of a vendored ITS rule set to compare
  against
- **THEN** the report states that no installed copy was found, which is
  distinguishable from a matching copy, and generation still uses the
  vendored rules

#### Scenario: metainfo rules differ from the installed copy
- **WHEN** the installed metainfo ITS rules differ from the vendored pair
- **THEN** the difference is reported for the metainfo pair, naming both
  files, and validation exits successfully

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

### Requirement: Each upstream trigger is read from its own public surface
The template SHALL be read from the Launchpad JSON API resource for the
translation template, using its `date_last_updated` and HTTP entity tag with a
conditional request, so an unchanged template transfers no response body. Each
language's last-changed timestamp SHALL be read from the public series
translation page on every run, because a translation can change without the
template changing.

#### Scenario: The message set changed
- **WHEN** the template's entity tag or `date_last_updated` differs from the
  baseline and the series translation page is readable
- **THEN** the check reports that the template changed and exits successfully

#### Scenario: A translation changed but the template did not
- **WHEN** the template's entity tag matches the baseline but a language's
  last-changed time on the series translation page is newer than that language
  in the baseline
- **THEN** the check reports that language as changed, with its new
  untranslated and unreviewed counts, and exits successfully

#### Scenario: A new language appears
- **WHEN** the series translation page lists a language that is absent from the
  baseline
- **THEN** the check reports that language as new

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

### Requirement: Local message template staleness is detected against a baseline
The check SHALL report when the locally generated `.pot` has moved relative to
the message set of the last pot uploaded to Launchpad, so the maintainer knows
a new pot is ready to push. It SHALL be answered from local state: the baseline
records the uploaded pot's fingerprint, compared against the freshly generated
message set. It SHALL NOT read that message set from Launchpad, which would
require authentication.

#### Scenario: New source strings are ready to upload
- **WHEN** the locally generated message set contains an `msgid` that is
  absent from the recorded uploaded-pot fingerprint
- **THEN** the check reports that the local template is stale, names the
  change, and exits successfully

### Requirement: The uploaded-pot fingerprint covers only the message set
The fingerprint SHALL be derived from the message set only: the sorted, unique
`msgid` strings of the generated template, ignoring the volatile header
(creation date, package version) and the `#: file:line` reference comments. A
difference that leaves the message set unchanged — a string moved between
source files, or a different gettext version reordering output — SHALL NOT
count as a change.

#### Scenario: Only line references moved
- **WHEN** a string is moved between source files so its `#: file:line`
  reference changes but the set of `msgid` strings is unchanged
- **THEN** the check reports no local template change

#### Scenario: Only volatile headers changed
- **WHEN** regenerating the template changes its creation date or package
  version header but the set of `msgid` strings is unchanged
- **THEN** the check reports no local template change

#### Scenario: Reordering is ignored
- **WHEN** a different gettext version emits the same `msgid` set in a
  different order
- **THEN** the check reports no local template change, because the sorted
  fingerprint is unchanged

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

### Requirement: Undetermined state is distinct from unchanged
The check SHALL NOT report a unit as unchanged unless it actually read that
unit's current state. When it cannot determine a unit's state — a failed
request, an unexpected API shape, or a series page that cannot be parsed into
language records — it SHALL report that unit as not determined and exit
non-zero, distinguishable from both "changed" and "unchanged". A unit that
could be read SHALL still be reported.

#### Scenario: The series translation page cannot be parsed
- **WHEN** the template read succeeds but the series translation page's
  structure no longer matches what the parser expects
- **THEN** the check reports the template result, reports the per-language
  detail as not determined, and exits non-zero

#### Scenario: The API cannot be read
- **WHEN** the API request fails, times out, or returns an unexpected shape
  such that the template state cannot be determined
- **THEN** the per-language result is still reported and the check exits
  non-zero

#### Scenario: Undetermined state does not advance the baseline
- **WHEN** the check is asked to advance the baseline but any part of the state
  could not be determined
- **THEN** it refuses and leaves the baseline unchanged

### Requirement: The check is not a release gate
The check SHALL NOT be wired into the release gate: the default exit SHALL be
successful when the state was read, whether or not a change was found. CI MAY
request a non-zero exit on change through an explicit option.

#### Scenario: A change does not fail the default run
- **WHEN** the check detects that a change occurred and is run without the
  explicit fail-on-change option
- **THEN** it prints its report and exits successfully

#### Scenario: Explicit fail-on-change
- **WHEN** the check is run with the fail-on-change option and a change is
  detected
- **THEN** it exits non-zero, and when no change is detected it exits zero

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

### Requirement: The message template names every source of a shared msgid

The message template SHALL list the source reference of each occurrence
of a msgid, including when one string appears in both Python sources and
GtkBuilder `.ui` files. Merging the per-language templates SHALL NOT
discard the references of a duplicate entry.

#### Scenario: A string used in Python and in a `.ui` file lists both

- **WHEN** the same translatable string appears in a Python module and in
  a GtkBuilder `.ui` file
- **THEN** the generated template contains one entry for it whose
  references name both the module and the `.ui` file

#### Scenario: A `.ui`-only string keeps its `.ui` reference

- **WHEN** a translatable string appears only in a GtkBuilder `.ui` file
- **THEN** its entry in the generated template references that `.ui` file

#### Scenario: Merging leaves the msgid set unchanged

- **WHEN** the per-language templates are merged into the message template
- **THEN** no msgid is added or removed by the merge, only references are
  combined

### Requirement: Mnemonic-only duplicate msgids are reported once

The validation SHALL report, once over the source msgid set, each group
of msgids that become identical when keyboard-mnemonic markers are
removed, naming every member of the group. The report SHALL be advisory
and SHALL NOT fail validation.

#### Scenario: A mnemonic-only pair is reported

- **WHEN** the source msgid set contains both `Copy` and `_Copy`
- **THEN** one report names both members of the group, and validation
  exits successfully

#### Scenario: The marker may sit anywhere in the msgid

- **WHEN** the source msgid set contains `Cu_t` and `Cut`, and separately
  `Zoom _in` and `Zoom in`
- **THEN** a report is produced for each group

#### Scenario: Msgids that differ by more than a marker are not reported

- **WHEN** the source msgid set contains `Save` and `Save as…`
- **THEN** no report is produced for that pair

#### Scenario: Translations are not inspected

- **WHEN** the source defines one msgid `Copy` and a catalog translates it
  with a marker on a character the source did not mark
- **THEN** nothing is reported for that entry, because the comparison is
  between source msgids and no translation is examined

### Requirement: Coverage is measured against the current template

Coverage reports SHALL compare each catalog with the current `.pot` and SHALL
report shipped, fuzzy, missing, stale and obsolete entries per language. The
denominator SHALL be the current source, not the catalog's own entry count.

#### Scenario: A catalog behind the template reports real coverage

- **WHEN** a catalog has 558 entries of which 549 are shipped while the
  template has 665 msgids
- **THEN** the report gives the coverage as 549 of 665, not 549 of 558

#### Scenario: Missing and stale entries are distinguished

- **WHEN** a catalog lacks a template msgid and also contains an entry whose
  msgid is no longer in the template
- **THEN** the report counts the first as missing and the second as stale

### Requirement: Merge is deterministic and records the previous msgid

A maintained command SHALL regenerate the template and update catalogs in one
deterministic step. By default it SHALL update every catalog; when the user
names languages it SHALL update only those catalogs. For every changed entry it
SHALL record the previous msgid, and it SHALL NOT silently adopt a `msgmerge`
fuzzy match as a translation. A name with no matching catalog SHALL fail the
command before it writes the template or any catalog.

#### Scenario: A changed entry keeps its previous msgid

- **WHEN** the template changes the msgid of an entry that has a translation
- **THEN** the merge records the previous msgid beside the new entry

#### Scenario: A msgmerge fuzzy match is not adopted

- **WHEN** `msgmerge` proposes a fuzzy match for a new msgid
- **THEN** the merge leaves the entry fuzzy and does not clear it

#### Scenario: No language selection refreshes every catalog

- **WHEN** the merge command runs without naming any language
- **THEN** it merges every catalog under the source directory

#### Scenario: A named selection refreshes only those catalogs

- **WHEN** the merge command names a subset of languages
- **THEN** it merges those catalogs and leaves every other catalog unchanged

#### Scenario: A scoped merge matches the full merge

- **WHEN** one catalog is merged in a scoped run and another run merges all
  catalogs against the same template
- **THEN** the selected catalog is byte-identical in both runs

#### Scenario: An unknown language writes nothing

- **WHEN** the merge command names a language with no matching catalog
- **THEN** it exits non-zero, names the available languages, and leaves the
  template and every catalog unchanged

#### Scenario: A second run on unchanged inputs changes nothing

- **WHEN** the merge command runs twice with the same template and catalog
- **THEN** the second run changes no catalog

### Requirement: Fuzzy proposals are validated as if shipped

Every fuzzy entry SHALL receive the same placeholder, plural, markup and
render checks as a non-fuzzy entry. A test-only compiled catalog SHALL format
every message with generated arguments so that a Python `%` error is caught
before the entry can be approved.

#### Scenario: A fuzzy entry carries a runtime fault

- **WHEN** a fuzzy entry's msgstr would raise a `TypeError` or `ValueError`
  when formatted with its source arguments
- **THEN** validation fails and the entry cannot be approved

#### Scenario: A fuzzy entry passes every check

- **WHEN** a fuzzy entry passes the placeholder, plural, markup and render
  checks
- **THEN** the entry remains eligible for human or machine approval

### Requirement: Translator context travels with the template

The template SHALL carry `TRANSLATORS:` comments, widget and action context,
and a glossary so that short labels such as `Select` or `Pan` are unambiguous
to a human or a model.

#### Scenario: A short label carries context

- **WHEN** the template contains a short label such as `Pan`
- **THEN** its entry names the widget, the action and the intended meaning

### Requirement: Release reports real coverage and English fallbacks

A release build SHALL report per-language coverage against the current
template and the number of messages that fall back to English. It SHALL NOT
report a catalog's own entry count as coverage.

#### Scenario: Release reports fallbacks

- **WHEN** a release is built for a language with missing or unapproved
  entries
- **THEN** the report names the language's coverage against the template and
  the count of English fallbacks

### Requirement: The pre-2026 snapshot is preserved as the human reference

The merge and audit tooling SHALL preserve the pre-2026 Launchpad snapshot as
a read-only human reference, and SHALL NOT overwrite it when catalogs are
refreshed.

#### Scenario: A refresh leaves the snapshot intact

- **WHEN** the catalogs are merged after a template change
- **THEN** the pre-2026 snapshot is unchanged and still available to the
  approval audit
