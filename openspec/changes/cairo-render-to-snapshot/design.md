# Design

## Context

Both widgets currently use `set_draw_func` with cairo and call
`Gtk.render_background`/`Gtk.render_frame` with a style context. Those
helpers are deprecated in GTK 4.10. `Gdk.cairo_set_source_pixbuf` is
deprecated in 4.20; its replacement is a downloaded texture surface.

## Goals / Non-Goals

**Goals:** remove the deprecated render calls; keep the rubberband and
background appearance.

**Non-Goals:** changing the canvas scene graph or the image pipeline.

## Decisions

- Implement a `snapshot` vfunc and append the existing cairo drawing with
  `Gtk.Snapshot.append_cairo`.
- Draw the rubberband background and frame explicitly with the widget's
  CSS colours, because GTK 4.6 has no replacement for
  `gtk_render_background`.
- Replace the pixbuf source with a `Gdk.Texture` downloaded to a cairo
  image surface, cached per pixbuf.
- Keep the existing draw function for tests that call it directly.
- Alternative rejected: keep the deprecated helpers and filter the
  warnings.

## Risks / Trade-offs

- Rendering changes are easy to miss -> add rendered-pixel smoke tests
  for the rubberband and the transparent background.
- Downloading a texture per frame is costly -> cache the surface.

## Migration Plan

1. Move the canvas rubberband to `snapshot`.
2. Move the image view.
3. Replace the pixbuf source.
4. Remove the allowlist entries.
