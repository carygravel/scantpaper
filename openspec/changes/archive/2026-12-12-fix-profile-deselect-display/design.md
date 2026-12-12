# Design

## Context

See `proposal.md` for motivation.

The profile selector uses the project's `ComboBoxText`, a `Gtk.DropDown`
wrapper introduced by `4e127408` because `Gtk.ComboBoxText` is deprecated
since GTK 4.10 and `platform-compatibility` forbids it. `Gtk.DropDown` cannot
show "no selection" while its model is non-empty: setting `selected` to
`Gtk.INVALID_LIST_POSITION` is ignored, so the wrapper tracks `-1` internally
but the old row stays visible.

Two paths clear the active profile today:

- `_post_set_option_hook()` sets `profile = None` when the user changes an
  option (`uuid is None`).
- `_initialise_options()` sets `_profile = None` silently when options
  reload, deliberately without emitting `changed-profile` so the saved
  default profile is not lost.

The first path calls `set_active_by_text(None)`, which is a no-op. The second
path never updates the selector at all. Both leave the old profile name on
screen while `dialog.profile` is `None`.

## Goals / Non-Goals

**Goals:**

- Make the selector show the active profile or a truthful no-profile state.
- Clear the selector when an option change or reload clears the profile.
- Allow the cleared profile to be selected again immediately.
- Keep the saved default profile unchanged on a silent option reload.
- Keep using `Gtk.DropDown`; add no deprecated GTK calls.

**Non-Goals:**

- Changing profile storage, serialization, or the profile editor.
- Changing how scanner options are applied or converged.
- Changing selection semantics for combo boxes that have no placeholder.

## Decisions

### Give the wrapper an optional placeholder row

Extend `ComboBoxText` with an optional placeholder text that is always the
first row, and use it for the profile selector with `_("No profile")`.

- `set_active(-1)` selects the placeholder row when one exists, and continues
  to track `-1` internally.
- `set_active_by_text(None)` delegates to `set_active(-1)`.
- `get_active()` returns `-1` and `get_active_text()` returns `None` while
  the placeholder row is selected, preserving the existing "no selection"
  contract.
- `append_text()` and `insert_text()` keep profiles after the placeholder;
  `prepend_text()` inserts after it so the placeholder stays first.

Alternatives rejected:

- Revert the selector to `Gtk.ComboBoxText`. It supports a blank selection,
  but it is deprecated and violates both the migration goal and the existing
  `platform-compatibility` requirement.
- Swap in an empty model while clearing. It duplicates bookkeeping, loses
  the rows on every clear, and is more fragile around signals.

### Keep the profile property as the single source of truth

`Scan.profile` and `set_profile()` keep their current meaning. The no-profile
row is a display state: selecting it maps to `None` through the existing
`_do_profile_changed()` handler, which already reads `get_active_text()`.

This means no new profile state is introduced and the settings layer is
unaffected.

### Synchronise the selector on a silent reload

`_initialise_options()` already sets `_profile = None` without emitting
`changed-profile`. After that assignment, call `combobsp.set_active(-1)` so
the visible row becomes the placeholder.

The `changed` handler runs in response, calls `self.profile = None`, and the
property setter returns early because `_profile` is already `None`. No
`changed-profile` signal is emitted, so `settings["default profile"]` keeps
its stored value, exactly as today.

Alternative rejected: emit `changed-profile` during the reload. That would
overwrite the saved default profile with `None` every time the device
reloads its options.

### Let removal fall back to the placeholder

`remove_item_by_text()` already calls `set_active(-1)` when the removed row
was active. With a placeholder, that call now visibly selects "No profile"
and the changed handler clears the profile. When the placeholder itself is
active, the Delete button passes `None` to `remove_profile()`, which is
already a no-op.

## Risks / Trade-offs

- **Selector row counts change.** The placeholder adds one row, so
  `get_num_rows()` assertions and any code that equates rows with profiles
  must account for it. → Audit every `combobsp.get_num_rows()` use and update
  the affected tests.
- **New translatable string.** `_("No profile")` enters the catalogs. →
  Regenerate the template and run the catalog checks; seed fuzzy translations
  only when a translation is supplied.
- **Signal recursion while synchronising.** Selecting the placeholder emits
  `changed`, which sets `profile = None` again. → Rely on the setter's
  early-return when the value is unchanged, and add a test for both the
  manual-change and reload paths.
- **Insertion order.** A naive `prepend_text()` could move the placeholder
  away from row 0. → Keep the placeholder first and cover it in the wrapper
  tests.
- **Lightweight test doubles.** Some tests construct `Scan` with mocked
  widgets; a direct `combobsp.set_active()` in `_initialise_options()` must
  not require a real selector in those tests. → Update the doubles or guard
  the call where the selector is absent.

## Migration Plan

1. Extend `ComboBoxText` with placeholder support and tests.
2. Construct the profile selector with the placeholder and update clearing
   and removal paths.
3. Synchronise the selector in `_initialise_options()`.
4. Update existing row-count assertions and add regression tests for the
   visible selection.
5. Regenerate the translation template and run the full quality gates.

No data migration or rollback step is needed: the configuration format and
the stored default profile are unchanged.
