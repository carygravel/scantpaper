# Design

## Context

See `proposal.md` - Why. The current state that shapes the approach:

- `PageRange.active` is a `GObject.Property(type=str, default="selected")`
  in `src/scantpaper/pagerange.py`. It is read and assigned only inside the
  class; `src/scantpaper/tests/test_6_pagerange.py` reads it and calls
  `get_active()`/`set_active()`. `Dialog` connects to the `changed` signal;
  nothing connects to `notify::active` or binds the property.
- `PageControls.sided` is `GObject.Property(type=str, default="single")`
  and `PageControls.side_to_scan` is `GObject.Property(type=object)` in
  `src/scantpaper/dialog/pagecontrols.py`. Neither has a `notify::`
  handler, a `bind_property()` user or a `get_property()` caller.
- The `changed-side-to-scan` signal is the interface between the page
  controls and the rest of the dialog; its argument type is `str`.
- `sided` has no validation: an invalid value is stored and later behaves
  as single-sided. `side_to_scan` validates and raises
  `Invalid value for side-to-scan: ...`; `test_pagecontrols.py:35` pins
  that message, and `test_pagecontrols.py:33` reaches the setter through
  `vars(PageControls.side_to_scan)["fset"]`.
- The supported floor is PyGObject 3.42 on jammy, with noble (3.48) and
  Debian trixie (3.50) also supported. Python enum registration was added
  in PyGObject 3.52 (`gi/_enum.py`, `_gi.enum_register`). The first PPA
  series that has it is resolute (26.04, PyGObject 3.56.2); dropping
  jammy leaves noble at 3.48 until 2029-06.
- Probes on the project's images confirmed the split:
  - PyGObject 3.42.1 and 3.48.2: `GObject.GEnum` is not an `IntEnum`
    subclass, subclassing it registers nothing, and
    `GObject.Property(type=Subclass)` fails with
    `could not get typecode from object`. `GObject.TypeModule` cannot be
    instantiated, so its `register_enum` is unreachable.
  - PyGObject 3.42.1, 3.48.2 and 3.58.1: a `class Sided(str, Enum)` is a
    `str`, compares equal to `"double"`, marshals through a `(str,)`
    signal as a plain `str`, and round-trips through a `str` GObject
    property as a plain `str`.

## Goals / Non-Goals

**Goals:**

- Remove GObject property declarations that no caller observes, without
  changing the widgets' observable behaviour or their signal API.
- Close the three stale `TypeModule.register_enum` TODOs with code that
  works on the supported floor.
- Give the scan sidedness values one validated type while leaving plain
  strings as the public input/output.

**Non-Goals:**

- Registering a GType enum, with or without a runtime guard. Above the
  floor it would add nothing once the properties are gone.
- Changing `Dialog.page_range`, the persisted `"Page range"` setting, or
  the `PageRange` global state model.
- Changing the range-bearing integer GObject properties on
  `PageControls`, whose GObject range is current behaviour.
- Unifying unrelated `"facing"`/`"reverse"` or `"single"`/`"double"`
  values elsewhere in the codebase.

## Decisions

### 1. Drop the unused properties instead of keeping them for introspection

The properties are internal storage with no GObject consumer. `PageRange`
and `PageControls` are built in code, are not exported through GIR, and do
not appear in any `.ui` file. Keeping a property "for completeness" would
preserve exactly the dead machinery this cleanup targets.

Alternatives considered:

- **Keep the properties and only delete the TODOs.** Rejected: leaves an
  unused GObject API and repeats the cleanup next year.
- **Keep the properties and use them only as value holders.** Rejected:
  a plain attribute or Python property is the same value holder without
  the GType and notify machinery.

### 2. Use `str`-mixin Python enums, not a GType enum

`class Sided(str, Enum)` works on Python 3.10 (jammy), so it needs no
guard and no fallback. `enum.StrEnum` is Python 3.11+, so it cannot be
used at the floor. `GObject.GEnum` registration needs 3.52 and is
irrelevant once the properties are removed.

Because the members are `str` subclasses, existing string comparisons,
signal payloads and test assertions keep working. The setter still accepts
plain strings and converts with `Sided(value)`; the getter returns a
`Sided`, which callers may treat as a `str`.

Alternative considered: an `IntEnum` (`0`/`1`). Rejected: it would change
the signal payload and every comparison in `scan.py`, `sane.py` and
`session_mixins.py`, and would break persisted or logged strings.

### 3. Define the enums in `const.py`

`Sided` and `SideToScan` are used by `pagecontrols.py`, `scan.py`,
`sane.py`, `session_mixins.py` and tests. `const.py` is already imported
by all of them, holds shared values, and has no application imports, so it
adds no cycle and follows the project convention for values used across
modules. Defining them in `pagecontrols.py` would either pull the dialog
module into unrelated callers or duplicate the values.

### 4. Keep the signal signatures and public setters string-based

`changed-side-to-scan` stays `(str,)`. PyGObject marshals a `str`-mixin
member to a plain `str` on the supported floor, so handlers receive
`"facing"`/`"reverse"` exactly as before. Keep `_insert_target()` returning
strings and keep the tests passing string literals; this change does not
force the rest of the codebase onto the enum.

Internal comparisons in the page-control modules move to members
(`Sided.DOUBLE`, `SideToScan.FACING`) so a typo becomes an `AttributeError`
instead of a silent false comparison. The unrelated values in
`postprocess_controls.py` and `unpaper.py` are left alone.

### 5. Replace property descriptors with plain Python properties

`@property_` exists to give `GObject.Property` a typed decorator. Without
the GObject property, a plain `@property` is enough and keeps the existing
setter side effects. Both descriptor kinds expose `fset`, but only
`GObject.Property` has a `__dict__`, so the test's
`vars(PageControls.side_to_scan)["fset"]` becomes
`PageControls.side_to_scan.fset`.

### 6. Preserve the `side_to_scan` error message, add `sided` validation

`SideToScan(value)` raises `ValueError`, but the test matches the current
`Invalid value for side-to-scan: {value}` text. Wrap the conversion to
re-raise with that message. `Sided(value)` gets a new `ValueError` path and
a new test; it is a deliberate tightening of an internal API, not a
user-visible change.

### 7. Leave the integer GObject properties alone

`num_pages`, `page_number_start`, `page_number_increment` and `max_pages`
declare GObject ranges, and PyGObject rejects out-of-range assignments
before the Python setter runs. Dropping those properties would remove that
protection and widen the change, so they stay as they are.

## Risks / Trade-offs

- **`str(member)` renders as `Sided.DOUBLE` on Python 3.10+** -> Never
  format a member with an f-string or `%s`; use `.value` when a message
  needs the raw word. No current log or translated string formats
  `sided` or `side_to_scan`.
- **A caller sets `sided` to an unexpected value** -> It now raises
  `ValueError` instead of silently becoming single-sided. Production call
  sites only use `"single"`/`"double"`; two tests used `"duplex"` as a
  stand-in for double and now use `"double"`.
- **`ty` rejects `Sided(value)` where `value` is already a member** ->
  Branch on `isinstance(value, Sided)` and otherwise construct from the
  plain `str`; this also avoids `str(member)`.
- **The tests introspect the descriptor** -> Plain `property` and
  `GObject.Property` both expose `fset`; the test changes `vars(...)["fset"]`
  to `.fset`, and the error message is preserved.
- **A future caller expects `notify::sided`** -> There is no observer
  today and the widget is not introspectable from outside the package;
  the plain property is the intended interface. If a future feature needs
  notification, add a custom signal rather than reviving an unused GType
  property.
- **Typo-safe comparisons depend on adopting the enum** -> Update the
  comparisons in `pagecontrols.py`, `scan.py`, `sane.py` and
  `session_mixins.py` in the same change; leaving them as raw strings
  would give only the validation half of the benefit.

## Migration Plan

No migration or rollback steps are needed. This changes internal widget
storage only; settings, session data and user-visible output are
untouched. Reverting the commit restores the previous properties.
