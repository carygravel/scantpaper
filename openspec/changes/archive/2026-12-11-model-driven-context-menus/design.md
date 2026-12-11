# Design

## Context

See `proposal.md` for the motivation. The current state that shapes the
approach:

- `src/scantpaper/app.ui:4-223` defines `detail_popup` and `thumb_popup` as
  plain `GtkPopover` objects containing a vertical `GtkBox` of `GtkButton`,
  `GtkToggleButton`, and `GtkSeparator` children.
- `_connect_popover_signals` (`app_window.py:869-908`) connects each button's
  `clicked` signal to a `_on_*` wrapper in `session_mixins.py`; those wrappers
  only forward to the matching `win.*` action method.
- `_handle_clicks` (`app_window.py:916-936`) chooses the popover from the
  clicked surface and calls `_show_popover_at_pointer`
  (`app_window.py:938-975`), which translates the click with `compute_point`
  and sets a 1x1 pointing rectangle before `popup()`.
- `_update_uimanager` (`app_window.py:1207-1248`) enables or disables the
  page-dependent actions and also calls `detail_popup.set_sensitive(enabled)`.
- The menubar is already a `GtkPopoverMenuBar` fed by the `main-menu` model
  (`app.ui:224-499`), including a `win.tooltype` radio section with
  `dragger`/`selector`/`selectordragger` targets.
- The supported floor is GTK 4.6.9 and PyGObject 3.42.1. The jammy CI job runs
  the full test suite on that floor.
- GTK 4.6.9's own `GtkTextView` implements the target pattern in
  `gtk/gtktext.c`: `gtk_popover_menu_new_from_model()`,
  `gtk_popover_set_has_arrow(FALSE)`, `gtk_widget_set_halign(START)`,
  `gtk_popover_set_pointing_to()`, and `gtk_popover_popup()`.

## Goals / Non-Goals

**Goals:**

- Replace the button panels with standard, model-driven context menus that
  have the same behaviour and presentation model as the in-window menubar.
- Keep the existing pointer anchoring, on-screen clamping, and thumbnail
  `Page range` side effect.
- Bind menu items to the existing window actions so sensitivity and radio
  state have one source of truth.
- Remove the per-item signal table and the action-forwarding wrappers.
- Stay within the GTK 4.6 API budget.

**Non-Goals:**

- Adding, removing, or reordering commands, or changing what each command
  does.
- Changing the image-view tool model or adding a new tool.
- Keyboard-triggered context menus (for example Shift+F10). The model makes
  that easier later, but it is not part of this change.
- Submenus. Both menus stay flat, so the 4.14 nested-submenu flags are not
  needed.
- Changing the menubar or any other dialog.
- Pixel-matching GTK3's `GtkMenu`; the target is the GTK4 menu idiom.

## Decisions

### D1. Use `GtkPopoverMenu` with `Gio.Menu` models in `app.ui`

Define `detail-menu` and `thumb-menu` next to `main-menu`, and replace the two
popover objects with `GtkPopoverMenu` objects that reference them through the
`menu-model` property. Set `has-arrow` to false, `halign` to start, and
`position` to bottom, matching GTK's text-view context menu. Keep `autohide`
true.

Rationale: this is the supported GTK4 menu component, it gives standard menu
items, sections, keyboard navigation, mnemonics, accelerators, and accessible
roles without custom widgets, and the project already uses the same model
mechanism for the menubar. `GtkBuilder` handles the `menu-model` reference in
the same way as the existing `GtkPopoverMenuBar`.

Alternatives considered:

- Keep the plain popover and style the buttons as menu rows. GTK4 does not
  expose `GtkModelButton` to PyGObject, so this would be a CSS imitation with
  no menu semantics. Rejected.
- Reintroduce `GtkMenu`. It does not exist in GTK4. Rejected.
- Build the popovers from code instead of `app.ui`. The UI definition already
  holds the menubar model and the objects; keeping both menus in the same file
  makes the models reviewable beside the menubar. Rejected.

### D2. Keep the window-parented pointer anchor

Both popovers remain parented to the main window once at startup. The existing
`_handle_clicks` and `_show_popover_at_pointer` logic stays: translate the
gesture point into the window's coordinate space with `compute_point`, set a
1x1 pointing rectangle, and pop up. The only additions are the `has-arrow`,
`halign`, and `position` properties in the UI definition.

Rationale: it is already tested on the real-window path, it works on GTK 4.6,
and GTK's placement logic handles screen-edge flipping. Reparenting the popover
to the clicked widget at click time would save the translation but changes
ownership and risks mapping flicker for no user-visible gain.

### D3. Bind every item to an existing window action

Use the action names already registered by the window.

Image view:

- Tools: `win.tooltype` with targets `dragger`, `selector`, and
  `selectordragger`.
- Zoom: `win.zoom-100`, `win.zoom-to-fit`, `win.zoom-in`, `win.zoom-out`.
- Rotate: `win.rotate-90`, `win.rotate-180`, `win.rotate-270`.
- Crop: `win.crop-selection`.
- Edit: `win.cut`, `win.copy`, `win.paste`, `win.delete`.
- Properties: `win.properties`.

Thumbnail list:

- File: `win.save`, `win.email`, `win.print`.
- Select: `win.select-all`, `win.select-odd`, `win.select-even`,
  `win.select-invert`.
- Rotate: `win.rotate-90`, `win.rotate-180`, `win.rotate-270`.
- Crop: `win.crop-selection`.
- Edit: `win.cut`, `win.copy`, `win.paste`, `win.delete`.
- OCR: `win.clear-ocr`.
- Properties: `win.properties`.

Remove `_connect_popover_signals` and its call, and replace it with a short
method that only sets the popover parents (the models and properties are in
`app.ui`). Remove the `_on_*` wrappers in `session_mixins.py` that existed only
for that table; methods with the same names in other classes are unaffected.
Keep `_on_quit`.

Remove `detail_popup.set_sensitive(enabled)` from `_update_uimanager`. The
window actions already carry the page-dependent state, and the menu items bind
to them. This has three deliberate consequences:

- `Paste` is insensitive when the clipboard is empty, matching the action and
  the menubar; the old button was always sensitive.
- Thumbnail commands such as selection and properties now follow their
  actions; the old buttons were always sensitive.
- The tool radio group is insensitive without a selected page because
  `_update_uimanager` disables `win.tooltype`, exactly as the old
  popover-wide sensitivity disabled the tool buttons. This is preserved
  behaviour, not a new restriction.

The thumbnail `Page range = selected` assignment in `_handle_clicks` stays
unchanged.

### D4. Present the tool choice as a radio group

Use three items on `win.tooltype` with the same targets as the View menu. The
item matching the action state is checked. Do not use
`display-hint="horizontal-buttons"` for now: on GTK 4.6 that switches the
section to the iconic/linked presentation, hides the radio indicator, and
changes the active-state styling. Radio rows are consistent with the menubar,
floor-compatible, and a smaller design change. A horizontal segmented
presentation can be reconsidered separately after jammy.

GTK exposes the generated menu items with the menu-item accessible role; the
radio indicator and checked state are visual. A distinct radio accessible role
would need a private-API workaround, so it is deferred until the toolkit floor
moves.

### D5. Reuse menubar labels and accelerators; add mnemonics carefully

Use the existing menubar label and msgid where the command is the same, for
example `_Pan`, `_Select`, `_Select & pan`, `Cu_t`, `_Copy`, `_Paste`,
`_Delete`, `_Crop`, and `Propert_ies`. Keep the context menu's current visible
wording where it differs (`Zoom 100%`, `Select All`, `Select Odd`,
`Select Even`, `Invert selection`). Add a mnemonic where it does not collide
with another item in the same menu; do not invent duplicate mnemonics just to
have one on every row.

Accelerators are supplied by `Gtk.Application.set_accels_for_action`, so the
menu shows them automatically where they are registered (`Ctrl+S`,
`Ctrl+Shift+R`, and so on). Commands without a registered accelerator show
none; that matches the menubar and is out of scope.

The context menus combine commands that the menubar keeps in separate
submenus, so menubar mnemonics can collide when copied verbatim. Re-check each
menu as a whole: for example Print/Paste and Email/Even collide in the
thumbnail menu, and Pan/Paste collide in the image-view menu. Adjust the
underscore position or omit that item's mnemonic; keep the visible wording.

### D6. Keep the change inside the GTK 4.6 API budget

Use `Gtk.PopoverMenu` and `Gtk.PopoverMenu.new_from_model()`/the
`menu-model` property, `has-arrow`, `pointing-to`, and `halign`. Do not use the
`GtkPopoverMenu:flags` property or `set_flags`/`get_flags` (4.14), nested
submenus, or `Gtk.Widget.set_limit_events` (4.18). No new dependency and no
jammy drop.

### D7. Test the model boundary and the real popover

Test at two levels:

- Model-level tests load the real `app.ui`, assert both objects are
  `Gtk.PopoverMenu` with non-null models and no arrow, assert the expected
  `win.*` action names and tool targets, and assert every action in both
  models is registered on the window.
- Widget-level tests keep the existing real-window pointer-anchor test (now
  with `Gtk.PopoverMenu`), assert the popover's accessible role is `MENU`, and
  assert standard menu behaviour where it is stable across GTK 4.6 and newer.
  Item widgets are GTK internals; tests should read the menu model and the
  public accessibility role rather than looking up deleted button IDs. The
  generated items expose `MENU_ITEM`; GTK does not expose a distinct radio role
  for the tool group, so the tests assert the model targets and the
  `win.tooltype` state rather than an item radio role.

Delete the wrapper-only `test_tool_actions` calls for the removed `_on_*`
methods. Keep the action tests that cover the underlying `win.*` methods.

## Risks / Trade-offs

- [A model action is renamed or removed and the context menu silently loses
  the item] -> Extend the existing menubar action-registration test to cover
  both context menu models.
- [Action-bound sensitivity changes the thumbnail menu from always-enabled
  buttons to action-driven items] -> This is intentional and matches the
  menubar; cover it with the model/action test and a focused sensitivity
  test.
- [The tool radio group becomes insensitive without a page because the action
  is disabled] -> Preserved from the old popover-wide sensitivity; document
  it in the spec scenario and do not special-case it.
- [Menu labels with new mnemonics create new msgids] -> Reuse menubar msgids
  where possible, keep the visible wording, regenerate the `.pot`, and run
  `dev/check_po.py`. Do not add unfuzzy translations.
- [GTK 4.6 renders popover menus slightly differently from 4.24] -> Use only
  floor APIs, avoid `display-hint`, and rely on the jammy CI job plus the
  existing real-window anchor test.
- [Popup placement changes when the arrow is removed] -> The pointing
  rectangle and GTK's edge clamping still apply; the existing two-click
  position test verifies that the menu follows the pointer.
- [The menu is rebuilt by GTK and no longer exposes stable child IDs] ->
  Tests assert the model and accessible role; no production code depended on
  the child IDs outside the deleted signal table.
- [GTK exposes generated popover-menu items as menu items, not radio items]
  -> Keep the visual radio/checked presentation and assert the model targets
  and action state. Revisit the radio accessible role when the toolkit floor
  moves; see `release_procedure.md`.

## Migration Plan

Single commit. There is no stored data, file format, or service migration.
Reverting the commit restores the old `app.ui` popovers and the
`_connect_popover_signals` wiring. Update the README bullet, regenerate the
translation template, run the full test suite (including the jammy job), and
archive the change in the commit that completes the tasks.

## Open Questions

None that affect the spec or the approach. A horizontal-button presentation
for the tool group can be evaluated independently once jammy is dropped. The
tool radio accessible role is deferred with the same floor move; the visual
checked state remains the contract until then.
