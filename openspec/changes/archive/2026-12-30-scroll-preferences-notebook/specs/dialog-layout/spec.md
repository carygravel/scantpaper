# Spec Delta

## MODIFIED Requirements

### Requirement: A short window still scrolls a notebook page

When a dialog is shorter than the content of a notebook page, the page SHALL
remain scrollable so that every row can be reached.

#### Scenario: Scrolling the scan dialog page options

- **WHEN** the scan dialog is shown in a window shorter than its
  **Page Options** page
- **THEN** the page scrolls
- **AND** the last row can be brought into view

#### Scenario: Scrolling the Preferences general options

- **WHEN** the Preferences dialog is shown on the **General options** page in
  a window shorter than that page's content
- **THEN** the page scrolls
- **AND** the **Manage user-defined tools** frame and the
  **Add a user-defined tool** button can be brought into view

#### Scenario: Scrolling the Preferences scan options

- **WHEN** the Preferences dialog is shown on the **Scan options** page in a
  window shorter than that page's content
- **THEN** the page scrolls
- **AND** the last row can be brought into view

#### Scenario: Many user-defined tools remain reachable

- **WHEN** the Preferences dialog is shown with ten configured user-defined
  tools in a window shorter than the **General options** page content
- **THEN** the page scrolls
- **AND** the last tool entry and the **Add a user-defined tool** button can
  be brought into view

## ADDED Requirements

### Requirement: The Preferences dialog opens at a bounded height

The Preferences dialog SHALL open at a fixed default height that fits on a
768 px-tall display. That height SHALL NOT depend on the number of rows on
its notebook pages or on the number of configured user-defined tools.

#### Scenario: Default height fits a small screen

- **WHEN** the Preferences dialog is opened with the default configuration
- **THEN** its default height is at most 600 px

#### Scenario: Configured tools do not grow the window

- **WHEN** the Preferences dialog is opened with one configured user-defined
  tool and again with ten
- **THEN** both open at the same height
- **AND** in the second case the extra tool rows can be reached by scrolling
  the **General options** page

#### Scenario: Adding a tool does not grow the open window

- **WHEN** the user activates **Add a user-defined tool** while the
  Preferences dialog is open
- **THEN** the dialog keeps its current height
- **AND** the new entry can be brought into view by scrolling the
  **General options** page
