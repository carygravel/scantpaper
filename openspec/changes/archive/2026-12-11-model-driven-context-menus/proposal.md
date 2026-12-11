# Proposal

## Why

The GTK4 port kept the right-click menus as plain `GtkPopover` widgets filled
with ordinary `GtkButton` and `GtkToggleButton` children. They do not read as
menus: the popover draws a pointer arrow, the items get button padding and
centred labels, the selected tool is shown as a pressed button rather than a
radio item, and no accelerator or mnemonic hints appear. They also expose
button roles rather than menu roles to assistive technology, and Up/Down menu
navigation is absent.

The rest of the application already uses model-driven menus: the in-window
menubar is a `GtkPopoverMenuBar` fed by the `main-menu` model, and its
`win.tooltype` entries are radio items on the supported toolkit floor. The
context menus are the remaining hand-built outlier, so aligning them removes
duplicated wiring and makes the menus behave and look like the menubar.

## What Changes

- Replace the `detail_popup` and `thumb_popup` `GtkPopover` objects with
  `GtkPopoverMenu`s populated from `Gio.Menu` models defined in `app.ui`.
- Keep the existing pointer anchoring: translate the click into the popover
  parent's coordinate space and call `set_pointing_to()` before `popup()`.
- Set `has-arrow` to false and `halign` to start, matching GTK's own text-view
  context menus.
- Bind every menu item to its existing `win.*` action instead of a direct
  `clicked` handler. Item sensitivity then follows the action's enabled state.
- Render the image-view tool choice as a radio group on the stateful
  `win.tooltype` action. The same group already exists in the View menu.
- Preserve the current item sets, ordering, and labels: zoom, rotate, crop,
  cut/copy/paste/delete, and properties for the image view; save, email,
  print, selection, rotate, crop, cut/copy/paste/delete, clear OCR, and
  properties for the thumbnail list.
- Gain standard menu behaviour: mnemonics, accelerator hints, Up/Down and
  Escape keyboard navigation, and menu/menu-item accessible roles.
- Remove the now-unused per-item `clicked` handlers and the
  `_connect_popover_signals` wiring.
- Document the changed menu presentation in `README.md`.
- Stay within the GTK 4.6.9 / PyGObject 3.42 jammy floor: use the base
  `GtkPopoverMenu` constructor, not the 4.14 flags property or getter/setter,
  and do not rely on nested submenus.

This is a presentation and interaction change only; it does not add, remove,
or reorder menu commands, and it does not change menu contents per surface
beyond the tool-radio presentation.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `context-menus`: the right-click surfaces keep their pointer anchoring and
  on-screen clamping, but the menus become model-driven `GtkPopoverMenu`s with
  standard menu semantics: action-bound items, a radio group for the active
  tool, action-driven sensitivity, mnemonics and accelerators, keyboard
  navigation, and menu accessibility roles.

## Impact

- `src/scantpaper/app.ui`: add the two `Gio.Menu` models and change the two
  popover objects to `GtkPopoverMenu` with `menu-model` and `has-arrow`
  properties.
- `src/scantpaper/app_window.py`: keep `_handle_clicks` and
  `_show_popover_at_pointer`; remove `_connect_popover_signals` and the
  per-item signal table; drop the redundant popover-wide sensitivity toggle.
- `src/scantpaper/session_mixins.py`: remove the `_on_*` wrappers that only
  forward to actions.
- Tests: move the wrapper tests to action-based assertions, extend
  `test_app_ui.py` to check menu models, radio state, and action-driven
  sensitivity, and keep the real-window pointer-anchor test. The jammy CI job
  runs the full suite on GTK 4.6.9.
- `README.md`: update the right-click context menu bullet.
- Translations: labels reuse the existing menubar msgids where possible;
  adding mnemonics changes the affected msgids and needs the normal catalog
  refresh.
- No database, file-format, dependency, or CLI changes. No new dependency.
- Toolkit floor: GTK 4.6.9 and PyGObject 3.42.1 remain sufficient; no jammy
  drop is required.
