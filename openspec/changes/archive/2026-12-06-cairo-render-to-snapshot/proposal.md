# Proposal

## Why

Five deprecation warnings come from `Gtk.render_background`,
`Gtk.render_frame`, `Gtk.Widget.get_style_context`, and
`Gdk.cairo_set_source_pixbuf`. The rubberband's colours are defined by
the `.rubberband` CSS rule, including a user override at higher
priority, and a full replacement needs a computed CSS colour that the
GTK 4.6 floor does not expose. The pixbuf source would need libglycin.

## What Changes

- Keep the CSS-styled rubberband drawing on `get_style_context` plus
  `render_background`/`render_frame` at the floor.
- Keep `Gdk.cairo_set_source_pixbuf` for the pixbuf surface.
- Record those four calls as floor/dependency-pinned entries in
  `src/scantpaper/deprecations.py` rather than deferred to this change.
- No rendering code changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the CSS-styled rubberband SHALL keep its
  floor-pinned drawing, and the allowlist SHALL record the replacement
  and the version or dependency that provides it.

## Impact

- Shipped code: none.
- Tests: the existing rubberband theming tests remain authoritative.
- Dependencies: none.
- User-visible behaviour: none.
