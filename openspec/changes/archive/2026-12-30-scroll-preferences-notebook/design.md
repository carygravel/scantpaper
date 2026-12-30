# Design

## Context

See `proposal.md` - Why, and `specs/dialog-layout/spec.md` for the required
behaviour.

`PreferencesDialog.__init__` builds a `Gtk.Notebook` with
`set_vexpand(True)` and appends two bare `Gtk.Box` pages ("Scan options" and
"General options"). Both boxes already use `spacing=DIALOG_ROW_SPACING`,
`set_margins(..., 0)` and `valign=Gtk.Align.START`, and no row requests
vertical expansion (the `dialog-layout` requirement "Dialog rows keep their
natural height" covers this). A `Gtk.Notebook` asks for the largest natural
height among its pages, so the window is sized from the General options
content:

| Configured tools | General page | Window |
|------------------|--------------|--------|
| 0 | 574 px | 695 px |
| 1 (default) | 614 px | 735 px |
| 5 | 774 px | 895 px |
| 10 | 974 px | 1095 px |

The established GTK4 idiom in this codebase is a `Gtk.ScrolledWindow`
holding a top-aligned, non-expanding box as the notebook page:
`dialog/pagecontrols.py:224` (Page Options), `dialog/sane.py:247` (scanner
option groups), `scan_menu_item_mixins.py:290` (Postprocessing), the Clean up
dialog, and `dialog/tesseractparams.py:81`, which also bounds its height.
The `dialog-layout` requirement "A short window still scrolls a notebook
page" exists because of these pages; Preferences was left out.

A throwaway prototype (wrapping both pages in scrolled windows and calling
`set_default_size(-1, 600)` before `present()`) verified the approach under
Xvfb:

| Configured tools | Window | General page vadjustment upper / page size |
|-----------------|--------|---------------------------------------------|
| 1 | 399 x 600 | 614 / 479 |
| 10 | 399 x 600 | 974 / 479 |

The window height is constant while the scrollable content grows. Without
the bounded default height the same prototype collapses to 167 px, because a
`Gtk.ScrolledWindow` with an automatic vertical policy requests only its
minimum (~46 px) rather than its child's natural height.

## Goals / Non-Goals

**Goals:**

- Both Preferences notebook pages scroll when the window is shorter than
  their content.
- The dialog opens at a fixed, screen-fitting height that no number of
  user-defined tools can increase.
- Rows keep their natural height inside the viewport, and the action
  buttons stay outside the scrolled area.
- No new translatable strings, tabs, settings or dependencies.

**Non-Goals:**

- Moving the user-defined tool list to its own tab or otherwise regrouping
  preferences.
- Adding Preferences size persistence (only the scan dialog has that).
- Changing the scan dialog, SANE, Clean up or any other dialog.
- Introducing a shared notebook-page helper; this change is local to
  `dialog/preferences.py`.

## Decisions

### Wrap both notebook pages in a scrolled window

In `__init__`, append a `Gtk.ScrolledWindow` as each notebook page and set
the existing box as its child, rather than appending the box directly. Use
`Gtk.PolicyType.NEVER` horizontally and `Gtk.PolicyType.AUTOMATIC`
vertically. Keep `valign=Gtk.Align.START` on the content boxes so surplus
viewport height stays below the last row, as the existing natural-height
requirement demands. The notebook keeps `set_vexpand(True)`.

Horizontal `NEVER` is a deliberate small deviation from the
`AUTOMATIC`/`AUTOMATIC` idiom used by the other dialogs: Preferences keeps
its natural width, so a long translated label widens the window instead of
producing a horizontal scrollbar inside a tab, and the user cannot narrow the
window past the content's minimum width.

Alternatives considered:

- **Wrap only the General options page** - fixes the growth, but leaves the
  two pages with different scroll behaviour and the notebook's natural
  height driven by the smaller Scan options page (~265 px), which makes the
  default window too short. Both pages get the same treatment.
- **Bound only the tool list** (a scrolled window inside the
  **Manage user-defined tools** frame) - fixes tool growth but leaves the
  general page at 574 px, so the window still needs ~695 px and still does
  not fit comfortably on a 768 px screen.
- **Move the tool list to a third tab** - the notebook takes the height of
  its tallest page, so this caps the window at ~695 px for a moderate tool
  count and gives tool management room to grow. It does not fix short
  screens, still grows with ~13+ tools, adds a tab label that must be
  translated, and hides the tool list from `_apply_callback`'s "The following
  user-defined tools could not be found" error when another tab is current,
  which would then also need a tab-switch on validation failure. Deferring
  this keeps the change to one user-visible behaviour.
- **Expander or two-column layout** - no precedent here; expanders have
  height-restoration requirements in `dialog-layout`, and a grid would need
  new focus-traversal and translation-width work.

### Bound the height with a default window size

Call `set_default_size(-1, 600)` in `__init__` before `self.present()`.
`-1` keeps the natural width (the prototype gave 399 px), and 600 px leaves
room for the title bar and a desktop panel on a 768 px display while giving
the general page a 479 px viewport. The user can still resize the window;
GTK4 default sizes are overrides of the natural size, so the existing tall
window test that calls `set_default_size(500, 1000)` continues to work.

Alternatives considered:

- **A `set_min_content_height()` on each scrolled window** (as in
  `tesseractparams.py`) - also bounds the natural height, but couples the
  window size to each page's minimum-content setting and adds a second knob
  on top of the notebook's `vexpand`.
- **Persisting the Preferences size** like the scan dialog - larger scope
  (configuration, quit-time recording, tests) and not needed to satisfy the
  bounded-height requirement.

### Keep the tool list on the General options page

`_apply_callback` validates tool executables before hiding the dialog and
shows an error listing invalid commands. Keeping the frame on the same page
means the failing rows are reachable when the error appears, and no new
msgids are introduced. `_clicked_add_udt`, `_add_user_defined_tool_entry`
and the validation loop keep working on `_vboxt` unchanged; GTK scrolls a
newly focused entry into view because the frame now sits inside a scrolled
page.

### Test both structure and real allocation

- Fast structural assertions: each notebook page is a
  `Gtk.ScrolledWindow` with the intended policies, its child box is
  top-aligned and not vertically expanding, and `get_default_size()` returns
  a bounded height (-1 width, 600 height).
- Integration layout tests under Xvfb: present the dialog on each page in a
  short window and assert `vadjustment.get_upper() >
  vadjustment.get_page_size()`; repeat with ten configured tools and assert
  the window height is unchanged; assert a row near the bottom (the tool
  frame) can be brought into view.
- Update `_preferences_general_page()` in `test_preferences_dialog.py` to
  return the scrolled window's child box, so the two existing
  natural-height tests keep their meaning.
- Keep `README.md` and `changelog.md` in the same change, as for the earlier
  dialog-layout work.

## Risks / Trade-offs

- **Scrolling hides the tool list below the fold** -> the content order and
  the tab are unchanged; the reachability scenarios cover it and the docs
  state that Preferences pages scroll.
- **`get_nth_page()` now returns a `Gtk.ScrolledWindow`** -> only
  `test_preferences_dialog.py` reads the Preferences notebook pages; update
  its helper in the same task as the wrapper.
- **Forgetting the default size collapses the dialog to ~167 px** -> the
  bounded-height scenario asserts `get_default_size()`, and a real-layout
  test asserts a usable window height.
- **Long translated labels cause a horizontal scrollbar or clipping** ->
  horizontal `NEVER` plus natural width; verify with the widest existing
  row ("Warn if available space less than (Mb)") at the default width.
- **Keyboard focus into a scrolled page** -> GTK scrolls the focused child
  into view; no custom key controller exists in this dialog, so verify the
  **Add** button is reachable by focus in the integration test rather than
  adding focus handling.
- **`set_default_size` could override a user-resized window on reopen** ->
  Preferences never persisted its size, so there is no saved value to
  conflict with; GTK4 default sizes apply only until the window is first
  resized.

## Migration Plan

None. There is no settings, data, file-format or translation change; the
change is confined to widget construction, tests and docs. Rolling back
means reverting the code, tests and documentation together.
