# Tasks

No implementation is planned in this change.

The rubberband stays on the CSS-styled `get_style_context` +
`render_background`/`render_frame` path, and the pixbuf surface stays on
`Gdk.cairo_set_source_pixbuf`, because the GTK 4.6 floor has no computed
CSS colour API and the pixbuf-to-texture path needs libglycin.

The four symbols are recorded as floor-pinned entries in
`src/scantpaper/deprecations.py`. Revisit them when the floor rises to
GTK 4.10 or libglycin is adopted.
