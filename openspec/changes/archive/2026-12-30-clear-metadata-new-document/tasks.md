# Tasks

## 1. Configuration and metadata reset helper

- [x] 1.1 Add the `clear-metadata-on-new-document` boolean setting with default
  `False` to `DEFAULTS` in `src/scantpaper/config.py`; add tests in
  `src/scantpaper/tests/test_config.py` confirming old configs receive `False`
  and the value round-trips, verified with
  `pytest src/scantpaper/tests/test_config.py`.
- [x] 1.2 Add a `reset_document_metadata` helper in `src/scantpaper/config.py`
  that clears `title`, `author`, `subject`, and `keywords` and resets
  `datetime offset` to zero while leaving all `*-suggestions` keys untouched;
  add unit tests covering every affected and unaffected key, verified with
  `pytest src/scantpaper/tests/test_config.py`.

## 2. Preferences checkbox and documentation

- [x] 2.1 Add the **Clear metadata when starting a new document** checkbox to
  the General options page in `src/scantpaper/dialog/preferences.py`, initialise
  it from the setting, include a tooltip naming the cleared fields, and write
  it back in the apply callback; add tests covering the default-off state,
  enabling and disabling, and emission through `changed-preferences`, verified
  with the preferences test module.
- [x] 2.2 Mark the new UI strings with `_()`, regenerate the translation
  template with `PYTHONPATH=src python3 dev/generate_pot.py`, and confirm
  `PYTHONPATH=src python3 dev/check_po.py` reports no new source advisories.
- [x] 2.3 Document the new preference and when it clears metadata in
  `README.md`, and verify the Markdown line wrapping and rendered instructions
  match the implemented UI labels.

## 3. Save dialog metadata clearing

- [x] 3.1 Add a `clear_metadata()` method to `Save` in
  `src/scantpaper/dialog/save.py` that empties the four text fields without
  adding empty values to suggestion history and activates the **Now** date
  choice; add tests verifying cleared fields, today/now date selection, and
  unchanged suggestion lists, verified with
  `pytest src/scantpaper/tests/test_dialog_save.py`.

## 4. Window triggers for new document and empty page list

- [x] 4.1 Add a shared window helper that checks the preference, calls
  `reset_document_metadata`, and refreshes any existing Save or Email dialog
  via `clear_metadata()`; add tests for the enabled and disabled cases and for
  an existing hidden dialog, verified with the window mixin test modules.
- [x] 4.2 Wire `FileMenuMixins.new_` to clear metadata when enabled after the
  unsaved-changes guard, including on an already-empty page list, and to clear
  from the `delete_all_pages` completion callback only when the list is empty;
  add tests for confirmed New, cancelled New, empty New, and disabled
  preference, verified with
  `pytest src/scantpaper/tests/test_file_menu_mixins.py`.
- [x] 4.3 Wire `EditMenuMixins.delete_selection` and `cut_selection` to clear
  metadata through their completion callbacks only when the action removed
  the last page; add tests for deleting the last page, cutting the last page,
  partial deletion, disabled preference, and undo not restoring metadata,
  verified with `pytest src/scantpaper/tests/test_edit_menu_mixins.py`.

## 5. Integration checks

- [x] 5.1 Add a workflow test that saves metadata, deletes the last page with
  the preference enabled, confirms the next Save dialog starts empty with
  today's date while suggestion lists remain populated, and verifies the saved
  file metadata is unchanged; run it with `pytest`.
- [x] 5.2 Run the complete quality gates: `pytest`, `ruff check .`,
  `ruff format --check .`, `ty check .`, and
  `openspec validate --changes --strict --no-interactive`, confirming all pass.

## Workflow follow-up

- Archive the change in the commit that ticks the last task.
