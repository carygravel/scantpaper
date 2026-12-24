# Proposal

## Why

The coredump attached to issue #132 shows that the Breeze crash is a
use-after-free of a GTK CSS style during a `GtkImageView` snapshot, not a
scrollbar-layout failure. Below the cysignals re-raise frames the fault is
in `gtk_css_style_snapshot_outline()`, called after
`gtk_widget_create_render_node()` has captured the widget's `GtkCssStyle`.
During the widget's snapshot callback, `ImageView._draw_func()` adds and
removes CSS classes on the widget itself (`background`, `transparent` and
`rubberband`). That invalidates and replaces the widget's CSS style while
GTK still holds the style captured before the snapshot; GTK then reads the
freed style when it renders the outline on return. The faulting value is
glibc tcache metadata in the freed style, confirming the use-after-free.

The same widget-class mutation is present in the Canvas selection path
(`Canvas._draw_selection_rubberband()` toggles `rubberband` during draw).
A minimal GTK 4.24 drawing area that toggles `background` during its draw
function reproduces the crash under Breeze with GTK's CSS cache disabled,
which explains why the failure is theme-sensitive without implicating the
patched scrollbar CSS.

## What Changes

- Stop mutating the ImageView's or Canvas's own CSS classes during its draw
  or snapshot callback.
- Apply the permanent `imageview` class to the ImageView outside drawing.
- Keep the CSS-themed background, transparent-image and rubberband paints by
  applying their temporary classes to a saved `Gtk.StyleContext` state, whose
  transient CSS node is used for `Gtk.render_background()` and
  `Gtk.render_frame()`, and restore that state after each paint.
- Share the saved-style helper between the ImageView and Canvas, restoring
  state on every return path including exceptions.
- Preserve the existing GTK CSS cascade: active theme, application
  `.rubberband` rule and higher-priority user overrides keep working on the
  GTK 4.6 floor.
- Record the additional GTK 4.10 style-context deprecations
  (`StyleContext.save`, `add_class`, `restore`) in the documented
  floor-pinned allowlist, with no warning suppression.
- Add regression coverage that the draw callbacks never change the widget's
  CSS classes or invalidate its style, plus a real-snapshot repaint test
  under a non-cached changing style, and keep the existing pixel/theme tests.
- Correct the Breeze crash documentation and changelog so the scrollbar
  patch is not credited with fixing this SIGSEGV.

## Capabilities

### New Capabilities

- `drawing-style-safety`: how Cairo-drawn widgets resolve CSS-themed paints
  without mutating widget CSS state during draw or snapshot, and without
  losing the normal GTK style cascade.

### Modified Capabilities

- `platform-compatibility`: saved style-context state used by draw-time
  styling SHALL be available at the GTK 4.6 floor and its GTK 4.10
  deprecations SHALL be listed as floor-pinned allowlist entries.

## Impact

- `src/scantpaper/helpers.py`: shared saved-style-context context manager.
- `src/scantpaper/imageview.py`: construct-time `imageview` class and
  saved-style rendering for background, transparency and selection.
- `src/scantpaper/canvas.py`: saved-style rendering for the selection
  rubberband.
- `src/scantpaper/deprecations.py`: floor-pinned allowlist entries for the
  saved style-context APIs.
- `src/scantpaper/tests/`: invariant tests for both widgets, helper tests,
  updated render-call assertions, and a snapshot-level repaint regression.
- `README.md` and `changelog.md`: corrected Breeze diagnosis and fix note.
- No new dependencies, data-model changes or saved-format changes. The
  existing Breeze scrollbar PPA work is unchanged and is not claimed to fix
  this crash.
