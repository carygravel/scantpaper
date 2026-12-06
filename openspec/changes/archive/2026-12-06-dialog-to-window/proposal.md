# Proposal

## Why

Five deprecation warnings come from `Gtk.Dialog` and its methods.
`Gtk.Window` plus `Gtk.Box` exists at the GTK 4.6 floor and is the
supported replacement.

## What Changes

- Reimplement the `Dialog` base in `dialog/__init__.py` on
  `Gtk.Window` + `Gtk.Box`, keeping `get_content_area`, `add_button`,
  `response`, the action area, and the Escape/default-widget handling.
- Port `dialog/save.py`, `dialog/preferences.py`, and
  `dialog/importhocr.py` to the new base.
- Remove the dialog entries from `ALLOWED_DEPRECATIONS`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the application SHALL not use the deprecated
  dialog widget, and the warning allowlist SHALL drop those entries.

## Impact

- Shipped code: `dialog/__init__.py`, `dialog/save.py`,
  `dialog/preferences.py`, `dialog/importhocr.py`, and the other dialog
  subclasses.
- Tests: the dialog, save, scan, and preferences suites.
- Dependencies: none.
- User-visible behaviour: none intended.
