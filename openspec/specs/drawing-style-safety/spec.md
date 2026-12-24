# drawing-style-safety Specification

## Purpose

Governs how Cairo-drawn widgets apply CSS-themed styling while rendering, so
that theme rules stay effective without invalidating the widget's CSS style
during draw or snapshot.

## Requirements

### Requirement: Draw callbacks do not mutate the widget CSS state

A widget draw or snapshot callback SHALL NOT add, remove or otherwise change
CSS classes or state on the widget being drawn. Temporary style variants used
for a paint SHALL be confined to a saved, transient style context and restored
before the callback returns, including when painting raises an exception.

#### Scenario: ImageView paints without changing its widget classes

- **WHEN** the ImageView paints its background, a transparent image area or
  a selection
- **THEN** the ImageView's own CSS classes SHALL remain unchanged throughout
  the draw callback
- **AND** the widget CSS style captured before the snapshot SHALL remain
  valid until the snapshot finishes

#### Scenario: Canvas paints a selection without changing its widget classes

- **WHEN** the Canvas paints a selection or in-progress selection drag
- **THEN** the Canvas's own CSS classes SHALL remain unchanged throughout
  the draw callback
- **AND** its temporary `rubberband` style SHALL be restored afterwards

#### Scenario: Temporary style state is restored on failure

- **WHEN** painting raises after a temporary style has been applied on saved
  style state
- **THEN** the saved style state SHALL still be restored before the draw
  callback exits

### Requirement: CSS-themed painting keeps the normal GTK cascade

CSS-themed backgrounds, transparent-image areas and selection rectangles
SHALL continue to resolve through the widget's normal GTK style cascade,
including the active theme, application stylesheets and higher-priority user
overrides.

#### Scenario: ImageView transparency rules still match

- **WHEN** a stylesheet provides `.imageview` and `.imageview.transparent`
  rules
- **THEN** the ImageView background and transparent image area SHALL be
  painted using those rules as before

#### Scenario: Shipped and user rubberband rules still paint

- **WHEN** a selection is drawn on the ImageView or Canvas with the supplied
  `.rubberband` rule
- **THEN** the selection background and border SHALL paint visibly
- **AND** a user `.rubberband` rule at user priority SHALL override the
  shipped colour on both widgets

### Requirement: Repeated repaint is safe with changing styles

Repeated repaints of the ImageView or Canvas SHALL complete without a
use-after-free or crash when the active theme changes the computed style for
the temporary paint classes, including when GTK does not retain the old style
in its CSS cache.

#### Scenario: Repaint with CSS caching disabled

- **WHEN** an ImageView or Canvas is redrawn repeatedly with a stylesheet
  whose temporary classes change the computed style
- **AND** GTK's CSS style cache is disabled
- **THEN** every repaint SHALL complete without a segmentation fault or
  stale-style access
