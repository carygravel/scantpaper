# djvu-export Specification

## Purpose

Defines what a saved DjVu file carries beyond the page image: the page's OCR
text layer, its annotation layer and the document metadata, encoded so that
non-ASCII content survives the save.

## Requirements

### Requirement: Saved DjVu page carries the page text layer

When a page being saved has a text layer, that page in the output DjVu SHALL
carry the text layer, so extracting the text of the page returns its words.

#### Scenario: Saving a page with OCR text

- **WHEN** the user saves a page that has a text layer as a DjVu
- **THEN** extracting the text of that page returns the words of the layer

#### Scenario: Saving a page without text

- **WHEN** the user saves a page that has no text layer as a DjVu
- **THEN** the page is saved without a text layer
- **AND** the save completes normally

### Requirement: Saved DjVu page carries the page annotation layer

When a page being saved has an annotation layer, that page in the output DjVu
SHALL carry the annotation layer, so reading the page's annotations returns
the layer's items.

#### Scenario: Saving a page with annotations

- **WHEN** the user saves a page that has an annotation layer as a DjVu
- **THEN** reading the annotations of that page returns the layer's items

#### Scenario: Saving a page without annotations

- **WHEN** the user saves a page that has no annotation layer as a DjVu
- **THEN** the page is saved without an annotation layer
- **AND** the save completes normally

### Requirement: Each page keeps its own layers

In a multi-page export, each page's text and annotation layers SHALL be
embedded in that page, so layers that differ between pages stay distinct.

#### Scenario: Two pages with different text

- **WHEN** the user saves two pages whose text layers hold different words as
  one DjVu
- **THEN** the text of the first page returns its own words
- **AND** the text of the second page returns its own words

### Requirement: Embedded payloads are UTF-8

The text layer, the annotation layer and the metadata SHALL be written to the
DjVu as UTF-8, independent of the process locale, so characters outside the
locale's charset survive the save.

#### Scenario: Non-ASCII text under a non-UTF-8 locale

- **WHEN** the locale's encoding cannot represent a character in the page's
  text layer
- **AND** the user saves the page as a DjVu
- **THEN** the save succeeds
- **AND** extracting the text returns the original characters

#### Scenario: Non-ASCII metadata under a non-UTF-8 locale

- **WHEN** the locale's encoding cannot represent a character in the document
  metadata
- **AND** the user saves the document as a DjVu
- **THEN** the save succeeds
- **AND** reading the metadata returns the original characters

### Requirement: Saved DjVu carries the document metadata

When a save is given document metadata, the saved DjVu SHALL carry the mapped
metadata fields.

#### Scenario: Metadata is written to the merged file

- **WHEN** the user saves a multi-page document as a DjVu with a title
- **THEN** reading the metadata of the saved DjVu returns that title

### Requirement: Unusable stored layers do not abort the save

A layer that is absent, empty or cannot be parsed from the stored data SHALL
be skipped, and an unparseable layer SHALL be reported as a logged warning
while the save completes.

#### Scenario: A stored layer is not valid data

- **WHEN** a page's stored text layer cannot be parsed while the page is saved
  as a DjVu
- **THEN** that layer is omitted from the output
- **AND** the save completes
- **AND** the skipped layer is logged as a warning

### Requirement: A failed embedding fails the save

If writing a layer or the metadata into the DjVu fails, the save SHALL report
an error naming the failed item and SHALL NOT report the export as completed.

#### Scenario: The embedding command fails

- **WHEN** the command that embeds a layer returns a failure status
- **THEN** the save reports an error naming the layer
- **AND** the save is not reported as completed
