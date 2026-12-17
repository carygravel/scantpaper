# metadata-suggestions Specification

## Purpose

Lets a user fill the save dialog's document metadata fields on demand from the
text layer already present on the selected pages, using deterministic local
extraction rules.

## Requirements

### Requirement: Save dialog offers on-demand metadata suggestion
The Document Metadata frame of the save dialog, including the email flow that
reuses it, SHALL include a labelled **Suggest from OCR** button. Activating it
SHALL attempt to fill every metadata field from the current page range.

#### Scenario: Button is shown with metadata
- **WHEN** the save dialog shows the Document Metadata frame
- **THEN** it includes a **Suggest from OCR** button

#### Scenario: Email dialog offers the button
- **WHEN** the email dialog shows the Document Metadata frame
- **THEN** it includes a **Suggest from OCR** button

#### Scenario: All metadata fields are evaluated
- **WHEN** the current page range has OCR text for title, author, subject,
  keywords, and date
- **THEN** activating the button fills all five fields

### Requirement: Found values replace current field values
For each metadata field with a candidate, activating **Suggest from OCR** SHALL
replace the current field value, including values loaded from configuration or
imported document metadata. A field with no candidate SHALL keep its existing
value.

#### Scenario: Existing values are replaced
- **WHEN** the title field contains a previous value and OCR suggests a new
  title
- **THEN** activating the button replaces the title with the suggested text

#### Scenario: Missing candidate leaves a field unchanged
- **WHEN** no date candidate is found and the date field has a current value
- **THEN** the date field keeps its current value

### Requirement: Suggestions use the current page range
The button SHALL derive its candidates only from pages in the dialog's current
page range.

#### Scenario: Changing the page range changes the suggestion source
- **WHEN** the page range changes from page 1 to page 2 and the user activates
  the button
- **THEN** title and date candidates come from page 2, not page 1

### Requirement: Suggestion does not alter the document or run OCR
Activating the button SHALL NOT run OCR, modify page text layers or stored
images, or create an undo action.

#### Scenario: Pages and history are untouched
- **WHEN** the user activates the button
- **THEN** every page keeps its existing text layer and stored image
- **AND** the document has no new undo step

### Requirement: Missing OCR is reported without changes
When no page in the current range has a non-empty text layer, activating the
button SHALL leave every metadata field unchanged and report that no OCR text
is available.

#### Scenario: No OCR text in range
- **WHEN** no page in the current range has OCR text and the user activates the
  button
- **THEN** no metadata field changes
- **AND** the user is told that no OCR text was found

### Requirement: Title is chosen from top-page layout
When the first page in range has OCR text, the title candidate SHALL be a
prominent line or merged adjacent lines near the top of that page, using font
size when recorded and avoiding text repeated as a running header or footer.

#### Scenario: Larger top line becomes the title
- **WHEN** the first page has a large top line and smaller body lines
- **THEN** the large top line is filled as the title

#### Scenario: Wrapped title lines are joined
- **WHEN** a large title wraps across adjacent lines of matching size
- **THEN** the lines are joined into one title

#### Scenario: Running header is not the title
- **WHEN** a small header repeats on every page and a larger unique line
  appears at the top of page 1
- **THEN** the unique larger line is chosen as the title

#### Scenario: Text-only layer still yields a title candidate
- **WHEN** the first page has a text layer without font metrics and a short top
  line that is not an address, date, or page number
- **THEN** that top line is used as the title

### Requirement: Author reuses stored author suggestions first
Before deriving an author from layout or byline patterns, the system SHALL
check stored author suggestions against the selected pages' text. A stored
author appearing in an author-like context, or as a close match with minor OCR
errors, SHALL be used with the stored spelling. Normalisation ignores case,
punctuation, whitespace, and accents.

#### Scenario: Stored author appears in a byline
- **WHEN** the OCR text contains `By jane doe` and the stored author suggestions
  include `Jane Doe`
- **THEN** the author field is filled with `Jane Doe`

#### Scenario: Close OCR error matches a stored author
- **WHEN** the OCR text contains `By J4ne Doe` and the stored author suggestions
  include `Jane Doe`
- **THEN** the author field is filled with `Jane Doe`

### Requirement: Author falls back to byline and signature patterns
When no stored author suggestion matches, the system SHALL derive an author
from explicit byline text, copyright lines, or a signature block near the end
of the selected pages.

#### Scenario: Byline names the author
- **WHEN** the text contains a `By Jane Doe` line below the title and no stored
  author matches
- **THEN** the author field is filled with `Jane Doe`

#### Scenario: Signature block names the author
- **WHEN** the last selected page ends with `Sincerely,` followed by a short
  name line
- **THEN** the name line is filled as the author

#### Scenario: Copyright line names the author
- **WHEN** the text contains `Copyright 2024 by Jane Doe` and no stored author
  matches
- **THEN** the author field is filled with `Jane Doe`

### Requirement: Subject uses explicit subject lines or document headings
The subject candidate SHALL be taken first from an explicit subject line near
the top of the first page, then from a document-type heading, and then from a
subtitle line below the title.

#### Scenario: Explicit subject line
- **WHEN** the top of page 1 contains `Subject: Annual Budget`
- **THEN** the subject field is filled with `Annual Budget`

#### Scenario: Document-type heading
- **WHEN** no explicit subject line exists and the heading reads `Invoice`
- **THEN** the subject field is filled with `Invoice`

#### Scenario: Subtitle below the title
- **WHEN** no explicit subject line or document-type heading exists and a
  subtitle sits directly below the title
- **THEN** the subtitle is filled as the subject

### Requirement: Keywords are ranked terms from the selected pages
The system SHALL fill the keywords field with a small, ordered set of
significant terms joined by commas, derived from the selected pages' text.
Common function words and numeric-only tokens SHALL be excluded.

#### Scenario: Repeated topic words become keywords
- **WHEN** the selected pages discuss `invoice` and `payment` repeatedly among
  common function words
- **THEN** the keywords field contains `invoice` and `payment` as
  comma-separated terms
- **AND** common function words are not included

### Requirement: Dates are absolute and parsed in the document language
The system SHALL fill the date from an absolute date found on the first
selected page, using the document's OCR language. Relative expressions and
dates outside a plausible year range SHALL NOT produce a date candidate.

#### Scenario: Labelled localized date
- **WHEN** page 1 contains `Datum: 31. März 2024` and the OCR language is
  German
- **THEN** the date field is set to 2024-03-31

#### Scenario: Relative date is ignored
- **WHEN** page 1 contains `tomorrow` and no absolute date
- **THEN** no date candidate is produced

#### Scenario: Implausible year is ignored
- **WHEN** page 1 contains a date with a year far outside the plausible range
- **THEN** no date candidate is produced from that date

### Requirement: Labelled date outranks conflicting dates
When several dates are present on the first page, a labelled document date
SHALL outrank unlabelled dates, and dates labelled as due, birth, or expiry
SHALL NOT be chosen as the document date.

#### Scenario: Invoice date versus due date
- **WHEN** page 1 shows `Date: 2024-03-31` and `Due date: 2024-04-15`
- **THEN** the date field is set to 2024-03-31

### Requirement: A suggested date is made visible
When a date candidate replaces the date field, the dialog SHALL switch the
date control to **Specify** so the suggested date is shown in the date entry.

#### Scenario: Detected date is visible
- **WHEN** the button fills a date candidate
- **THEN** the **Specify** control is active
- **AND** the date entry shows the suggested date

### Requirement: Suggestion fills do not change completion history
Filling fields from OCR suggestions SHALL NOT add the suggested values to the
metadata completion suggestion lists. A value SHALL enter those lists only
through the existing save path.

#### Scenario: Completion history is unchanged on click
- **WHEN** the stored title suggestions are `["Old"]` and the button fills
  `New`
- **THEN** the title suggestion list remains `["Old"]`

#### Scenario: Saving adds the value as before
- **WHEN** the button fills `New` and the user saves the document
- **THEN** `New` is added to the stored title suggestions
