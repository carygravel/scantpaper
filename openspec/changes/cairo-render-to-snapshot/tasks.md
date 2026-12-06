# Tasks

## 1. Snapshot drawing

- [ ] 1.1 Move `canvas.py`'s rubberband drawing into a `snapshot` vfunc
  using `Gtk.Snapshot.append_cairo`, drawing the background and frame
  explicitly; verify `pytest src/scantpaper/tests/test_7_canvas.py`
  passes with no `render_background` or `render_frame` warning.
- [ ] 1.2 Move `imageview.py`'s rubberband and transparent-background
  drawing into a `snapshot` vfunc; verify `pytest
  src/scantpaper/tests/test_imageview.py` passes.
- [ ] 1.3 Replace `Gdk.cairo_set_source_pixbuf` with a cached
  `Gdk.Texture.download` surface; verify the image view still paints.
- [ ] 1.4 Add rendered-pixel smoke tests for the rubberband; run the full
  suite, remove the render and pixbuf entries from
  `ALLOWED_DEPRECATIONS`, and verify no render deprecation warning
  remains.
