# Spec Delta

## ADDED Requirements

### Requirement: Message dialog keeps the message column visible

The message dialog SHALL keep its message column inside the visible list
viewport and SHALL NOT require horizontal scrolling. It SHALL reserve a usable
minimum width for the message column so localized headers and metadata cells
cannot squeeze or push it out of view.

#### Scenario: Stored width is narrower than the columns require

- **WHEN** a message dialog is opened with a stored width too narrow for its
  columns
- **THEN** the dialog widens to keep the message column at its minimum visible
  width
- **AND** the message list does not scroll horizontally

#### Scenario: Localized headers are wider than the English labels

- **WHEN** a message dialog is shown with longer translated headers and
  metadata cells
- **THEN** the message column remains fully inside the visible viewport
- **AND** no horizontal scrolling is needed to read the message

### Requirement: Message text wraps within the message column

The message text SHALL wrap at word boundaries and SHALL fall back to character
boundaries when a word cannot fit, so no message token pushes the grid or the
message column outside the visible list viewport.

#### Scenario: Message contains an unbroken path or URL

- **WHEN** a message contains a long path or URL with no spaces
- **THEN** the text wraps at character boundaries within the message column
- **AND** the message remains inside the visible viewport

### Requirement: Message dialog fits its message content on open

The message dialog SHALL size its message list to the current message rows on
open, up to a maximum derived from the display monitor. A message whose text
fits within that maximum SHALL be fully visible without the user resizing the
dialog, and a previously stored undersized height SHALL NOT clip it.

#### Scenario: One wrapped error message is shown

- **WHEN** a message dialog opens with one message whose text wraps to several
  lines within the permitted maximum height
- **THEN** the header and the full message text are visible without resizing
  the dialog
- **AND** the message list does not need to scroll to show that message

#### Scenario: A small height was stored by an earlier dialog

- **WHEN** a previous message dialog stored a height shorter than the current
  message requires
- **THEN** the new dialog opens tall enough to show the current message within
  the permitted maximum height
- **AND** it does not reopen at the clipped stored height

### Requirement: Message dialog height is bounded by the display monitor

When the message rows exceed the height derived from the display monitor,
the dialog SHALL stay within that height limit and the message list SHALL
remain scrollable vertically, keeping the global hide control and action
buttons visible.

#### Scenario: Message content exceeds the permitted height

- **WHEN** a message dialog contains a message or messages taller than the
  permitted maximum list height
- **THEN** the dialog height stays within the display monitor limit
- **AND** the message list scrolls vertically so every message row can be
  brought into view
- **AND** the global hide control and action buttons remain visible
