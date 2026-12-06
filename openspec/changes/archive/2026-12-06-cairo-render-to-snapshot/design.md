# Design

## Context

The canvas and image view draw a selection rubberband with
`Gtk.render_background` and `Gtk.render_frame` after adding the
`.rubberband` CSS class. The shipped rule sets a translucent
`background-color` and a 1px border from the theme, and a user rule at
user priority may override either. The existing tests assert both the
shipped rule and the user override.

Replacing those helpers with explicit Cairo drawing needs the computed
`background-color`, `border-color`, and `border-width`. On this
PyGObject the style context exposes only `get_color` (foreground) and
`lookup_color` (named colours); `Gtk.StyleContext.get_property` is the
GObject property getter, and `Gtk.Widget.get_color` arrives in GTK 4.10.
`Gdk.cairo_set_source_pixbuf` would need `Gdk.Texture.download` from a
texture built by `Gdk.Texture.new_for_pixbuf` (deprecated in 4.20) or
libglycin.

## Goals / Non-Goals

**Goals:** keep the rubberband themeable and remove no working feature.

**Non-Goals:** changing the rendering approach before the floor provides
a computed CSS colour API or a non-deprecated pixbuf-to-texture path.

## Decisions

- Keep `get_style_context`, `render_background`, and `render_frame` for
  the CSS-styled rubberband.
- Keep `Gdk.cairo_set_source_pixbuf` for the pixbuf surface.
- Move the four symbols from the deferred category to the floor-pinned
  category in `deprecations.py`, naming the replacement and the version
  or dependency that provides it.
- Alternative rejected: draw explicit colours. That would hardcode the
  theme or drop the user override, changing visible behaviour.
- Alternative rejected: keep the entries deferred to this change. The
  change no longer has an implementation, so the entries belong on the
  floor list.

## Risks / Trade-offs

- The four warnings remain until the floor rises or libglycin is adopted.
  They are documented and counted by the allowlist.
- A future themed-snapshot approach can revisit the selection drawing
  without changing the public behaviour.

## Migration Plan

No migration. Update the allowlist classification and archive this
decision.
