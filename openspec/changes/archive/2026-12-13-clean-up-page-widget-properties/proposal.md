# Proposal

## Why

Two page widgets still declare GObject properties that nothing observes, and
both carry stale TODOs claiming that a Python-registered enum can replace the
string property. That registration needs PyGObject 3.52, which no supported
distribution provides: jammy ships 3.42, noble 3.48, Debian trixie 3.50.
The TODOs therefore point at an unavailable API, and in `PageRange` the
property they describe exists only as internal storage.

Dropping the unused properties removes dead machinery. For the scan dialog's
sidedness values, a plain Python `str`-mixin enum provides the validation the
TODO was after, and works on the supported floor, because the values are
meaningful strings compared across several modules even without a GObject
property.

## What Changes

- Remove the unused `active` GObject property from `PageRange` and keep
  `active` as a plain class attribute that defaults to `"selected"`.
- Replace the `PageRange` TODO with a short note recording that a GType enum
  needs PyGObject 3.52 and would add nothing to an internal widget.
- Remove the unused `sided` and `side_to_scan` GObject properties from
  `PageControls` and replace them with plain Python properties.
- Add two `str`-valued enums, `Sided` (`single`, `double`) and `SideToScan`
  (`facing`, `reverse`), to `src/scantpaper/const.py` and use them for the
  backing attributes, setter validation and internal comparisons.
- Make `sided` reject an invalid value with `ValueError`; it currently
  silently behaves as single-sided. Keep the existing
  `Invalid value for side-to-scan: ...` message for `side_to_scan`.
- Delete the two `GObject.TypeModule.register_enum` TODOs in
  `pagecontrols.py`.
- Keep every signal argument type as `str` and keep the public setters
  accepting plain strings, so callers and tests are unchanged.

Explicit non-goals:

- `Dialog.page_range` stays a string property; it is tied to the persisted
  `"Page range"` setting and is outside this cleanup.
- The integer properties (`num_pages`, `page_number_start`,
  `page_number_increment`, `max_pages`) stay GObject properties; their
  GObject range is current behaviour.
- The unrelated `"facing"`/`"reverse"` strings in `postprocess_controls.py`
  and the `"single"`/`"double"` layout values in `unpaper.py` keep their own
  values; they are different concepts.

No user-visible behaviour or data-format change is intended. The only
behavioural difference is that an invalid programmatic `sided` assignment now
fails instead of being treated as single-sided.

## Capabilities

_This is a refactor plus internal validation of a widget attribute. It alters
no user-visible behaviour, so `skip_specs: true` is set in `.openspec.yaml`
and no capability specs are created or modified._

### New Capabilities

- None.

### Modified Capabilities

- None.

## Impact

- **Code:** `src/scantpaper/pagerange.py`,
  `src/scantpaper/dialog/pagecontrols.py`,
  `src/scantpaper/dialog/scan.py`, `src/scantpaper/dialog/sane.py`,
  `src/scantpaper/session_mixins.py`, and `src/scantpaper/const.py`.
- **Tests:** add a `sided` invalid-value test and enum-member setter
  coverage in `src/scantpaper/tests/test_pagecontrols.py`; change
  `test_side_to_scan_invalid_value` from `vars(...)["fset"]` to `.fset`
  because a plain `property` has no `__dict__`; change the two
  `test_06099_dialog_scan.py` fixtures from `"duplex"` to `"double"`.
  Existing pagerange and scan tests keep using the string API.
- **Docs:** `README.md` is unaffected because nothing user-visible changes.
- **Dependencies:** none.
