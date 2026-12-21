# Tasks

## 1. Quick wins: hOCR version, stale comments, dead constants

- [x] 1.1 Make `Canvas` hOCR output use `VERSION` from `scantpaper.const` in
  its `ocr-system` metadata instead of the literal Perl placeholder; verify
  with a test asserting the resolved version is present and the placeholder is
  absent, plus `pytest src/scantpaper/tests/test_7_canvas.py`.
- [x] 1.2 Update existing hOCR tests that hard-code the old header to derive
  expectations from `VERSION`; verify with
  `pytest src/scantpaper/tests/test_7_canvas.py
  src/scantpaper/tests/test_1601_import_djvu.py`.
- [x] 1.3 Remove stale source-line-number comments and docstrings from test
  files (including `test_7_canvas.py`, `test_06_crop_dialog.py`,
  `test_0610_dialog_scan_sane.py`, `test_0821_frontend_image_sane.py`) and
  verify no `line N` coverage references remain with a repository search and
  `pytest -m "not slow"`.
- [x] 1.4 Confirm and delete unused constants in `const.py`, `canvas.py`,
  `document.py` and `dialog/scan.py` after a repository-wide reference check,
  removing now-unused imports; verify `ruff check .`, `ty check .` and the
  full `pytest` suite pass.

## 2. Legacy test naming and consolidation

- [x] 2.1 Rename the 41 numbered test files and 29 numeric `test_N` functions
  to descriptive names with `git mv`/mechanical edits, leaving bodies
  unchanged; verify collected test count and names with `pytest --collect-only
  -q` before and after.
- [x] 2.2 Consolidate overlapping legacy/newer test modules where they cover
  the same module (`test_052_dialog_save.py`/`test_dialog_save.py`,
  `test_053_dialog_multiplemessage.py`/`test_05_dialog.py`,
  `test_101_document.py`/`test_document.py`/`test_basedocument.py`,
  `test_1111_save_pdf.py`/`test_savethread.py`, and scan-dialog modules),
  preserving every scenario and assertion; verify the renamed/merged suite
  with `pytest` and `python3 dev/check_test_coverage.py`.
- [x] 2.3 Replace gscan2pdf bug-number and script-name references in test
  docstrings with self-contained descriptions; verify the affected tests still
  pass and `ruff format --check .` is clean.

## 3. Explicit ApplicationWindow mixin contract

- [x] 3.1 Introduce a shared base/contract declaring the attributes and shared
  helpers that `SessionMixins`, `FileMenuMixins`, `ScanMenuItemMixins`,
  `EditMenuMixins` and `ToolsMenuMixins` use from each other, without moving
  method bodies; verify `ty check .` reports no missing-attribute diagnostics
  and `pytest src/scantpaper/tests/test_app_window.py` passes.
- [x] 3.2 Migrate mixin tests to inherit from the explicit contract and remove
  duplicated ad-hoc attribute declarations from `MockWindow` fixtures; verify
  `pytest src/scantpaper/tests/test_session_mixins.py
  src/scantpaper/tests/test_file_menu_mixins.py
  src/scantpaper/tests/test_scan_menu_item_mixins.py
  src/scantpaper/tests/test_edit_menu_mixins.py
  src/scantpaper/tests/test_tool_menu_mixins.py`.
- [x] 3.3 Review the `BaseDocument`/`Document` boundary and merge only parts
  that are purely size-driven and behaviour-neutral; verify `pytest
  src/scantpaper/tests/test_basedocument.py
  src/scantpaper/tests/test_document.py` and coverage remain clean.

## 4. Legacy widget/module names

- [x] 4.1 Rename misleading GTK3-era widget/module names (such as
  `comboboxtext.py`/`ComboBoxText` and `simplelist.py`/`SimpleList`) to names
  describing their GTK4 implementation, updating imports and tests
  mechanically; verify `pytest`, `ruff check .`, `ty check .` and
  `python3 dev/check_test_coverage.py`.

## 5. Integration verification

- [x] 5.1 Run `pytest -m "not slow"`, `pytest -m slow`, `ruff check .`,
  `ruff format --check .`, `ty check .`, `python3 dev/check_test_coverage.py`
  and `openspec validate --changes --strict --no-interactive`, and verify all
  pass with no new uncovered or partially covered lines.

## Workflow follow-up

- Archive the change after the project's review requirements are satisfied.
- Verify the archived result with `openspec validate --archived
  --no-interactive`.
