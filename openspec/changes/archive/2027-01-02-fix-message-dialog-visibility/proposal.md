# Proposal

## Why

The error/message dialog often opens with the message column pushed off the
right edge or the message text clipped below a short viewport, so the user
must enlarge the window before they can read the error. A narrow saved dialog
width, wider translated headers or fonts, long unbroken paths, and a saved
height smaller than the current message all make the report worse.

## What Changes

- Keep the message column inside the visible list and stop the message list
  from scrolling horizontally; wrap long unbroken tokens when necessary.
- Give the message column a usable minimum width so metadata and localized
  headers cannot squeeze or hide it.
- On open, size the message list to the current messages up to a height limit
  derived from the display monitor, so one message is readable without
  resizing. Content beyond that limit scrolls vertically as before.
- Stop using an undersized saved dialog height to clip the initial message;
  keep width persistence only within the enforceable minimum width.
- Apply the behavior to both message-dialog entry points and document the
  user-visible change in `README.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dialog-layout`: add requirements that a message dialog keeps the message
  column visible without horizontal scrolling, wraps unbroken text, and opens
  fitted to its message content within the display monitor limit.

## Impact

- `src/scantpaper/dialog/__init__.py` (`MultipleMessage` layout and sizing)
- `src/scantpaper/app_window.py` and `src/scantpaper/helpers.py` (dialog
  creation, size persistence, height limit)
- `src/scantpaper/config.py` (message dialog height setting, if removed)
- `src/scantpaper/const.py` (shared minimum column width constant, if used
  across source and tests)
- Tests for dialog layout, app-window message sizing and helper sizing
- `README.md` and the `dialog-layout` spec
