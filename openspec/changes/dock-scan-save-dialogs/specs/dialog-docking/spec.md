# Spec Delta

## Purpose

Keeps the Scan and Save workflow panels docked beside the document workspace
so they never obscure the scanned page, while allowing both panels, resizing,
and the existing scan and save workflows to keep working.

## ADDED Requirements

### Requirement: Scan and Save open in the main window dock

When the user opens Scan Document or Save, the interface SHALL appear in a
dock inside the main window beside the document workspace. It SHALL NOT open as
a separate top-level window that can cover the scanned page.

#### Scenario: Opening Scan shows a docked panel

- **WHEN** the user activates the Scan Document action
- **THEN** the Scan panel SHALL appear in the main window dock
- **AND** no separate Scan window SHALL be presented

#### Scenario: Opening Save shows a docked panel

- **WHEN** the user activates the Save action
- **THEN** the Save panel SHALL appear in the main window dock
- **AND** no separate Save window SHALL be presented

#### Scenario: Existing panel is reused

- **WHEN** a workflow panel already exists but is hidden and the user activates
  its action again
- **THEN** the existing panel SHALL be shown and activated
- **AND** a second copy of that panel SHALL NOT be created

### Requirement: The dock never overlaps the document workspace

The dock SHALL occupy its own layout space beside the document workspace, so
the page workspace is reduced rather than covered while the dock is visible.

#### Scenario: Dock and page share the window

- **WHEN** the dock becomes visible
- **THEN** the document workspace SHALL be allocated the remaining width beside
  the dock
- **AND** the dock SHALL NOT be drawn over the page view

#### Scenario: Window resize keeps both areas visible

- **WHEN** the user resizes the main window while the dock is open
- **THEN** the document workspace and the dock SHALL remain side by side
- **AND** the page view SHALL remain visible

### Requirement: The dock holds multiple panels as tabs

The Scan and Save panels SHALL coexist in the dock as switchable tabs, with
only one panel visible at a time. Activating the action for an existing panel
SHALL bring its tab to the front, and closing one panel SHALL leave any other
open panel available.

#### Scenario: Both panels are open

- **WHEN** the Scan panel is open and the user opens Save
- **THEN** both panels SHALL be present as tabs in the dock
- **AND** the Save panel SHALL be the visible tab

#### Scenario: Switching tabs changes the visible panel

- **WHEN** both panels are open and the user selects the other tab
- **THEN** the selected panel SHALL be visible
- **AND** the unselected panel SHALL NOT be visible

#### Scenario: Closing one panel leaves the other open

- **WHEN** both panels are open and the user closes one of them
- **THEN** the closed panel SHALL be removed from the dock
- **AND** the remaining panel SHALL stay in the dock

#### Scenario: Closing the last panel returns its space

- **WHEN** the user closes the last open workflow panel
- **THEN** the dock SHALL disappear
- **AND** the document workspace SHALL reclaim the dock's space

### Requirement: The dock is user-resizable

The dock SHALL provide a horizontal divider the user can drag to change its
width, while keeping both the document workspace and the visible panel usable.

#### Scenario: Dragging the divider changes the dock width

- **WHEN** the user drags the dock divider
- **THEN** the dock width SHALL change
- **AND** the document workspace SHALL absorb the change without overlapping
  the dock

#### Scenario: The divider cannot collapse either side

- **WHEN** the user drags the divider to an extreme position
- **THEN** the divider SHALL be constrained so that neither the document
  workspace nor the visible panel collapses

### Requirement: Hidden panel creation does not reveal the dock

A workflow panel created in the background and not yet shown SHALL NOT open the
dock. The dock SHALL appear only when a panel is presented.

#### Scenario: Background auto-open keeps the dock hidden

- **WHEN** the application creates the hidden Scan panel at startup
- **THEN** the dock SHALL stay hidden
- **AND** the document workspace SHALL keep the full window width

#### Scenario: Presenting the background panel reveals the dock

- **WHEN** the user activates Scan after the hidden Scan panel was created
- **THEN** the dock SHALL appear with the prepared Scan panel

### Requirement: Panel dismissal preserves its state

The Close control or Escape while the panel has focus SHALL hide the panel and
return its space to the document workspace without resetting the panel's
control state.

#### Scenario: Close control hides the panel

- **WHEN** the user activates the Close control of a docked panel
- **THEN** the panel SHALL be hidden
- **AND** the document workspace SHALL reclaim the dock's space

#### Scenario: Escape hides the focused panel

- **WHEN** keyboard focus is inside a docked panel and the user presses Escape
- **THEN** the panel SHALL be hidden
- **AND** the document workspace SHALL reclaim the dock's space

#### Scenario: Reopening restores the panel controls

- **WHEN** the user hides a docked panel and then reopens it in the same
  session
- **THEN** the panel SHALL show the control values it had before it was hidden

### Requirement: Docked panels keep scan and save workflows working

Starting a scan or save from a docked panel SHALL preserve the existing
workflow, including progress reporting, cancellation, and post-processing
controls.

#### Scenario: Scanning starts from the docked panel

- **WHEN** the user activates Scan in the docked Scan panel
- **THEN** the scan SHALL start and report progress as before
- **AND** the panel SHALL stay in the dock

#### Scenario: Saving starts from the docked panel

- **WHEN** the user activates Save in the docked Save panel
- **THEN** the save workflow SHALL proceed as before
- **AND** the panel SHALL stay in the dock unless the user asked it to close
  after saving

### Requirement: Panel-owned prompts stay floating

Modal pickers and prompts opened from a docked panel, such as file choosers,
the date selector, and the password prompt, SHALL remain floating dialogs
parented to the main window.

#### Scenario: File chooser opens from a docked panel

- **WHEN** the user opens a file chooser from a docked panel
- **THEN** the chooser SHALL open as a floating dialog attached to the main
  window
- **AND** the chooser SHALL NOT be embedded in the dock

#### Scenario: Password prompt opens from a docked panel

- **WHEN** the user requests PDF encryption from the docked Save panel
- **THEN** the password prompt SHALL open as a floating dialog attached to the
  main window
