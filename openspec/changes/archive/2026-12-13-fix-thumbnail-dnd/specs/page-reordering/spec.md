# Spec Delta

## ADDED Requirements

### Requirement: The dragged subject is the row under the pointer

When a row drag starts, the pages to move SHALL be determined from the row
under the pointer at drag start, not from the selection the toolkit applies
on button release. If the grabbed row is already part of the current
multi-page selection, the whole selection SHALL move; otherwise only the
grabbed row SHALL move. A Ctrl-drag SHALL copy the same subject.

#### Scenario: Dragging an unselected row moves that row
- **WHEN** a two-page document has the second page selected and the user
  starts a drag on the first page and drops it below the second page
- **THEN** the first page SHALL become the second page in the new order
- **AND** the originally selected page SHALL not be the page that moves
- **AND** the moved page SHALL be selected after the drop

#### Scenario: Dragging a row in a multi-page selection moves the selection
- **WHEN** pages 1 and 3 are selected, the user starts a drag on page 3, and
  drops it after page 4 of a five-page document
- **THEN** pages 1 and 3 SHALL both move after page 4
- **AND** their relative order SHALL be preserved

#### Scenario: Grabbing an unselected row replaces the drag subject
- **WHEN** pages 1 and 3 are selected and the user starts a drag on page 2
- **THEN** only page 2 SHALL be dragged
- **AND** pages 1 and 3 SHALL not move

#### Scenario: Ctrl-dragging an unselected row copies that row
- **WHEN** the second page is selected and the user Ctrl-drags the first page
  to another position
- **THEN** the copy SHALL be of the first page
- **AND** the originally selected page SHALL not be copied

#### Scenario: A drag works before any selection exists
- **WHEN** the document has no selected page and the user starts a drag on a
  page row
- **THEN** that row SHALL be the drag subject
- **AND** the reorder SHALL complete normally

### Requirement: The internal drag payload is opaque to the page-number editor

The internal row-drag payload SHALL be a private non-text type. The editable
page-number cell SHALL not accept an internal row drag, SHALL not insert any
text for it, and SHALL not show a text drop highlight for it. A drop over the
page-number cell SHALL still reorder at the position of that row.

#### Scenario: Dropping onto the page-number cell reorders without editing it
- **WHEN** the user drops a dragged page over the page-number cell of another
  row
- **THEN** the page SHALL be reordered at that row's drop position
- **AND** the page-number cell SHALL not gain any extra text
- **AND** the displayed page number SHALL remain the page's 1-based position

#### Scenario: No text drop highlight over the page-number cell
- **WHEN** an internal row drag passes over the page-number cell
- **THEN** the page-number cell SHALL not show a drop-active highlight

#### Scenario: An external text drop does not start a row reorder
- **WHEN** text from another application is dragged over the thumbnail list
- **THEN** no page reorder SHALL begin
- **AND** the thumbnail list SHALL not reorder the pages

### Requirement: Drop destinations account for removed pages

The drop index SHALL be interpreted as an insertion point in the current page
order and converted to the index in the list with the moved pages removed
before reinsertion. A downward drop after a row SHALL place the moved pages
immediately after that row. Upward drops, end-of-list drops and Ctrl-drag copy
destinations SHALL be unchanged.

#### Scenario: A page dropped downwards lands immediately after the row
- **WHEN** the first page of a five-page document is dragged and dropped after
  page 3
- **THEN** the new order SHALL be 2, 3, 1, 4, 5
- **AND** the page SHALL be immediately after page 3

#### Scenario: A multi-page block dropped downwards lands as a block
- **WHEN** pages 1 and 2 are dragged and dropped after page 4 in a five-page
  document
- **THEN** the new order SHALL be 3, 4, 1, 2, 5

#### Scenario: An upward drop is unchanged
- **WHEN** page 4 is dragged and dropped before page 2 in a five-page document
- **THEN** the new order SHALL be 1, 4, 2, 3, 5

#### Scenario: Dropping at the end still appends
- **WHEN** the first page is dragged below the last row of the list
- **THEN** the page SHALL become the last page

#### Scenario: Ctrl-drag copies keep the current-list destination
- **WHEN** the first page is Ctrl-dragged and dropped after page 3
- **THEN** the copy SHALL appear immediately after page 3
- **AND** the original page SHALL remain at its original position
