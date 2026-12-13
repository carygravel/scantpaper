# Spec Delta

## ADDED Requirements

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
