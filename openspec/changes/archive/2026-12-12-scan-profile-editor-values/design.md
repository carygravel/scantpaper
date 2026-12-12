# Design

## Context

`_build_profile_table()` in `src/scantpaper/dialog/scan.py` currently builds two
`Gtk.Frame`s (**Backend options**, **Frontend options**), each holding a
`Gtk.ListBox`. Each row is an `HBox` containing a `Gtk.Label` and an icon-only
remove button, so the button follows the label immediately and the buttons do
not line up across rows. Backend rows show `d_sane(opt.title)`; frontend rows
show the raw key from `profile.frontend` (`paper`, `num_pages`).

The data needed for a value column is already present. `Profile.backend` is a
list of `(name, value)` pairs and `Options.by_name(name)` returns the
`Option(title, type, unit, constraint, desc)` descriptor. `Profile.frontend` is
a dict whose keys are in practice `paper` (a str or `None`) and `num_pages` (an
int, where `0` means scan all pages). Numeric formatting helpers
(`format_number_precise()`, `format_number()`) and driver-string translation
(`d_sane()`) already exist. The unit label mapping lives in `Scan._unit_text()`,
but `_build_profile_table()` is a module-level function, so the mapping must
become module-level.

`Gtk.SizeGroup` does not exist in GTK4, so aligning a value column cannot be
done by grouping label widths. The project already aligns columns with
`Gtk.Grid` in `MultipleMessage`, using `DIALOG_ROW_SPACING` for column and row
spacing.

## Goals / Non-Goals

**Goals:**

- Show each option's stored value in the editor, without changing how a profile
  is saved, stored or applied.
- Keep the editor readable when values are long and when a profile references
  an option the current device no longer offers.
- Make the row layout a stable name/value/remove table that keeps the existing
  per-row remove affordance and its accessible tooltip.

**Non-Goals:**

- Editing a value from the profile editor. That needs per-type editors,
  constraint validation, and a decision about when an edit applies to the
  stored profile, and belongs in a later change.
- Sorting, filtering or selecting rows.
- Changing the profile selector, Save, Delete or the profile apply path.
- Adding a header row, unless the lists grow enough to need it later.

## Decisions

### Use a `Gtk.Grid` per frame, not a `Gtk.ColumnView`

Each frame contains a `Gtk.Grid` with three columns: option title, value,
remove control. Keep the two frames so backend settings stay separate from
scantpaper's own frontend settings and the frame labels continue to act as
group headings.

Alternatives considered:

- **`Gtk.ColumnView` / `SimpleList`**: adds a model, selection, factories and a
  custom cell for the per-row remove button, for a read-only list that has no
  sorting or selection need. It is more code and more test surface.
- **`Gtk.ListBox` with a value label**: the value column still cannot align
  across rows without a Grid or manual widths, because GTK4 has no
  `Gtk.SizeGroup`.
- **A single Grid for both sections**: removes the visual grouping the frames
  provide, with no benefit for a short list.

### Align with a value column that expands

For each row, attach the title at column 0, the value at column 1 and the
remove button at column 2. Set `xalign=0` on both labels, `hexpand=True` on the
value label so it absorbs the surplus width, and `halign=END, valign=CENTER` on
the remove button. Use `DIALOG_ROW_SPACING` for both column and row spacing.
Set `valign=START` on the grid and keep the frames at their natural height, so
surplus dialog height appears below the last row rather than being spread
between rows.

The title column sizes to the longest title in its frame and the value column
occupies the remaining width, so titles, values and remove buttons line up
without hard-coded widths.

### Format values through small type-directed helpers

Add module-level helpers next to `_build_profile_table()`:

- `_format_number_value(value)` returns the locale-formatted number: an
  integral value is rendered without a decimal part, a fractional value uses
  `format_number_precise()` so the driver's precision survives. This satisfies
  both the whole-number rule in `scan-option-values` and the precision rule.
- `_format_backend_value(opt, value)` branches on `opt.type`:
  - `TYPE_BOOL`: **On** / **Off**.
  - `TYPE_BUTTON`: empty string, because a button is an action with no stored
    value; do not print `None`.
  - `TYPE_INT` / `TYPE_FIXED`: `_format_number_value()`, then append the unit
    label when `_unit_label(opt.unit)` returns one.
  - a list or tuple value: join the formatted items with `", "`.
  - otherwise: `d_sane(str(value))`, so enumerated driver strings are
    translated.
  - a `None` value for a non-button option: empty string, mirroring the
    message dialog's empty-cell rule.
- `_format_frontend_value(name, value)` handles the named values: `paper` is
  **Manual** when the value is `None` and the paper name otherwise;
  `num_pages` is **Scan all pages** when the value is `0` and the integer
  otherwise; any other value falls back to `str(value)`.
- `_frontend_label(name)` maps `paper` to **Paper size** and `num_pages` to
  **Number of pages**, and otherwise humanizes the key (replace underscores
  with spaces, capitalise) so a legacy or unknown key never displays as a raw
  identifier.

Move the unit mapping out of `Scan._unit_text()` into a module-level
`_unit_label(unit)` and have the method delegate to it, so the editor reuses
one mapping instead of duplicating the unit strings.

### Fall back safely when the option descriptor is gone

A saved profile can outlive a device or driver. `options.by_name(name)` then
returns `None`, and the current code dereferences `opt.title`, so the editor
fails to open. When `opt` is `None`, use the stored name as the title and
`d_sane(str(value))` for the value. This keeps
the row visible and removable and turns a latent crash into normal behavior.
The title also falls back to `opt.name` when the driver reports an empty
title, matching the scan dialog's label choice.

### Long values ellipsize with a tooltip

Give the value label `ellipsize=Pango.EllipsizeMode.END`, a bounded
`max_width_chars`, and a tooltip with the full value. This keeps columns tidy
and stops one long string option from widening the dialog. Wrapping was the
alternative, but it makes rows uneven and harder to scan; the tooltip keeps the
full value reachable. The value label is not selectable, so it cannot be
confused with an editable field.

### Keep the read-only contract and the existing remove flow

Values are `Gtk.Label`s, never entries, spin buttons, combo boxes or switches.
Each row keeps the existing `icon_button("edit-delete-symbolic", ...)` and its
accessible label. Removal keeps the current pattern: unparent both frames and
rebuild the table from the mutated `Profile`, which keeps one code path for
backend and frontend removal.

## Risks / Trade-offs

- Untyped `object` values -> branch defensively and add a fallback to `str`, so
  an unexpected type renders rather than raising.
- Numeric locale and precision -> reuse `format_number_precise()` and the
  locale helpers; add a comma-locale test and a whole-value test.
- Long values -> ellipsize plus tooltip; cover the bounded width in a test.
- Options missing from the device -> fallback row; add a regression test that
  opens the editor with an unknown backend option.
- Existing tests inspect `ListBox` rows -> update the three affected test files
  to walk grid cells, and add focused formatter tests so the 99% coverage gate
  stays satisfied.
- New translatable strings -> add them through the normal `.pot`/`.po` fuzzy
  workflow; no translation ships unreviewed.
- Dropping `expand=True` on the frames changes how surplus height is used ->
  verify against the `dialog-layout` natural-height expectations and keep the
  rows top-aligned.

## Migration Plan

No stored-data migration. Existing profiles gain visible values as soon as the
editor opens; the config format and apply path are unchanged. Rolling back is a
UI-only revert with no data consequences.
