# Tasks

## 1. Define the context menu models and popovers

- [x] 1.1 Add a `detail-menu` `Gio.Menu` model to `src/scantpaper/app.ui`
      with these sections and action bindings: Tools (`win.tooltype` targets
      `dragger`, `selector`, `selectordragger`), Zoom (`win.zoom-100`,
      `win.zoom-to-fit`, `win.zoom-in`, `win.zoom-out`), Rotate
      (`win.rotate-90`, `win.rotate-180`, `win.rotate-270`), Crop
      (`win.crop-selection`), Edit (`win.cut`, `win.copy`, `win.paste`,
      `win.delete`), and Properties (`win.properties`). Reuse the menubar
      labels and mnemonics where the command is identical, adjusting or
      omitting a mnemonic that would collide inside the combined menu. Verify:
      a model-level test extracts exactly these action names and the three
      tool targets from the builder.
- [x] 1.2 Add a `thumb-menu` model with File (`win.save`, `win.email`,
      `win.print`), Select (`win.select-all`, `win.select-odd`,
      `win.select-even`, `win.select-invert`), Rotate (three rotate actions),
      Crop (`win.crop-selection`), Edit (cut/copy/paste/delete), OCR
      (`win.clear-ocr`), and Properties (`win.properties`). Keep the current
      visible wording for the selection commands and add unique mnemonics.
      Verify: the same model test extracts these actions and labels.
- [x] 1.3 Replace the `detail_popup` and `thumb_popup` `GtkPopover` objects
      with `GtkPopoverMenu` objects that use `menu-model`, `has-arrow` false,
      `halign` start, `position` bottom, and `autohide` true. Verify:
      `test_app_ui.py` asserts both objects are `Gtk.PopoverMenu`, their
      `get_menu_model()` is non-null, and `get_has_arrow()` is false.
- [x] 1.4 Remove the old popover children, including the `context_*`,
      `detail_*`, and `thumb_*` button IDs and the `GtkBox`/`GtkSeparator`
      tree. Verify: `grep` finds no references to the removed IDs and loading
      `app.ui` constructs without a GtkBuilder error.
- [x] 1.5 Add the model-level tests to `src/scantpaper/tests/test_app_ui.py`
      for the popover type, model presence, no arrow, expected action names,
      and tool targets. Verify: `pytest
      src/scantpaper/tests/test_app_ui.py -k "context or popup"` passes.

## 2. Replace the signal wiring with action-bound menus

- [x] 2.1 Remove `_connect_popover_signals` and its call from
      `src/scantpaper/app_window.py`. Replace it with the minimal setup that
      parents `detail_popup` and `_thumb_popup` to the window. Verify:
      `grep` finds no `_connect_popover_signals` references and the real-window
      anchor test still maps both popovers.
- [x] 2.2 Delete the `_on_*` wrappers in `src/scantpaper/session_mixins.py`
      that existed only for the context-menu signal table, keeping `_on_quit`
      and same-named methods in other classes. Verify: `grep` shows no
      remaining references to the deleted session wrappers.
- [x] 2.3 Remove `self.detail_popup.set_sensitive(enabled)` from
      `_update_uimanager`; keep the action enable/disable loop. Verify: the
      existing action tests pass, and a focused check shows Paste is
      insensitive while the clipboard is empty and sensitive when it has data.
- [x] 2.4 Keep `_handle_clicks` and `_show_popover_at_pointer` unchanged apart
      from the popover type, and keep the thumbnail `Page range = selected`
      assignment. Verify: `test_handle_clicks` and the real-window anchor test
      pass for both surfaces.
- [x] 2.5 Delete the wrapper-only `test_tool_actions` calls for the removed
      `_on_*` methods from `src/scantpaper/tests/test_session_mixins.py`,
      keeping the `_on_quit` assertion. Verify: `pytest
      src/scantpaper/tests/test_session_mixins.py` passes.

## 3. Cover menu behaviour and accessibility

- [x] 3.1 Extend the action-registration check in
      `src/scantpaper/tests/test_app_window.py` to collect the `win.*` actions
      from both context menu models and assert each is registered on the
      window. Verify: the test fails if a model action is missing.
- [x] 3.2 Add a test that the opened image-view and thumbnail popovers expose
      the menu accessible role. Verify: `Gtk.Accessible.get_accessible_role()`
      returns `Gtk.AccessibleRole.MENU` for both.
- [x] 3.3 Confirm the detail model's three `win.tooltype` targets are the
      three tool states and that the window's current `win.tooltype` state is
      one of them; GTK renders the checked item and exposes generated items as
      menu items, not radio items. Verify:
      `test_detail_context_menu_actions_and_tool_targets` and `test_init`
      assert the targets and state.
- [x] 3.4 Extend the real-window anchor test to open both popovers, assert no
      pointer arrow, and keep the two-click position assertion. Verify:
      `pytest src/scantpaper/tests/test_app_ui.py -k context` passes.
- [x] 3.5 Add a sensitivity test for a page-dependent command: insensitive
      with no selection, sensitive with one, and still visible in both cases.
      Verify: the test exercises the action-bound menu item rather than a
      deleted button ID.
- [x] 3.6 Run `pytest -m "not slow"` and then `pytest`; verify the full suite
      passes. The save-PDF slow canary is unaffected but must still pass.
- [x] 3.7 Run `python3 dev/check_test_coverage.py`; verify zero unexecuted
      statements in shipped and test code and no worse partial-branch count.

## 4. Document the change and refresh translations

- [x] 4.1 Update the right-click context menu bullet in `README.md` to say the
      menus are model-driven GTK4 menus with sections, radio tool selection,
      keyboard hints, and action-driven sensitivity, while keeping the
      pointer-anchoring text. Verify: the bullet describes the behaviour a
      user sees.
- [x] 4.2 Regenerate the translation template with
      `PYTHONPATH=src python3 dev/generate_pot.py`. Verify: the diff contains
      only the expected menu-label changes.
- [x] 4.3 Run `PYTHONPATH=src python3 dev/check_po.py`. Verify: the catalog
      checks pass and no unfuzzy translation was added.

## 5. Integration and quality gates

- [x] 5.1 Run `ruff check .`, `ruff format --check .`, and `ty check .`.
      Verify: all three report no errors.
- [x] 5.2 Run `openspec validate --changes --strict --no-interactive` and
      `openspec validate --specs --strict --no-interactive`. Verify: both
      pass.
- [x] 5.3 Confirm the `jammy` CI job passes the full suite on GTK 4.6.9 and
      PyGObject 3.42.1. Verify: the job is green; no test is skipped for a
      missing toolkit API.

## Workflow follow-up

- Archive the change in the commit that completes the tasks, after the review
  and the full CI matrix pass.
- Run `openspec validate --archived --no-interactive` after archiving.
