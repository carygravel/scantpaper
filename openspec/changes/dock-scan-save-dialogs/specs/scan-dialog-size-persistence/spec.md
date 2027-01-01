# Spec Delta

## REMOVED Requirements

### Requirement: Reopen the scan dialog at its last size

**Reason**: The Scan Document interface is docked in the main window instead
of opening as a separate top-level window, so its width is the dock width.

**Migration**: Use the dock width persistence requirement below; an existing
saved scan window width seeds the dock width.

### Requirement: Record the size when the scan dialog closes

**Reason**: Closing the docked Scan Document panel records the dock width
rather than a top-level window's size.

**Migration**: Record the dock width when a panel closes, as specified below.

### Requirement: Persist the live size when quitting with the dialog open

**Reason**: The dock width is now the persisted size instead of the window
dimensions.

**Migration**: Persist the live dock width on quit, as specified below.

### Requirement: A dialog never shown does not erase the saved size

**Reason**: The saved setting is now the dock width rather than the scan
window size.

**Migration**: Keep the never-shown panel guard when persisting dock width, as
specified below.

## ADDED Requirements

### Requirement: Reopen the dock at its last width

When a dock width was saved, the application SHALL open the dock at that
width when a workflow panel is shown on the next launch. When no dock width
was saved, the dock SHALL open at a sensible default width that keeps both the
document page and the visible panel usable. When no dock width was saved but
a scan window width was saved by an earlier version, the saved scan window
width SHALL be used as the dock width.

#### Scenario: A resized panel is reopened after a restart

- **WHEN** the user resizes the dock while the Scan Document panel is open,
  closes the panel, and later quits and restarts the application
- **THEN** the dock opens at the width the user set before closing it

#### Scenario: No saved width means the default width

- **WHEN** the user opens the Scan Document panel and no width was saved for
  it
- **THEN** the dock opens at the default width that keeps both the page and
  panel usable

#### Scenario: A saved scan window width seeds the dock width

- **WHEN** the configuration contains a scan window width saved by an earlier
  version and no dock width
- **THEN** the dock opens using that saved scan window width

### Requirement: Record the dock width when a panel closes

When the user closes a shown workflow panel with any of its close controls —
the `_Close` button, the dock tab close control, or the Escape key while the
panel has focus — the application SHALL record the dock's current width at
that moment, and SHALL persist that recorded width to the configuration when
the application quits.

#### Scenario: Closing with the Close control preserves the width

- **WHEN** the user resizes the dock while the Scan Document panel is open and
  closes the panel with its Close control, then quits the application
- **THEN** the recorded width is written to the configuration on quit
- **AND** the dock opens at that width when the Scan Document panel is next
  shown

#### Scenario: Closing with Escape or the tab close control behaves the same

- **WHEN** the user resizes the dock while the Scan Document panel is open and
  closes it with the Escape key or the dock tab close control, then quits the
  application
- **THEN** the recorded width is written to the configuration on quit
- **AND** the dock opens at that width when the Scan Document panel is next
  shown

### Requirement: Persist the live dock width when quitting

When the application quits while the dock is shown, the application SHALL
persist the dock's current width at quit time, so a resize made in that
session is not lost just because the panel was never closed.

#### Scenario: Resizing and quitting without closing the panel

- **WHEN** the user resizes the dock while the Scan Document panel is open and
  quits the application without closing the panel first
- **THEN** the dock's current width is written to the configuration on quit
- **AND** the dock opens at that width when the Scan Document panel is next
  shown

### Requirement: A never-shown panel does not erase the saved width

When the Scan Document panel is created in the background and never shown
during a session, the application SHALL NOT overwrite the previously saved
dock width with an empty value when it quits; the width saved by an earlier
session SHALL remain in effect.

#### Scenario: Background auto-opened panel is quit, then reopened later

- **WHEN** the application creates the Scan Document panel in the background,
  the panel is never shown in that session, and the user quits
- **THEN** the width saved in an earlier session is still used the next time
  the Scan Document panel is shown
