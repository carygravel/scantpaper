# Design

## Context

See `proposal.md` for motivation and
`specs/metadata-suggestions/spec.md` for the behavior contract.

The save dialog (`src/scantpaper/dialog/save.py`) is shared by the save flow
(`src/scantpaper/file_menu_mixins.py`) and the email flow
(`src/scantpaper/tools_menu_mixins.py`). Both already pass page range,
metadata values, and the persisted `title-suggestions`,
`author-suggestions`, `subject-suggestions`, and `keywords-suggestions`
lists to it.

OCR text layers are stored per page as hOCR-derived JSON. Each box carries
text, bounding box, and, when produced by scantpaper's own OCR, font size and
confidence (`src/scantpaper/bboxtree.py`). Imported PDF and DjVu text layers
may carry only words and boxes; layout scoring must therefore degrade
gracefully when font metrics are absent.

Page text lives in the document worker's SQLite database, so the dialog
cannot read it directly on the GTK thread. The page range control only offers
`selected` and `all`, and `Document.get_page_index()` already resolves both
against the page list.

The effect of setting a metadata property today is to update the widget and
immediately call `add_to_suggestions([newval])`. The button must not use
that side effect, while the save path must keep it.

## Goals / Non-Goals

**Goals:**

- Keep all extraction logic pure, deterministic, GTK-free, and testable on
  plain text layers.
- Fill every field with a robust candidate when the OCR text supports one,
  and leave unsupported fields untouched.
- Make date extraction localized without maintaining month-name and
  locale tables in the project.
- Keep the click responsive for large documents and avoid blocking the GTK
  thread on the document worker.

**Non-Goals:**

- No automatic metadata population when opening the dialog or finishing OCR.
- No machine-learning models, remote services, or bundled corpora.
- No new dialog for reviewing individual candidates. The filled fields are
  normal editable widgets, so the user can correct them before saving.
- No changes to how saved metadata is written to PDF, DjVu, or the config
  file.
- No undo integration; the button changes dialog fields only.
- No per-field source attribution or confidence display in the UI.

## Decisions

### Pure extraction module

Add `src/scantpaper/metadata.py` containing the extraction rules and a small
result type:

- `PageText` carries a page's optional hOCR JSON and whether it is the first
  or last selected page.
- `MetadataSuggestions` has optional `title`, `author`, `subject`,
  `keywords`, and `date` fields plus a `has_ocr_text` flag.
- `suggest_metadata(pages, *, language, suggestions) -> MetadataSuggestions`
  is the single entry point. `language` is the configured OCR language string
  and `suggestions` holds the persisted suggestion lists.

The module may use `Bboxtree` to parse text layers and build line-level word
groupings, but imports no GTK or application window state. This keeps the
bulk of the behavior testable without a display and keeps the dialog a thin
adapter.

### Asynchronous page text loading

Add a document-worker request that takes page IDs (or resolved page indices)
and returns each page's `text_layer` string without loading images. A
document-level helper resolves the current page range with the existing
`get_page_index()` semantics, then sends that request.

On button click, the dialog:

1. Disables the button and asks the provider for the current page range.
2. In the finished callback, re-checks that the dialog is still open and
   still the active one.
3. Runs `suggest_metadata()` on the returned text layers.
4. Applies non-`None` suggestions, or shows the "no OCR text" message when
   `has_ocr_text` is false; re-enables the button.

Errors from page-range resolution use the existing error callback messages
(e.g. no pages selected). The request does not modify pages, create undo
entries, or enqueue OCR. Loading text layers is fast, but using the worker
queue still honors the architecture that owns the database connection.

### Dialog integration

`Save` accepts a page-text provider callback and the configured OCR language.
The Document Metadata frame gets a **Suggest from OCR** button next to the
field grid. One callback in the module adapts both flows; file save and email
construct the dialog with their existing settings and the shared provider.

Applying a suggestion uses a new private setter path (or an optional
`add_suggestion=False` argument on the existing setters) that updates the
widget text and internal fallback value without touching completion history.
Saving continues to go through `update_config_dict()` and the existing
metadata persistence, which adds values to suggestions exactly as before.

For a date suggestion, the dialog activates the **Specify** check button and
then sets the existing `meta_datetime` property, so the entry is visible and
used instead of "Now". No time component is invented; the date is written in
the existing ISO date form the control accepts.

### Text extraction building blocks

Line grouping walks the parsed boxes, groups `word` boxes under their
`line`/header/footer ancestors, and keeps text, bbox, font size, confidence,
and structural type. A line's font size is the median/max word size for that
line; page median is computed over non-empty lines. Lines repeated on many
selected pages (identical normalized text in similar vertical bands) are
classified as running headers/footers and down-ranked.

Confidence is used only when present, to prefer higher-confidence words and
to filter a term only when a candidate is dominated by very low-confidence
boxes. Documents without confidence or font metrics still work through
text-shape, order, and position rules.

### Title

Rank line candidates from the first selected page:

- Positive signals: larger font ratio against page median, top-of-page
  position, horizontal centering, header type, short length, and proximity to
  the page top.
- Negative signals: page number, URL/email, pure date, a line matching a
  frequent running header, a terminal sentence period in a long line, and
  address-like lines.
- Merge adjacent lines near the top whose font sizes are close and whose
  vertical gap is small, joining with a space. Stop merging at an author,
  date, or subject line.
- If font metrics are absent, choose the earliest short non-address line near
  the top that is not a page number or date, with the same exclusions.

The highest-scoring candidate is used. If `title-suggestions` contains an
exact normalized match near the top (or a close match with minor OCR damage),
prefer the stored spelling, mirroring the author lexicon behavior. No
candidate is produced when every line is excluded (for example, a page with
only a date and page number).

### Author

The stored `author-suggestions` entries are the first-pass lexicon:

- Normalize both suggestion and OCR line by Unicode NFKC, case folding,
  punctuation-to-space, and whitespace collapsing. Accent-insensitive and
  whitespace-insensitive forms are secondary comparisons.
- Match a suggestion as a token sequence appearing in the text, accepting
  `First Last` and `Last, First` forms. Rank by context: byline near the
  title, top of first page, signature area of the last page, then body
  occurrences. Use the stored spelling in the result.
- If exact matching fails, compare name-shaped lines near the top or after a
  signature phrase against suggestions using `difflib.SequenceMatcher`, with a
  conservative similarity threshold (about 0.85) and the same token-count
  guard. Use the stored spelling, not the OCR spelling.

Without a matching suggestion, apply ordered patterns:

1. Explicit bylines on the first page near the title: `By`, `Written by`,
   `Prepared by`, `Author:`, `Von`, `Par`, `Por`, with localization of those
   common labels in a small built-in table.
2. Copyright lines: `© <year> <name>`, `Copyright <year> by <name>`.
3. A short title-cased name line directly below the title, not overlapping a
   date, address, URL, or subject line.
4. A signature: a closing phrase such as `Sincerely`, `Regards`,
   `Yours sincerely`, or `Mit freundlichen Grüßen`, followed by a short name
   line on the last selected page.

Candidate names are validated as name-shaped: one to four tokens, letters
plus common name punctuation, no digits/URLs/emails, and not a document-type
word or date. Join wrapped name lines only when the result fits that shape.
Take the highest-ranked valid candidate.

### Subject

The subject extractor tries three sources in order:

1. An explicit label near the top of the first page: `Subject:`, `Betreff:`,
   `Objet:`, `Asunto:`, `Oggetto:`, `Onderwerp:`, and similar short labels,
   taking the remainder of that line. If the remainder is empty, join the next
   non-empty line.
2. A document-type heading in the top few lines or title candidate: invoice,
   receipt, contract, statement, report, certificate, minutes, CV/resume,
   manual, letter, prescription (and localized variants in a small table).
   Return the heading text as found, not an invented English label.
3. A subtitle directly below the title: a short line whose font size is
   smaller than the title but larger than body text (or, without font
   metrics, the line immediately following the title), excluding the chosen
   author line, dates, addresses, and page numbers.

If none applies, return no subject.

### Keywords

Keywords use local term statistics over a bounded sample of the selected page
text: first page, last page, and up to the first few interior pages, so very
large documents stay fast.

- Tokenize lowercased alphabetic words (Unicode letters plus internal
  hyphens/apostrophes), keeping a display form from the most common original
  casing.
- Filter tokens shorter than four characters, numbers/dates, URLs/emails,
  and low-confidence tokens when metrics exist.
- Remove stopwords using a small curated table for the main OCR languages
  (English, German, French, Spanish, Italian, Portuguese, Dutch). Unsupported
  languages skip stopword removal rather than falling back to English.
- Score terms by frequency across the sample, with boosts for appearing in
  the title, subject, or a larger/heading line, and penalties for terms
  appearing identically on nearly every page (likely header/footer text) and
  for document-structure words. Stable tie-breaking uses first occurrence.
- Take the top three to six terms above a minimum frequency/score threshold
  and join them with `, `. Check against `keywords-suggestions` only to keep
  the stored display spelling when normalized forms match; do not add to it.

If no term clears the threshold, return no keywords.

### Date

Use `dateparser` for localized absolute dates. It is packaged as
`python3-dateparser` across Debian/Ubuntu and Fedora/openSUSE. Add it to
`pyproject.toml` and document it in README. Keep the usage wrapper
compatible with both the 1.1.x series in older Ubuntu releases and current
1.5.x releases: use `dateparser.search.search_dates` with supported language
codes and strict parsing, avoiding newer settings.

Language selection maps the configured OCR language (e.g. `deu`, `eng+deu`,
or an ISO-639-1 code) to ISO-639-1 codes using the existing `iso639` library,
falling back to the UI locale and then English. Map Tesseract's ISO 639-3
codes to the ISO 639-1 values dateparser expects.

Steps on the first selected page (and the last page only for a signature-area
date if the first yields nothing):

1. Split lines into text; identify labelled date lines by a small label table
   (`Date:`, `Datum:`, `Fecha:`, `Fecha de`, `Data:`, `Dated`, etc.) and
   excluded labels (`Due`, `Due date`, `Fällig`, `Expiry`, `Born`, `DOB`,
   `Geburt`, etc.).
2. Call strict absolute date search on candidate line text; reject relative
   expressions and empty results. Validate year against a plausible range
   (roughly 1900 through next calendar year) and reject future dates beyond a
   small grace.
3. Score candidates: labelled document-date line highest; excluded-label line
   rejected; near-title/top position next; signature-area last-page date next;
   unlabelled body date lowest. Prefer a full day-month-year over month-year.
4. Choose the highest-scoring candidate (deterministic tie-break by page
   order then line order) and output its date.

`dateparser` lacks type hints; wrap it in a typed helper in `metadata.py`
with an isolated import and explicit return types so `ty check .` stays
clean without globally disabling a rule. If `dateparser` is somehow absent at
import time, date extraction returns no candidate while other fields still
work; packaging makes it a normal required dependency.

### Subject/Title/Author interplay

Extraction runs independently per field, then a final cleanup removes
duplicate assignments where one field would otherwise repeat another (for
example, the title line chosen as both title and subtitle subject). Explicit
subject lines are never overwritten by a document-type heading. Author
selection excludes the chosen title text so a title line cannot become a
byline name.

## Risks / Trade-offs

- **Heuristic errors**: OCR layouts vary widely; a wrong suggestion can
  replace a correct existing value. Mitigations: the action is explicit,
  fields remain editable, no candidate means no change, and suggestions are
  never added to completion history until save.
- **Worker request timing**: the document worker may be busy with another
  job. The button is disabled while waiting and the callback checks dialog
  identity; extraction still runs off no new thread of its own.
- **Dateparser version drift**: 1.1.x in older distributions and 1.5.x in
  current ones may differ on edge formats. The design limits labels and
  settings to the intersection, validates years independently, and tests the
  supported patterns.
- **Stopword coverage**: the small built-in tables cannot cover every
  language. Unsupported languages simply rank all terms, which may include
  function words; this is a quality trade-off instead of a correctness
  failure.
- **Imported text layers**: PDF/DjVu layers lack font size and confidence.
  Title, subject, and author still have position/text fallbacks, but results
  are less strong than for native OCR; no candidate is better than a
  confident wrong one.

## Open Questions

None blocking the specification or task breakdown.
