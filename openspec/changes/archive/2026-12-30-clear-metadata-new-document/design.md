# Design

## Context

See `proposal.md` for motivation and `specs/metadata-reset/spec.md` for the
behaviour contract.

The metadata defaults live in the settings dictionary under `title`,
`author`, `subject`, `keywords`, and `datetime offset`. They are copied into
the Save and Email dialogs from `FileMenuMixins.save_dialog` and
`ToolsMenuMixins.email`. The dialogs are long-lived instances reused after
being hidden, so clearing only the settings dictionary would leave stale
values in an existing dialog.

The suggestion history is stored separately under the four
`*-suggestions` keys and is read by `EntryCompletion`. It must not be touched
by this feature.

Page removal is asynchronous. `File -> New` sends `delete_all_pages` through
the session store, while Delete and Cut go through `delete_selection_extra`.
Both support a `finished_callback` that runs after the frontend page list has
been updated.

## Goals / Non-Goals

**Goals:**

- Add one persisted boolean preference, off by default.
- Reset the five metadata defaults when File -> New is used or a page-removal
  action empties the page list while the preference is enabled.
- Keep any existing Save or Email dialog consistent with the cleared values.
- Leave suggestion lists, saved documents, and undo history untouched.

**Non-Goals:**

- Adding a manual clear command or per-field clearing controls.
- Clearing metadata on import, session open, crash restore, scanning, or
  undo/redo.
- Changing how metadata values enter the suggestion lists on save.

## Decisions

### Store the preference as a boolean setting

Add `clear-metadata-on-new-document` with default `False` to `DEFAULTS` in
`src/scantpaper/config.py`. Existing config files receive the default through
`add_defaults`, and the existing boolean coercion and persistence paths apply
without special handling.

Alternative considered: a three-way enum matching the original issue's
proposal. The clarified requirement is a single on/off switch covering both
File -> New and emptying the page list, so a boolean is simpler and matches
the request.

### Put metadata reset in one shared helper

Add a small helper in `config.py` (next to
`update_config_from_imported_metadata`) that resets `title`, `author`,
`subject`, and `keywords` to their empty defaults and sets `datetime offset`
to `timedelta(0)`. Both window mixins call it only when the preference is
enabled. Keeping the key list in one place avoids drift if metadata keys
change later.

Alternative considered: clearing inline in each action handler. That would
duplicate the field list and date reset logic across File and Edit paths.

### Trigger on explicit actions, after page removal completes

- `FileMenuMixins.new_`: after the unsaved-changes guard passes, clear
  immediately when the page list is already empty; otherwise pass a
  `finished_callback` to `delete_all_pages` and clear when the list is empty.
- `EditMenuMixins.delete_selection` and `cut_selection`: pass a
  `finished_callback` that clears when the action removed the last page.
- No generic page-list observer is used. Undo/redo, import, scan, and session
  restore can all change the page list and must not trigger a reset.

The existing empty-document no-op for File -> New remains: it still sends no
delete request and creates no undo step. Clearing metadata on that explicit
action changes only stored settings.

### Refresh existing Save and Email dialogs

Add a `clear_metadata()` method to `Save` in `src/scantpaper/dialog/save.py`.
It empties the four text fields without adding them to suggestion history and
activates the **Now** date choice so the dialog returns today/now. The shared
window helper calls it on any existing `_windowi` and `_windowe` instances
after resetting the settings dictionary.

Alternative considered: destroying and recreating the dialogs. That would
lose other dialog state such as page range and output options, and is more
disruptive than refreshing the metadata widgets.

### Preference UI placement

Add the checkbox to `_add_general_options1` in
`src/scantpaper/dialog/preferences.py` with a tooltip naming the fields that
are cleared. The apply callback writes the checked state into the copied
settings dictionary, and the existing `changed-preferences` handler replaces
the window's settings with that copy.

## Risks / Trade-offs

- **Existing suggestion history can still show old values.** → This is
  intentional: autocomplete history is a separate feature. The preference
  label and tooltip explicitly say metadata is cleared, and the spec keeps
  suggestion lists unchanged.
- **Clearing during a cut can discard defaults even if the user pastes the
  page back.** → Cutting the last page does empty the document, so treating it
  as the end of the document is consistent with the setting. Undoing the
  deletion does not restore metadata.
- **Cleared values are persisted only when the configuration is written on
  normal exit.** → This matches how all other settings and saved metadata are
  persisted today; no separate write path is introduced.
- **A hidden Save dialog is reused.** → Refreshing existing dialog instances
  in `clear_metadata()` prevents stale values from reappearing when the
  dialog is presented again.

## Migration Plan

No migration is required. Older configurations load with the new preference
set to `False`, preserving current behaviour. Users can enable it in
Edit -> Preferences at any time.
