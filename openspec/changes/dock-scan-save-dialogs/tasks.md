# Tasks

## 1. Embeddable dialog frame

- [ ] 1.1 Add unit tests for an embeddable dialog frame covering content
  area, action buttons, default response, `response` signal, Escape and close
  handling, then extract the frame from `Dialog` into it; verify with
  `pytest src/scantpaper/tests/test_dialog.py` and the new frame tests.
- [ ] 1.2 Make `Dialog` wrap the frame while preserving its window API and
  delegate methods/signals, then verify existing floating dialogs with
  `pytest src/scantpaper/tests/test_dialog.py
  src/scantpaper/tests/test_preferences_dialog.py
  src/scantpaper/tests/test_dialog_save.py` and `ruff check .`/`ty check .`.

## 2. Dockable workflow panels

- [ ] 2.1 Add unit tests with a fake host for a `DialogPanel` base (title,
  content/action helpers, present/hide/destroy notifications and Escaped
  dismissal), then implement the host interface and panel base; verify the
  new tests pass with `pytest` and the module is clean under `ruff`/`ty`.
- [ ] 2.2 Convert `Save` from `Dialog` to `DialogPanel`, update
  `save_dialog` construction and all save-option access in
  `file_menu_mixins.py`, and update `test_dialog_save.py` and
  `test_file_menu_mixins.py` for panel presentation/hiding; verify the
  targeted tests pass.
- [ ] 2.3 Convert `PageControls`, `Scan` and `SaneScanDialog` from `Dialog`
  to `DialogPanel`, update `scan_menu_item_mixins.py` and update the scan
  dialog/mixin tests for panel creation, reuse, hidden creation, hide and
  destroy; verify with `pytest src/scantpaper/tests/test_dialog_scan.py
  src/scantpaper/tests/test_dialog_scan_sane.py
  src/scantpaper/tests/test_scan_menu_item_mixins.py`.
- [ ] 2.4 Parent panel-owned prompts to the main window through the host
  (`transient_for` for file choosers, date selector, password prompt and
  parameter dialogs), add focused tests for each path, and verify the
  affected save/scan/file-menu tests pass.
- [ ] 2.5 Add lifecycle tests for a panel hidden or destroyed while scan or
  save work is pending, including SANE watchdog/thread cleanup, then fix any
  host-detach or callback gaps; verify the async scan and save tests pass.

## 3. Main window dock

- [ ] 3.1 Add tests and a dock container using a notebook with one page per
  panel and a close control in each tab label; verify tab switching, tab
  close and empty-dock behavior through the dock widget tests.
- [ ] 3.2 Add the outer horizontal paned around the existing thumbnail/page
  split and dock, attach the dock only when a panel is open, and return its
  space on close; verify with new main-window layout tests and
  `pytest src/scantpaper/tests/test_app_window.py`.
- [ ] 3.3 Wire the Scan and Save actions to the dock controller so an action
  presents or activates the existing panel, simultaneous panels appear as
  tabs, and hidden background scan creation leaves the dock closed; add tests
  for each case and verify they pass.
- [ ] 3.4 Add divider bounds for the dock so neither the document workspace
  nor the visible panel can collapse, and add tests for resizing and extreme
  divider positions; verify the dock layout tests pass.
- [ ] 3.5 Document the docked Scan/Save workflow in `README.md`, regenerate
  translation strings if any new user-visible text is introduced, and verify
  with `pytest src/scantpaper/tests/test_markdown_line_length.py
  src/scantpaper/tests/test_po_files.py`.

## 4. Dock width persistence

- [ ] 4.1 Add a `dock panel width` configuration default and fallback to the
  legacy `scan_window_width` when unset, removing `scan_window_height` reads
  and writes; update `test_config.py` and verify with targeted tests.
- [ ] 4.2 Record the dock width when the last panel closes and persist the
  live width when quitting with the dock open, while a never-shown background
  scan panel leaves the saved width untouched; update `file_menu_mixins` and
  scan tests and verify they pass.
- [ ] 4.3 Add a restart-level or window-state test proving a resized dock is
  restored on the next launch and seeded once from a legacy scan width; verify
  with `pytest src/scantpaper/tests/test_window_state.py` and the new tests.

## 5. Integration verification

- [ ] 5.1 Run the full `pytest` suite including coverage and
  `python3 dev/check_test_coverage.py`, and resolve any failures or coverage
  gates without adding suppressions.
- [ ] 5.2 Run `ruff format --check .`, `ruff check .`, `ty check .` and
  `python3 dev/check_explicit_any.py`, keeping the explicit-`Any` baseline
  unchanged or lower.
- [ ] 5.3 Run `openspec validate --changes --strict --no-interactive` and
  the OpenSpec spec test `pytest
  src/scantpaper/tests/test_openspec_specs.py`.

## Workflow follow-up

- Archive the change after review and after the last task is ticked.
- After archiving, run all required OpenSpec gates:
  `openspec validate --specs --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `python3 dev/check_change_archive.py` and
  `python3 dev/check_generated_instructions.py`.
