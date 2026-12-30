# auto-rotate-pages Specification

## Purpose

Uprights scanned and imported pages by detecting their quarter-turn
orientation with Tesseract, on demand and as a scan postprocessing step,
while keeping any existing text layer aligned with the image.

## Requirements

### Requirement: Auto-rotate determines a page's quarter-turn orientation

When Auto-rotate runs on a page, it SHALL determine whether the page image is
upright or must be rotated by 90, 180 or 270 degrees, using Tesseract's
orientation and script detection on the page's in-memory pixels and the
tessdata directory in use. The analysis SHALL NOT write the page image to a
temporary file.

#### Scenario: An upright page is recognised as upright
- **WHEN** a page image contains upright text and Auto-rotate runs
- **THEN** the page SHALL be left unchanged

#### Scenario: A page turned clockwise is detected
- **WHEN** a page image is rotated 90 degrees clockwise from upright and
  Auto-rotate runs
- **THEN** the page SHALL be corrected by a 90-degree counter-clockwise
  rotation

#### Scenario: An upside-down page is detected
- **WHEN** a page image is rotated 180 degrees from upright and Auto-rotate
  runs
- **THEN** the page SHALL be corrected by a 180-degree rotation

#### Scenario: A page turned anticlockwise is detected
- **WHEN** a page image is rotated 270 degrees clockwise from upright and
  Auto-rotate runs
- **THEN** the page SHALL be corrected by a 90-degree clockwise rotation

#### Scenario: Detection uses no temporary file
- **WHEN** Auto-rotate analyses a page
- **THEN** the page's pixels are supplied to the detection in memory
- **AND** no temporary image or detection-result file is written

### Requirement: Auto-rotate rotates only confident detections

Auto-rotate SHALL rotate a page only when the detected orientation's margin
between the best and second-best orientation is at or above the minimum
orientation margin of 7.0. A page whose margin is below the minimum, or for
which no orientation is detected, SHALL be left unchanged.

#### Scenario: A confident detection is applied
- **WHEN** orientation detection returns a 90-degree correction with a
  margin above the minimum
- **THEN** the page SHALL be rotated by 90 degrees

#### Scenario: A real-scan margin above the minimum is applied
- **WHEN** orientation detection returns a 90-degree correction for a
  300 dpi bilevel A4 scan with a margin of 13.28
- **THEN** the page SHALL be rotated by 90 degrees

#### Scenario: A low-confidence detection is ignored
- **WHEN** orientation detection returns a correction with a margin below
  the minimum
- **THEN** the page SHALL NOT be rotated
- **AND** the page's image and text layer SHALL be unchanged

#### Scenario: A weak-margin upside-down detection is ignored
- **WHEN** orientation detection returns a 180-degree correction with a
  margin below the minimum
- **THEN** the page SHALL NOT be rotated

#### Scenario: An undetectable page is ignored
- **WHEN** orientation detection returns no result for a page, such as a
  blank page or a page with too little text
- **THEN** the page SHALL NOT be rotated
- **AND** no error SHALL be raised

### Requirement: A quarter-turn rotation updates the page geometry

When Auto-rotate corrects a page by 90 or 270 degrees, the page's width and
height SHALL be exchanged and its horizontal and vertical resolution SHALL be
exchanged. A 180-degree correction SHALL leave the width, height and
resolution unchanged. A corrected page SHALL be marked dirty.

#### Scenario: A quarter turn swaps the dimensions
- **WHEN** Auto-rotate rotates a page by 90 or 270 degrees
- **THEN** the page width and height SHALL be exchanged
- **AND** its horizontal and vertical resolution SHALL be exchanged

#### Scenario: An upside-down correction keeps the dimensions
- **WHEN** Auto-rotate rotates a page by 180 degrees
- **THEN** the page width and height SHALL be unchanged
- **AND** its resolution SHALL be unchanged

#### Scenario: A corrected page is marked dirty
- **WHEN** Auto-rotate rotates a page
- **THEN** the page SHALL be marked dirty

### Requirement: A rotated page's text layer rotates with it

Whenever a page that has a text layer is rotated, whether by Auto-rotate or by
a manual rotate action, every text-layer bounding box and text angle SHALL be
transformed by the same rotation, and the page box SHALL take the rotated
dimensions. Baseline data that cannot be represented after the rotation SHALL
be removed rather than left stale.

#### Scenario: Auto-rotate keeps an existing text layer aligned
- **WHEN** Auto-rotate rotates a page that already has a text layer
- **THEN** the text-layer boxes SHALL be transformed by the same rotation
- **AND** the text SHALL remain aligned with the rotated page image

#### Scenario: A manual rotate keeps the text layer aligned
- **WHEN** the user manually rotates a page that has a text layer
- **THEN** the text-layer boxes SHALL be transformed by the same rotation

#### Scenario: Text angles follow the page rotation
- **WHEN** a page is rotated and a text-layer box carries a text angle
- **THEN** the box's text angle SHALL be adjusted by the same rotation modulo
  360 degrees

#### Scenario: A baseline that cannot rotate is removed
- **WHEN** a page with a text-layer baseline is rotated such that the
  baseline can no longer be represented in the rotated frame
- **THEN** the baseline SHALL be removed from the text-layer entry

### Requirement: Auto-rotating selected pages is one undoable action

Auto-rotating several selected pages SHALL consume exactly one undo step.
Undo SHALL restore every selected page's image and text layer to its state
before the action, and redo SHALL reapply the rotations.

#### Scenario: One undo restores the whole selection
- **WHEN** Auto-rotate rotates several selected pages and the user triggers
  undo once
- **THEN** every selected page SHALL return to its pre-rotation image and text
  layer

#### Scenario: Redo reapplies the rotations
- **WHEN** the user undoes an auto-rotate of several pages and then triggers
  redo once
- **THEN** every page rotated by that action SHALL be rotated again

### Requirement: Auto-rotate is a Tools menu action

The Tools menu SHALL offer an Auto-rotate action that operates on the selected
pages. The action SHALL be insensitive when no page is selected and when the
OSD language data is unavailable.

#### Scenario: The action runs on the selection
- **WHEN** the user selects pages and activates Tools > Auto-rotate
- **THEN** each selected page SHALL be analysed for orientation

#### Scenario: The action is insensitive without a selection
- **WHEN** no page is selected
- **THEN** Tools > Auto-rotate SHALL be insensitive

#### Scenario: The action is insensitive without OSD data
- **WHEN** the OSD language data is unavailable
- **THEN** Tools > Auto-rotate SHALL be insensitive

### Requirement: Auto-rotate reports the pages it left unchanged

After an on-demand run, Auto-rotate SHALL report how many pages it rotated and
how many it left unchanged. During scan postprocessing it SHALL record pages
left unchanged without interrupting the scan.

#### Scenario: A mixed selection is summarised
- **WHEN** Auto-rotate rotates some selected pages and leaves others unchanged
- **THEN** it SHALL report the number of pages rotated and the number left
  unchanged

#### Scenario: A scan continues past an uncertain page
- **WHEN** scan postprocessing auto-rotates a page whose orientation is not
  confident
- **THEN** the page SHALL be left unchanged
- **AND** the remaining postprocessing and the rest of the scan SHALL continue

### Requirement: Scan postprocessing can auto-rotate each page

The scan dialog's Postprocessing section SHALL offer an Auto-rotate pages
control that is off by default and whose state is saved. When it is enabled,
each imported page SHALL be auto-rotated after any configured facing, reverse
or alternate rotation and before image clean-up, user-defined tools and OCR.

#### Scenario: Enabled auto-rotation runs before OCR
- **WHEN** a scan is taken with Auto-rotate pages enabled and OCR enabled
- **THEN** the page SHALL be auto-rotated before OCR receives it

#### Scenario: Auto-rotation follows the configured rotation
- **WHEN** a scan is taken with a facing rotation configured and Auto-rotate
  pages enabled
- **THEN** the configured rotation SHALL be applied first
- **AND** the auto-rotation SHALL be applied to the rotated page

#### Scenario: Disabled auto-rotation leaves the page as scanned
- **WHEN** a scan is taken with Auto-rotate pages disabled
- **THEN** no auto-rotation SHALL be applied to the page

### Requirement: Auto-rotate availability follows the OSD language data

The Tools action and the scan dialog control SHALL be sensitive and usable only
when `get_tesseract_codes()` reports the `osd` language for the tessdata
directory in use. Otherwise they SHALL be insensitive, the scan control SHALL
be inactive, and a run SHALL NOT start.

#### Scenario: OSD data is installed
- **WHEN** the tessdata directory reports the `osd` language
- **THEN** Tools > Auto-rotate and the scan dialog control SHALL be usable

#### Scenario: OSD data is missing
- **WHEN** the tessdata directory does not report the `osd` language
- **THEN** Tools > Auto-rotate SHALL be insensitive
- **AND** the scan dialog's Auto-rotate pages control SHALL be insensitive and
  inactive
