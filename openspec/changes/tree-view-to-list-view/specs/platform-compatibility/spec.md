# Spec Delta

## ADDED Requirements

### Requirement: The deprecated tree and list widgets are not used

The application SHALL render its lists with the supported
`Gtk.ListView`/`Gtk.ColumnView` widgets and SHALL NOT call the deprecated
`Gtk.TreeView`, `Gtk.TreeModel`, `Gtk.TreeSelection`, `Gtk.TreePath`,
`Gtk.TreeViewColumn`, or `Gtk.ListStore` APIs.

#### Scenario: A list renders and selects

- **WHEN** the application shows a page or paper list
- **THEN** the rows SHALL render through the list view
- **AND** selection and editing SHALL keep the existing behaviour

#### Scenario: No tree deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no tree/list deprecation warning
- **AND** the tree/list entries SHALL be absent from the warning allowlist
