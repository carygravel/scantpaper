# Proposal

## Why

The Scan Document and Save windows are separate top-level windows that the
window manager places over the main window, covering the page that was just
scanned. Users need to see the document while adjusting scan or save options,
and GTK4 cannot reliably force separate windows to sit side by side.

## What Changes

- Open the Scan and Save interfaces in a resizable dock inside the main window,
  beside the document workspace, so they never overlap the page.
- Show the dock only while at least one workflow panel is open; when both Scan
  and Save are open, present them as switchable tabs in the same dock and let
  closing the last panel return its space to the document workspace.
- Extract the shared dialog content, action area, response and dismissal
  behaviour into an embeddable panel abstraction, keeping existing modal and
  utility dialogs as floating windows.
- Keep panel-created pickers and prompts (file choosers, date selector,
  password prompt, parameter dialogs) as floating transients parented to the
  main window.
- Preserve background-created scan panels without opening the dock, reuse an
  existing panel when its action is invoked again, and keep scan/save work and
  control state intact while panels are hidden.
- Replace the Scan window size persistence with persistence of the dock width,
  falling back to the previously saved scan window width when no dock width has
  been stored.
- Document the docked workflow in `README.md`.

## Capabilities

### New Capabilities

- `dialog-docking`: Arranges the Scan and Save workflow panels in a dock beside
  the document workspace, with tabs for simultaneous panels, resizing, and
  lifecycle rules that keep the page unobscured.

### Modified Capabilities

- `scan-dialog-size-persistence`: The saved size is now the width of the
  docked panel rather than a separate scan window height and width.

## Impact

Affected code: `src/scantpaper/dialog/__init__.py`, `scan.py`, `sane.py`,
`pagecontrols.py`, `save.py`, `app_window.py`, `app.ui`, the scan/save menu
mixins, `file_menu_mixins.py`, `window_contract.py`, `config.py`, `const.py`,
`README.md`, and their tests. No new runtime dependency is introduced.
