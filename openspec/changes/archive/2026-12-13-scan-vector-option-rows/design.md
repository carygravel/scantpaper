# Design

## Context

See `proposal.md` for motivation. Three current facts shape the design:

- python-sane exposes an array option's first element only, and
  `SaneDev_set_option()` fills one word of a buffer sized for the whole
  vector. Issue python-pillow/Sane#69 has tracked this since 2021; the
  binding cannot be fixed from scantpaper.
- SANE defines `size` as bytes: a vector's element count is
  `size / sizeof(SANE_Word)` for integer and fixed-point options, while a
  string's `size` is its maximum length and a boolean's is one word.
- `dialog/scan.py` already refreshes widgets in place through
  `_update_option()` and `_update_single_option()`; only the size heuristic
  stops it from running for every real descriptor.

## Goals / Non-Goals

**Goals:**

- Present vector options honestly and safely, with one presentation shape
  for every constraint type.
- Make one predicate the source of truth for "is this a vector?" in widget
  construction, reload refresh and profile application.
- Keep the existing in-place reload path and its signal-blocking so a
  refresh cannot echo a set request back to the driver.

**Non-Goals:**

- Reading, editing, persisting or displaying the individual values of a
  vector.
- Fixing python-sane, changing the dependency, or calling libsane through a
  private handle.
- Rebuilding the option page when options are added, removed or change
  type; that existing limitation is unchanged.
- Changing the profile editor, which already renders a stored list as
  comma-separated values.

## Decisions

### One predicate on `Option`

Add `num_values` and `is_vector` to `Option` in `scanner/options.py`.
`num_values` returns `max(1, size // enums.SANE_WORD_SIZE)` for
`TYPE_INT` and `TYPE_FIXED`, and 1 otherwise; `is_vector` is
`num_values > 1`. `SANE_WORD_SIZE` is already re-exported by
`frontend.enums`, so no new dependency is needed.

Alternatives: keep checking the runtime value for a list, which python-sane
never returns; or check `size > 1`, which misclassifies every string and
every boolean. Both are the bugs this change removes.

### Detect and render vectors before fetching a value

`_initialise_option()` currently reads the value first, then checks for a
list. The vector branch must run before the read: reading a vector
allocates a buffer of the full descriptor size and, when the option is
inactive, raises only after the allocation. Building the row from the
descriptor also makes the row work for inactive vectors, which have no
value.

The row reuses the normal title label, then adds a plain `Gtk.Label`
holding the counted value text. The row's `hbox` is insensitive, and the
driver description is set as the tooltip on the `hbox` so the whole row
exposes it. No unit label is appended: a unit describes one element, not
the count. The label is stored in `option_widgets` with `signal = None` so
the shared update helpers can skip it without an attribute error.

Alternative: a disabled `Gtk.Entry`. It looks editable under some themes,
and a label better expresses that there is no control.

### Count label through `ngettext`

The value text is
`ngettext("%(count)d value", "%(count)d values", count) % {"count": count}`.
Although a vector always has at least two values under this predicate, a
counted string must still go through `ngettext`, and some languages select
a non-default plural form for larger numbers. The helper stays private to
`dialog/sane.py`.

### Refresh vectors in place on reload

`_update_option()` replaces the `opt.size < 2` test with the predicate:

- a vector option updates its count label and stays insensitive;
- a scalar option calls `_update_single_option()`, which already handles
  switch, spin button, combo box and entry values, constraints and
  sensitivity;
- a descriptor that changes classification is logged as an error and left
  alone, because replacing a widget in place is not supported and is not
  expected within one device session.

`_update_option()` keeps blocking `widget.signal` during the update, and
the existing setters only change widget state, so a refresh does not emit
`set_option`.

### Skip vectors before coercion and guard the setter

`_set_option_profile()` must skip a vector before `_coerce_option_value()`,
because coercing a list to `int` or `float` raises. The skip logs a
warning and continues the iterator, exactly like the inactive-option path,
so the rest of the profile still applies. `SaneScanDialog.set_option()`
also returns early for a vector, protecting any future direct caller and
avoiding `_clamp_option_value()` comparing a list to a number.

The value is not retained: `_complete_profile_setting()` prunes vector
entries from `current_scan_options` once the apply finishes, on both the
normal and the aborted completion paths. Pruning there, rather than inside
the loop, avoids mutating a profile that `_add_current_scan_options()` may
also be iterating. The next config save therefore drops a stale vector from
the saved defaults.

### Tests against real descriptors

The hand-written fixture in `test_06098_dialog_scan.py` uses `size=1` for
every option; change those sizes to the real test-backend values (four for
booleans, integers and fixed-point; the actual string lengths; 24 for the
array options). Replace `test_multiple_values_option`, which fakes a list
value, with descriptor-sized vector cases and assert that the stored
widget is a label and that no editable widget exists.

Add a small unit test over `Options(sane.open("test:0").get_options())`
asserting `num_values` for `gamma-table`, `mode`, `string` and an
integer option. Add reload tests that call `_update_option()` with old and
new descriptors and assert the range, choices, value and sensitivity
change without a `set_option` call. The existing `sane_scan_dialog`
fixture can assert the real gamma-table row.

## Risks / Trade-offs

- A device whose vector option was (incorrectly) adjustable before can no
  longer be changed from scantpaper. Mitigation: the old writes sent
  uninitialised heap, so no correct setting is lost; README and the FAQ
  explain the row, and python-sane issue #69 is the path to editing.
- A stale saved default containing a vector value is discarded on the first
  apply. Mitigation: log the ignored option and prune it only after the
  apply completes, so a failure mid-apply leaves the state visible.
- Descriptor classification could change across a reload for a hostile or
  unusual backend. Mitigation: log an error and leave the existing widget
  rather than corrupt the layout; this is the same class of limitation as
  an option being added or removed.
- The new counted msgid ships untranslated until reviewed. Mitigation: the
  usual fuzzy catalog workflow, with English as the fallback.
- Updating the fixture sizes may expose tests that quietly depended on the
  wrong semantics. Mitigation: run the full suite and the coverage audit,
  and keep a dedicated test for the real descriptors.

## Migration Plan

No stored format changes. On the first profile apply after the update, any
vector value in the saved defaults is logged, skipped and removed; the next
config save omits it. Reverting the change restores the previous widgets and
the previous behaviour; no data needs converting.

## Open Questions

None.
