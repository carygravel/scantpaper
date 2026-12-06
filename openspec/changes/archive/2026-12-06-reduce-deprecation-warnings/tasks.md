# Tasks

## 1. pikepdf image access

- [x] 1.1 Add `page_images(page)` to `savethread.py`: probe with
  `hasattr(page, "get_images")`, call `get_images(recursive=False)` when
  present, and fall back to `page.images`. Unit-test both branches with a
  real page and a fake object that lacks `get_images`; verify
  `pytest src/scantpaper/tests/test_savethread.py -k page_images` passes.
- [x] 1.2 Replace the three `page.images` accesses in `savethread.py`
  with the helper; verify
  `pytest src/scantpaper/tests/test_savethread.py
  src/scantpaper/tests/test_1111_save_pdf.py
  src/scantpaper/tests/test_1162_save_multipage_pdf.py -q` passes with no
  `Page.images` warning.
- [x] 1.3 Replace the five test-side `.images` accesses in
  `test_1111_save_pdf.py` and `test_savethread.py` with the helper; verify
  the same run emits no `Page.images` warning.
- [x] 1.4 Add a fixture PDF whose image sits inside a form XObject and
  assert that `page_images()` with `recursive=False` does not report it,
  documenting the preserved behaviour; verify the new test passes.

## 2. Mechanical GTK sweep

- [x] 2.1 Replace every shipped `.show()` / `.hide()` with
  `set_visible(True)` / `set_visible(False)`, and give the `Dialog` base
  non-deprecated `show`/`hide` wrappers so `ScanDialog.hide()` still
  dispatches; verify `ruff check .` and
  `pytest src/scantpaper/tests/test_layer.py
  src/scantpaper/tests/test_session_mixins.py
  src/scantpaper/tests/test_tool_menu_mixins.py` pass.
- [x] 2.2 Replace `StyleContext.save/add_class/restore` in `canvas.py` and
  `imageview.py` with `Widget.add_css_class` / `remove_css_class`, and
  change the `test_imageview.py` assertion from `has_class` to
  `has_css_class`; verify `pytest src/scantpaper/tests/test_7_canvas.py
  src/scantpaper/tests/test_imageview.py
  src/scantpaper/tests/test_selection_css.py` passes with no
  `StyleContext` warning.
- [x] 2.3 Replace `Widget.get_allocation()` with a `Gdk.Rectangle` built
  from `get_width()` and `get_height()` via a `widget_allocation()`
  helper; verify `pytest src/scantpaper/tests/test_7_canvas.py
  src/scantpaper/tests/test_imageview.py` passes.
- [x] 2.4 Replace `get_allocated_width()` in `test_thumbnail_display.py`
  with `get_width()`; verify that module passes with no
  `get_allocated_width` warning.
- [x] 2.5 Run the full suite and record the warning count; verify the
  eight mechanical warnings are gone and the report is down from 275 to
  about 87.

## 3. GLib assertion

- [x] 3.1 Reproduce the `g_value_get_int` assertion. It is a PyGObject
  marshalling bug on `Gtk.Editable::insert-text`, not a test-state leak.
  Move the date entry to `Gtk.EventControllerKey` for `+`/`-` and
  `Gtk.EntryBuffer::inserted-text` for filtering; verify the full suite
  emits no `g_value_get_int` warning.
- [x] 3.2 Add a regression test that sets the date entry text and asserts
  no `g_value_get_int` warning is recorded; verify it passes.

## 4. Warning budget gate

- [x] 4.1 Add `ALLOWED_DEPRECATIONS` with the 10 floor-pinned entries
  (six `Gtk.FileChooser` calls, `Calendar.select_day`,
  `CssProvider.load_from_data`, `Gdk.Texture.new_for_pixbuf`,
  `Gdk.cairo_set_source_pixbuf`) and the deferred legacy-widget entries,
  each naming either its replacement version or its follow-up change;
  unit-test the classifier with synthetic warnings.
- [x] 4.2 Add the `pytest_warning_recorded` / `pytest_sessionfinish` hooks
  in `conftest.py`; verify a clean full run passes and that a synthetic
  `Gtk.Widget.show()` call fails the run.
- [x] 4.3 Document the allowlist and the gate in the testing section of
  `README.md`; verify the documented command matches the suite.
- [x] 4.4 Create the five follow-up changes:
  `tree-view-to-list-view`, `combo-box-to-drop-down`,
  `dialog-to-window`, `entry-completion-popover`,
  `cairo-render-to-snapshot`.

## 5. Integration

- [x] 5.1 Run `pytest` and verify only the allowlisted warnings remain;
  run `ruff check .`, `ruff format --check .`, and `ty check .`.
- [x] 5.2 Run `pytest --fail-on-skip` in the canonical environment and
  verify no test skips.
- [x] 5.3 Run `openspec validate --changes --strict --no-interactive`
  and verify it passes.
