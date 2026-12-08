# Spec Delta

## ADDED Requirements

### Requirement: Row scrolling matches the rendering list widget

Selecting a row SHALL scroll it into view with the argument list belonging to
the widget that renders the rows. The application SHALL keep the
adjustment-based fallback for toolkits without `scroll_to()`. A scroll call
SHALL NOT stop the selected row from being processed.

#### Scenario: Headerless thumbnail list selection

- **WHEN** the user selects a page in the headerless thumbnail list on a
  toolkit that provides `scroll_to()`
- **THEN** the row SHALL be scrolled into view with the `Gtk.ListView`
  argument list
- **AND** the selected page SHALL still be displayed
- **AND** no `TypeError` SHALL escape the selection handler

#### Scenario: Headed list selection

- **WHEN** the user selects a row in a list with visible column headers on a
  toolkit that provides `scroll_to()`
- **THEN** the row SHALL be scrolled into view with the
  `Gtk.ColumnView` argument list

#### Scenario: Scrolling at the toolkit floor

- **WHEN** a row is scrolled into view on GTK 4.6, which does not provide
  `scroll_to()`
- **THEN** the adjustment-based fallback SHALL scroll the row into view
- **AND** row selection SHALL continue normally
