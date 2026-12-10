# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
