# Proposal

## Why

A full test run reports 275 deprecation warnings from 97 distinct call
sites. The volume hides real regressions, and the current assumption that
they must wait for jammy's end of life is wrong: the GTK 4.6 floor blocks
only 10 of the 275. Another 178 come from a single pikepdf property that
has nothing to do with GTK, and 75 more use legacy widgets whose
replacements already exist in GTK 4.6. Only the remaining 10 need a newer
toolkit or a new dependency.

This change removes the cheap, low-risk majority and installs a warning
budget that stops the count growing again. The 75 legacy-widget warnings
are a genuine migration project, so they are split into one follow-up
change per widget family.

## What Changes

- **Phase 1 — cheap, no floor change.**
  - Replace `pikepdf.Page.images` with `Page.get_images()` behind a
    runtime-availability helper, so pikepdf 10.9+ stops warning while
    older pikepdf keeps working. This removes 178 warnings (65%).
  - Sweep the mechanical GTK swaps: `Widget.show()`/`hide()` to
    `set_visible()`, `StyleContext` class methods to `Widget` CSS-class
    methods, `Widget.get_allocation()` to `get_width()`/`get_height()`,
    and `Widget.get_allocated_width()` to `get_width()`. This removes 8
    warnings and also cleans the 100+ `.show()`/`.hide()` sites the suite
    does not exercise.
- **Phase 2 — test isolation.** Fix the `g_value_get_int` GLib
  assertion. It is a PyGObject marshalling bug triggered by
  `Gtk.Editable::insert-text`, not a cross-module state leak: the date
  entry moves to `Gtk.EventControllerKey` plus
  `Gtk.EntryBuffer::inserted-text`.
- **Warning budget.** Add a test-suite gate that fails on a deprecation
  warning from shipped code outside a documented allowlist. The
  allowlist has two kinds of entry:
  - a floor-pinned API whose replacement is newer than the supported
    floor (10 entries), and
  - a deferred deprecation that names the follow-up change that removes
    it (the 75 legacy-widget warnings).

  A new deprecation that is neither fails the run.
- **Deferred migrations.** The legacy-widget work is split into five
  follow-up changes:
  `tree-view-to-list-view`, `combo-box-to-drop-down`,
  `dialog-to-window`, `entry-completion-popover`, and
  `cairo-render-to-snapshot`. As each lands, it removes its entries from
  the allowlist.
- **Floor unchanged.** Jammy (GTK 4.6, PyGObject 3.42) stays supported.
  The 10 floor-pinned warnings remain until the floor rises: six
  `Gtk.FileChooser` calls (`Gtk.FileDialog` is 4.10), `Calendar.select_day`
  (`set_date` is 4.20), `CssProvider.load_from_data`
  (`load_from_string` is 4.12), `Gdk.Texture.new_for_pixbuf` (replacement
  is libglycin, a new dependency), and `Gdk.cairo_set_source_pixbuf`
  (whose documented replacement uses the same deprecated texture
  constructor).

## Capabilities

### New Capabilities

None. The change is a compatibility and maintenance contract, which the
existing `platform-compatibility` capability already owns.

### Modified Capabilities

- `platform-compatibility`: add a requirement that the test suite reports
  no deprecation warning from shipped code outside a documented
  allowlist, where an entry is either floor-pinned or names the follow-up
  change that removes it; extend the runtime-availability rule from
  GTK/PyGObject to third-party libraries such as pikepdf, so a newer API
  is used only behind a working fallback and does not itself warn.

## Impact

- **Shipped code:** `savethread.py` (pikepdf images), `canvas.py`,
  `imageview.py`, `helpers.py`, `dialog/save.py`, `dialog/__init__.py`,
  `dialog/scan.py`, `layer.py`, `progress.py`, `session_mixins.py`,
  `tools_menu_mixins.py`, `file_menu_mixins.py`, `edit_menu_mixins.py`,
  `app_window.py`, `postprocess_controls.py`, `dialog/sane.py`,
  `dialog/pagecontrols.py`, `dialog/preferences.py`,
  `dialog/importhocr.py`, `scan_menu_item_mixins.py`.
- **Tests:** the sites that assert on the migrated calls, plus a new
  warning-budget check.
- **Dependencies:** none added. `pikepdf` gains a runtime-availability
  check rather than a raised minimum.
- **Toolkit floor:** unchanged at GTK 4.6 / PyGObject 3.42.
- **User-visible behaviour:** none intended.
- **Follow-ups:** five changes, named above, carry the legacy-widget
  migrations and the removal of their allowlist entries.
