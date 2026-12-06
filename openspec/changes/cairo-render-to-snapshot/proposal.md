# Proposal

## Why

Five deprecation warnings come from `Gtk.Widget.get_style_context`,
`Gtk.render_background`, and `Gtk.render_frame`, and one more from
`Gdk.cairo_set_source_pixbuf`. The supported replacement is a `snapshot`
vfunc with `Gtk.Snapshot.append_cairo` and a texture surface.

## What Changes

- Move `canvas.py`'s and `imageview.py`'s rubberband and background
  drawing into a `snapshot` vfunc, drawing the background and frame
  explicitly.
- Replace `Gdk.cairo_set_source_pixbuf` with
  `Gdk.Texture.download` plus `cairo_set_source_surface`.
- Remove the cairo render and pixbuf entries from
  `ALLOWED_DEPRECATIONS`.
- Add rendered-pixel smoke tests for the rubberband.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the application SHALL not use the deprecated
  render helpers or pixbuf source, and the warning allowlist SHALL drop
  those entries.

## Impact

- Shipped code: `canvas.py`, `imageview.py`.
- Tests: the canvas and image-view suites, plus new pixel smoke tests.
- Dependencies: none.
- User-visible behaviour: the rubberband and background must look the
  same.
