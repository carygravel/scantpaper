# context-menus Specification

## Purpose

Governs the right-click (secondary-button) context menus on the main
window's interactive surfaces — the image view and the thumbnail list —
including where they appear and how their commands are presented and
operated: standard menu items, sections, keyboard hints, accessible roles,
and an arrowless menu that opens at the pointer.

## Requirements

### Requirement: Right-clicking an interactive surface shows its context menu

A secondary-button press on the image view SHALL show the image-view
context menu, and a secondary-button press on the thumbnail list SHALL show
the thumbnail-list context menu. A secondary-button press on any other main
window area SHALL NOT show a context menu.

#### Scenario: Secondary press on the image view

- **WHEN** the user right-clicks the image view
- **THEN** the image-view context menu is shown

#### Scenario: Secondary press on the thumbnail list

- **WHEN** the user right-clicks a row in the thumbnail list
- **THEN** the thumbnail-list context menu is shown

#### Scenario: Secondary press outside the surfaces

- **WHEN** the user right-clicks the main window area outside the image
  view and the thumbnail list
- **THEN** no context menu is shown

### Requirement: Context menu appears at the pointer

A context menu SHALL be displayed anchored at the pointer position of the
right-click that opened it, so the cursor lies at or immediately beside the
menu. It SHALL NOT be placed at a fixed or window-derived location that is
independent of the pointer.

#### Scenario: Menu at the click point

- **WHEN** the user right-clicks the image view at a point away from the
  window's corner
- **THEN** the context menu appears at that pointer position rather than at
  the top-left of the window

#### Scenario: Menu position tracks the click

- **WHEN** the user right-clicks the thumbnail list at two different rows
- **THEN** the context menu appears at the corresponding two different
  pointer positions

### Requirement: Context menu stays fully on-screen

A context menu SHALL be positioned so that it stays within the visible
screen, flipping or clamping its placement when the pointer is near a screen
edge, so no required menu item is unreachable by being cut off by the edge.

#### Scenario: Right-click near the bottom edge

- **WHEN** the user right-clicks near the bottom edge of the screen
- **THEN** the context menu is displayed shifted upward so it does not
  extend below the visible screen

#### Scenario: Right-click without a selection

- **WHEN** the user right-clicks the image view with no page or selection
- **THEN** a context menu is still shown and menu items whose actions need
  a selection are insensitive rather than hidden

### Requirement: Context menus present standard menu items

A context menu SHALL present its commands as standard menu items, grouped into
sections, rather than as ordinary buttons. The image-view menu's tool choice
SHALL be a radio group whose checked item matches the active tool.

#### Scenario: Image-view tool choice is a radio group

- **WHEN** the user right-clicks the image view
- **THEN** the menu shows Pan, Select, and Select & pan as radio items
- **AND** the item for the active tool is checked

#### Scenario: Commands are grouped into sections

- **WHEN** the user opens either context menu
- **THEN** related commands are grouped together in sections
- **AND** section boundaries appear between the groups

#### Scenario: Thumbnail commands are menu items

- **WHEN** the user right-clicks a row in the thumbnail list
- **THEN** the menu shows its commands as menu items rather than buttons

### Requirement: Context menus preserve their command sets

The image-view menu SHALL offer its zoom, rotate, crop, clipboard edit, and
properties commands, and the thumbnail menu SHALL offer its save, email, print,
selection, rotate, crop, clipboard edit, clear OCR, and properties commands in
the existing grouping and order. The command sets, grouping, and order SHALL
remain stable.

#### Scenario: Image-view commands are preserved

- **WHEN** the user right-clicks the image view
- **THEN** the menu offers zoom, rotate, crop, cut, copy, paste, delete, and
  properties commands
- **AND** those commands keep their existing grouping and order

#### Scenario: Thumbnail commands are preserved

- **WHEN** the user right-clicks a row in the thumbnail list
- **THEN** the menu offers save, email, print, selection, rotate, crop, cut,
  copy, paste, delete, clear OCR, and properties commands
- **AND** those commands keep their existing grouping and order

### Requirement: Context menu items reflect action availability

Every context menu item SHALL be insensitive while the action it represents is
disabled, and sensitive while that action is enabled, so the menu matches what
the user can actually do. The menu SHALL still be shown when no page or
selection is available.

#### Scenario: Page-dependent items are insensitive without a selection

- **WHEN** the user right-clicks the image view with no page or selection
- **THEN** the menu is shown
- **AND** items whose actions require a selected page are insensitive

#### Scenario: Page-dependent items become sensitive with a selection

- **WHEN** the user right-clicks the image view with a page selected
- **THEN** the page-dependent items are sensitive

#### Scenario: Disabled tool choice is insensitive

- **WHEN** the user right-clicks the image view with no page selected
- **THEN** the menu is shown
- **AND** the Pan, Select, and Select & pan items are insensitive because the
  tool action is disabled

### Requirement: Context menus expose keyboard hints and navigation

A context menu SHALL display the mnemonic and accelerator associated with a
command where one is defined, and SHALL support menu keyboard navigation,
including Up/Down movement and Escape dismissal.

#### Scenario: Accelerator is displayed

- **WHEN** the user opens the image-view context menu
- **THEN** Rotate 90° clockwise shows the registered accelerator
- **AND** the other commands show their accelerators where one is defined

#### Scenario: Arrow keys move the highlight

- **WHEN** the context menu is open
- **THEN** pressing Down moves the highlight to the next item
- **AND** pressing Up moves it to the previous item

#### Scenario: Escape dismisses the menu

- **WHEN** the context menu is open
- **THEN** pressing Escape closes it without activating a command

#### Scenario: Mnemonic activates a command

- **WHEN** the context menu is open
- **THEN** pressing a command's mnemonic character activates that command

### Requirement: Context menus expose menu accessibility roles

A context menu SHALL expose the menu role and its commands SHALL expose
menu-item roles. Disabled commands SHALL expose the disabled state. The active
tool SHALL be shown as the checked item of a radio group.

#### Scenario: Assistive technology sees a menu

- **WHEN** the user opens a context menu with a screen reader active
- **THEN** the menu is announced as a menu
- **AND** its commands are announced as menu items

#### Scenario: Tool radio state is shown

- **WHEN** the image-view context menu is open
- **THEN** the item for the active tool is shown checked
- **AND** the other tool items are shown unchecked

#### Scenario: Disabled command state is exposed

- **WHEN** a page-dependent command is insensitive
- **THEN** assistive technology reports that command as disabled

### Requirement: Context menus are arrowless

A context menu SHALL be displayed without the popover pointer arrow, so it
reads as a menu rather than a bubble attached to the click point.

#### Scenario: Menu has no pointer arrow

- **WHEN** the user right-clicks either interactive surface
- **THEN** the menu is shown
- **AND** it is anchored at the pointer without a pointer arrow

### Requirement: Context menus open on the supported toolkit floor

The context menu definitions SHALL load on every supported GTK 4 version,
including GTK 4.6, and both menus SHALL open with the same items and radio state
as on newer versions.

#### Scenario: Context menus load on GTK 4.6

- **WHEN** the main window is constructed with GTK 4.6
- **THEN** the context menu definitions load without an error
- **AND** both context menus open with their items

#### Scenario: Tool radio state is correct on GTK 4.6

- **WHEN** the image-view context menu is opened on GTK 4.6
- **THEN** the item for the active tool is checked

#### Scenario: No newer toolkit API is required

- **WHEN** either context menu is opened on GTK 4.6
- **THEN** no missing-method error prevents the menu from opening
