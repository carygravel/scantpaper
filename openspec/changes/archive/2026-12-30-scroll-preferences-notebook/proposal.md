# Proposal

## Why

The Preferences dialog opens at its full content height because both of its
notebook pages are bare `Gtk.Box`es, with no scrolled window around them.
With the default one user-defined tool, the General options page is 614 px
tall and the window opens at 415x735; each additional tool row adds 40 px
(5 tools -> 895 px, 10 tools -> 1095 px). The window therefore does not fit
on a 768 px screen and grows without bound with the number of configured
tools. Other notebook-based dialogs in the application already wrap their
pages in `Gtk.ScrolledWindow`, so Preferences is the outlier.

## What Changes

- Wrap both Preferences notebook pages in a `Gtk.ScrolledWindow`, so a page
  taller than the window scrolls and every row stays reachable, including the
  **Manage user-defined tools** frame and its **Add a user-defined tool**
  button.
- Give the Preferences dialog a bounded default height (600 px, with its
  natural width unchanged), so it fits smaller screens and the requested
  height no longer depends on the number of configured tools.
- Keep the two existing tabs, all labels, all settings and the apply-time
  user-defined-tool validation where they are. No new translatable strings.
- Update the Preferences dialog tests to unwrap the scrolled page, add
  short-window and many-tool layout coverage, and keep the existing natural
  row-height invariant.
- Document the scrolling behaviour in `README.md` and `changelog.md`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `dialog-layout`: extend "A short window still scrolls a notebook page"
  with Preferences scenarios, and add a requirement that the Preferences
  dialog opens at a bounded height that the user-defined tool list does not
  increase.

## Impact

- Code: `src/scantpaper/dialog/preferences.py` only; other dialogs are
  unchanged.
- Tests: `src/scantpaper/tests/test_preferences_dialog.py` plus a real-layout
  test under Xvfb; existing helpers that assume `get_nth_page(1)` is a
  `Gtk.Box` need to unwrap the scrolled window.
- Docs: `README.md` (the Dialogs description) and `changelog.md` (4.3.1
  unreleased), because the layout change is user-visible.
- No API, dependency, settings, data or translation changes.
