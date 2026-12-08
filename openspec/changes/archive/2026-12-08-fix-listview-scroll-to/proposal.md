# Proposal

## Why

Selecting a page in the thumbnail panel raises a `TypeError` on GTK 4.12 and
newer, so the page image is never displayed and the rest of the selection
handler is skipped. The thumbnail panel is a headerless `Gtk.ListView`, but
`SimpleList.scroll_to_row()` calls `scroll_to()` with the `Gtk.ColumnView`
argument list; the two widgets have had different signatures since the method
was introduced in GTK 4.12. The regression arrived with the list migration
after 4.1.0 and is currently only on `main`, where it makes the core
page-selection path unusable on current distributions.

## What Changes

- `SimpleList.scroll_to_row()` chooses the `Gtk.ListView` or `Gtk.ColumnView`
  `scroll_to()` signature according to the widget that is actually rendering
  the rows.
- Runtime detection of `scroll_to()` stays in place, so GTK 4.6 and other
  toolkits before 4.12 continue to use the existing adjustment-based
  fallback.
- Add a regression test that presents a headerless `SimpleList` and scrolls a
  row into view, covering the path the existing tests missed.
- Add a changelog entry for 4.1.1.

## Capabilities

### New Capabilities

<!-- None: this restores an existing intent without adding a new area. -->

### Modified Capabilities

- `platform-compatibility`: add a requirement that row scrolling uses the
  acting list widget's own `scroll_to()` API and keeps the supported fallback
  on toolkits that lack it.

## Impact

- **Code:** `src/scantpaper/simplelist.py` (`scroll_to_row()` and the
  fallback docstring). `app_window.py` and `basedocument.py` need no change.
- **Tests:** `src/scantpaper/tests/test_simplelist.py` gains a regression
  test for the headerless list; the existing headed scroll test remains.
- **Documentation:** `changelog.md` gains a 4.1.1 entry. No README change is
  needed: the fix restores the documented selection behaviour.
- **Dependencies:** none. The change stays within the GTK 4.6 / PyGObject
  3.42 floor defined by `platform-compatibility`.
