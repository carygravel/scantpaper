# Spec Delta

## ADDED Requirements

### Requirement: The deprecated render helpers are not used

The application SHALL draw the canvas and image view through a `snapshot`
vfunc and SHALL NOT call the deprecated `Gtk.render_background`,
`Gtk.render_frame`, `Gtk.Widget.get_style_context`, or
`Gdk.cairo_set_source_pixbuf` APIs.

#### Scenario: The rubberband still renders

- **WHEN** the user drags a selection on the canvas or image view
- **THEN** the rubberband background and frame SHALL render at the same
  position and size as before

#### Scenario: No render deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no render or pixbuf deprecation warning
- **AND** the corresponding entries SHALL be absent from the allowlist
