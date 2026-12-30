# Spec Delta

## MODIFIED Requirements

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
