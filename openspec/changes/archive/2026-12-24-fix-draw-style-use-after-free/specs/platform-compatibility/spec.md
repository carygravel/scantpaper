# Spec Delta

## ADDED Requirements

### Requirement: Draw-time style state stays on the GTK floor

Temporary CSS classes used by custom Cairo draw callbacks SHALL be applied
through saved `Gtk.StyleContext` state available on GTK 4.6 and restored
before the callback returns. The corresponding GTK 4.10 deprecations for the
widget style context, its saved state and the render helpers SHALL be listed
as floor-pinned allowlist entries naming their replacement or migration
direction.

#### Scenario: Saved style state works on the jammy floor

- **WHEN** an ImageView or Canvas paints with the temporary style classes on
  GTK 4.6.9 and PyGObject 3.42.1
- **THEN** saving the style context, adding a class, rendering and restoring
  SHALL all succeed without a missing-method error

#### Scenario: Style-context deprecations are allowlisted

- **WHEN** the full test suite runs on GTK 4.24
- **THEN** warnings from `Gtk.StyleContext.save`,
  `Gtk.StyleContext.add_class` and `Gtk.StyleContext.restore` SHALL match
  floor-pinned allowlist entries alongside the render helpers
- **AND** they SHALL NOT cause an unallowlisted deprecation failure or be
  suppressed by a filter
