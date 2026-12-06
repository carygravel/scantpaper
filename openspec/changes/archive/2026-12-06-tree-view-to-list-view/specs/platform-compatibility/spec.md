# Spec Delta

## ADDED Requirements

### Requirement: The deprecated tree and list widgets are not used

The application SHALL render its lists with the supported
`Gtk.ListView`/`Gtk.ColumnView` widgets over `Gio.ListStore` and SHALL
NOT call the deprecated `Gtk.TreeView`, `Gtk.TreeModel`,
`Gtk.TreeSelection`, `Gtk.TreePath`, `Gtk.TreeViewColumn`, or
`Gtk.ListStore` APIs.

#### Scenario: A list renders and selects

- **WHEN** the application shows a page, paper, tesseract, or session
  list
- **THEN** the rows SHALL render through the list view
- **AND** selection and editing SHALL keep the existing behaviour

#### Scenario: Drag reorder and sorting keep working

- **WHEN** the user reorders pages or sorts the paper list
- **THEN** the list SHALL reorder or sort as before

#### Scenario: No tree deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no tree/list deprecation warning
- **AND** the tree/list entries SHALL be absent from the allowlist
