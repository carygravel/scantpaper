# page-reordering

## Purpose

Governs how pages are reordered by drag-and-drop in the page list: reordering
dispatches through a dedicated operation on the worker thread that moves pages
in place, is a single undoable action, and does not duplicate stored image data.

## Requirements

### Requirement: Drag-and-drop reorder dispatches a dedicated operation
Dragging a page (or selection of pages) to a new position without Ctrl held
SHALL dispatch a single dedicated reorder operation to the worker thread,
rather than cloning the pages and deleting the originals.

#### Scenario: Reordering a single page
- **WHEN** the user drags one page from the top of the list to a position near
  the bottom without Ctrl held
- **THEN** exactly one reorder operation SHALL be dispatched to the worker
  thread
- **AND** the page SHALL appear at the new position after the operation
  completes

#### Scenario: Reordering a multi-page selection
- **WHEN** the user drags a selection of several pages to a new position
  without Ctrl held
- **THEN** the selected pages SHALL be moved as a block to the new position in
  a single reorder operation
- **AND** the relative order of the selected pages SHALL be preserved

### Requirement: Reorder preserves stored image data
Reordering pages SHALL NOT copy or re-encode any stored image data. Each
reordered page SHALL keep its existing stored image reference.

#### Scenario: Image blobs are not duplicated on reorder
- **WHEN** a page is dragged to a new position without Ctrl held
- **THEN** no new image rows SHALL be inserted into storage for that page
- **AND** the page SHALL retain its original stored image reference

### Requirement: Reorder is a single undoable action
A drag-and-drop reorder SHALL be recorded as a single undo step, so that undo
restores the document to the state before the drag in one operation.

#### Scenario: Undo after a reorder restores original order
- **WHEN** a page is reordered by drag-and-drop and the user triggers undo once
- **THEN** the document SHALL return to the page order it had before the drag
- **AND** the reorder SHALL NOT require more than one undo to revert

### Requirement: Reorder keeps page numbers consecutive
After a reorder, page numbers SHALL be re-derived from positions so they remain
exactly 1..n with no gaps and no duplicates.

#### Scenario: Dragging to the bottom renumbers consecutively
- **WHEN** the first page of an n-page document is dragged to the bottom
- **THEN** the dragged page SHALL become number n and all pages SHALL be numbered 1..n consecutively in the new order

### Requirement: Reorder preserves selection semantics
Reordering SHALL NOT corrupt the current selection. The moved pages SHALL
remain selected after the reorder completes, subject to the normal post-drop
selection behaviour.

#### Scenario: Moved pages remain selected
- **WHEN** a selection of pages is dragged to a new position
- **THEN** the moved pages SHALL still be selected after the operation completes

### Requirement: Reorder drag must not crash the process
A drag-and-drop page reorder interaction SHALL never terminate the
application with a native fault, from the moment the user starts dragging a
page row until the reorder operation completes, on every supported toolkit
version, display server and release combination.

#### Scenario: Starting a page drag
- **WHEN** the user presses and begins to move a page row in the thumbnail
  list
- **THEN** the application SHALL continue running without a native fault
- **AND** a reorder drag SHALL begin

#### Scenario: Dragging over the page list
- **WHEN** the pointer moves across other page rows while a reorder drag is
  in progress
- **THEN** the application SHALL continue running without a native fault
- **AND** the drag SHALL remain active through the movement

#### Scenario: Dropping a page on a new position
- **WHEN** the user releases the drag over a target page row
- **THEN** the application SHALL continue running without a native fault
- **AND** the pages SHALL be reordered to the drop position as a single
  undoable operation

#### Scenario: Reorder drags at the toolkit floor and on current releases
- **WHEN** reorder drags are performed on GTK 4.6 (Ubuntu 22.04 jammy), on
  current GTK releases, and on both X11 and Wayland sessions
- **THEN** the interaction SHALL complete without a native fault on every
  supported combination

### Requirement: Reorder drag icon represents the dragged page
While a page reorder drag is in progress, the drag icon SHALL represent the
dragged page rather than the internal drag payload. The icon SHALL show the
thumbnail of a dragged page when one is available, and SHALL never display the
internal payload string.

#### Scenario: Dragging a page with a thumbnail
- **WHEN** the user starts dragging a selected page that has a thumbnail
- **THEN** the drag icon SHALL show that page's thumbnail
- **AND** the drag icon SHALL NOT show the internal payload text

#### Scenario: Dragging a multi-page selection
- **WHEN** the user starts dragging a selection of several pages
- **THEN** the drag icon SHALL show the thumbnail of one of the dragged pages
- **AND** the drag icon SHALL NOT show the internal payload text

#### Scenario: Dragging a page without a thumbnail
- **WHEN** the user starts dragging a selected page whose thumbnail is not
  available
- **THEN** the drag SHALL still begin
- **AND** the drag icon SHALL NOT show the internal payload text

### Requirement: Ctrl-drag copies pages at the drop position
Dragging a page or selection with Ctrl held at drop SHALL insert independent
copies of the selected pages at the drop position, keep the originals in place,
and select the new copies.

#### Scenario: Copying a single page
- **WHEN** the user drags one page to a new position with Ctrl held
- **THEN** a copy of the page SHALL be inserted at the drop position
- **AND** the original page SHALL remain at its original position
- **AND** the new copy SHALL be selected

#### Scenario: Copying a multi-page selection
- **WHEN** the user drags a selection of several pages with Ctrl held
- **THEN** the copies SHALL be inserted as a block at the drop position
- **AND** the relative order of the copies SHALL be preserved
- **AND** the original pages SHALL remain at their original positions

#### Scenario: Copies are independent of the originals
- **WHEN** a copied page is later edited, or its original is edited
- **THEN** the other page SHALL be unaffected
- **AND** the copy SHALL have its own stored image reference

#### Scenario: Copy is a single undoable action
- **WHEN** the user Ctrl-drags pages and then triggers undo once
- **THEN** the document SHALL return to its state before the copy in one step
- **AND** the original pages SHALL remain in their original order

#### Scenario: Copy does not alter the clipboard
- **WHEN** the user Ctrl-drags pages
- **THEN** the clipboard SHALL retain its previous contents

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

### Requirement: Reorder shows the insertion gap

While an internal page drag is over the thumbnail list, a visible insertion
indicator SHALL mark the gap where the drop will insert the pages. It SHALL
mark the gap before or after the row under the pointer according to which half
of that row the pointer is over, and the gap after the last row when the
pointer is below it. The indicator SHALL be hidden when the pointer leaves the
list, the drop completes, or the drag ends or is cancelled. It SHALL not
appear for external file drags.

#### Scenario: Pointer over the upper half of a row
- **WHEN** an internal page drag is over the upper half of a row
- **THEN** the insertion indicator SHALL mark the gap above that row
- **AND** dropping there SHALL insert the pages before that row

#### Scenario: Pointer over the lower half of a row
- **WHEN** an internal page drag is over the lower half of a row
- **THEN** the insertion indicator SHALL mark the gap below that row
- **AND** dropping there SHALL insert the pages after that row

#### Scenario: Pointer below the last row
- **WHEN** an internal page drag is below the last row of the list
- **THEN** the insertion indicator SHALL mark the gap after the last row
- **AND** dropping there SHALL append the pages to the end

#### Scenario: Multi-page drag marks one insertion gap
- **WHEN** a multi-page selection is dragged over a row
- **THEN** the indicator SHALL mark a single gap for the whole block
- **AND** dropping there SHALL insert the block at that gap with its relative
  order preserved

#### Scenario: Leaving the list hides the indicator
- **WHEN** the pointer moves from the thumbnail list to another widget during
  an internal page drag
- **THEN** the insertion indicator SHALL disappear

#### Scenario: Completing or cancelling the drag hides the indicator
- **WHEN** the user drops the dragged pages or cancels the drag
- **THEN** the insertion indicator SHALL disappear

#### Scenario: File drags show no insertion indicator
- **WHEN** files from another application are dragged over the thumbnail list
- **THEN** no insertion indicator SHALL be shown
- **AND** the file import behaviour SHALL be unchanged
