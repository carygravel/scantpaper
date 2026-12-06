# Spec Delta

## ADDED Requirements

### Requirement: The CSS-styled rubberband keeps its floor-pinned drawing

The canvas and image view SHALL keep drawing the selection rubberband
with the CSS-styled background and frame while the supported floor lacks
a computed-colour API, so the shipped and user `.rubberband` rules keep
working. The corresponding deprecations SHALL be listed as floor-pinned
entries with their replacement and the version or dependency that
provides it.

#### Scenario: The shipped rubberband rule still paints

- **WHEN** a selection is drawn on the canvas or image view
- **THEN** the `.rubberband` background and border SHALL paint

#### Scenario: A user rubberband rule still wins

- **WHEN** the user supplies a higher-priority `.rubberband` rule
- **THEN** the selection SHALL use the user's colour

#### Scenario: The allowlist records the floor pin

- **WHEN** the warning budget reports the render or pixbuf deprecations
- **THEN** each SHALL be a floor-pinned entry naming its replacement and
  the version or dependency that provides it
