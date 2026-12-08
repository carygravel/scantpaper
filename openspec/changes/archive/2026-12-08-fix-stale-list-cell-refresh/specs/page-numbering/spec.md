# Spec Delta

## MODIFIED Requirements

### Requirement: Page numbers are always consecutive
The displayed page number SHALL always equal the page's 1-based position in
the document. After any operation that adds, removes, or reorders pages, page
numbers SHALL be re-derived from the new positions so that numbers are exactly
1..n with no gaps and no duplicates.

#### Scenario: Deleting a page renumbers the remainder
- **WHEN** a page is deleted from a document with pages 1..5
- **THEN** the remaining pages SHALL be renumbered 1..4 consecutively

#### Scenario: Inserting a page renumbers subsequent pages
- **WHEN** a page is inserted after position 2 in a 5-page document
- **THEN** the new page SHALL be numbered 3 and the former pages 3..5 SHALL be
  renumbered 4..6

#### Scenario: Page numbers match positions after reordering
- **WHEN** pages are reordered by drag-and-drop
- **THEN** every page SHALL be renumbered so that number equals position in the
  new order

#### Scenario: Renumbering repaints the displayed numbers
- **WHEN** pages are renumbered after a delete, insert, paste or reorder
- **THEN** the page-number column SHALL display the new 1..n numbers
  immediately, without requiring another action to refresh it
- **AND** the current page selection SHALL be preserved
