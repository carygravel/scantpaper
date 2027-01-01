# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 23 occurrences in 4 files (0 cast, 23 type-argument,
  0 bare). `unpaper.py` holds 9: `self.options` plus the two
  `_add_notebook_page_*` `options` parameters and six `hashref`
  parameters on the widget helpers. No other file has an `Any`
  annotation in this table.
- A generic `dict[str, object]` sweep of those nine annotations
  produces 45 diagnostics in `unpaper.py` (46 including one test call
  site), mostly from dynamic subscripting of nested option maps.
- Adding `UnpaperOption` with 13 `total=False` fields and retyping all
  nine sites makes a full copy `ty check`-clean (0 diagnostics). Only
  `unpaper.py` changes; no test edits are needed. `ruff check` needs a
  one-line docstring on the new class, and `ruff format` reformats two
  long signatures and the type-only block. With those applied the
  scratch copy passes `ruff check`, `ruff format --check` and
  `ty check .`.
- The candidate changes no runtime statements beyond one same-line
  `bool(...)` wrapper and same-line cast edits. `UnpaperOption` and
  `TypedDict` live under `if TYPE_CHECKING:`; the file already uses
  `from __future__ import annotations`. Full `pytest` plus the coverage
  audit remain mandatory because the wrapper touches executed lines.

## Goals / Non-Goals

**Goals:**

- Retire all nine `unpaper.py` `Any` annotations with an honest shape
  for the GUI options table and keep `ty check .` clean.
- Keep the baseline diff downward-only and preserve runtime behaviour
  and all existing option-table keys.
- Use no new `Any`, `noqa`, suppressions, dependencies or rule changes.

**Non-Goals:**

- The other 14 occurrences in `savethread.py` (11),
  `window_contract.py` (2) and `docthread.py` (1).
- The uncounted `class ConfigDict(dict[str, Any])` base in
  `config.py:186`.
- Changes to GTK widget types or the unpaper dialog behaviour, tests,
  `dev/check_explicit_any.py`, its CI steps, the ruff `ignore` list or
  the ty rule blacklist.

## Decisions

### 1. A private recursive `UnpaperOption` TypedDict in `unpaper.py`

Define `UnpaperOption` under `TYPE_CHECKING` in
`src/scantpaper/unpaper.py` with `total=False` and these 13 fields:

- Labels/behaviour: `type: str`, `string: str`, `tooltip: str`,
  `fractional: bool`, `export: bool`, `order: int`.
- Widget metadata: `default: object`, `min: int | float`,
  `max: int | float`, `step: int | float`, `widget: object`,
  `index: int | None`.
- Nested options: `options: dict[str, UnpaperOption]`.

`options` recursively covers both combobox choice entries and grouped
spin/checkbutton sub-options, which share this table shape. `order` is
used by the border-margin spinbutton group, and `index: int | None`
keeps the existing `is not None` guard in `_combobox_set_option`
meaningful. `default` and `widget` stay at the `object` boundary
because defaults are heterogeneous user values and widgets are
different GTK controls selected by a runtime method name.

Alternatives rejected: a generic `dict[str, object]` table (45
diagnostics in `unpaper.py`), splitting choice and option entries into
separate TypedDicts (nested maps and dynamic lookups would need narrowing
casts at each consumer), placing the type in `payload.py` (the table is
private to the dialog and coupled to its widget metadata), and
annotating widgets with concrete GTK classes (the runtime method-name
dispatch and ignored missing-attribute rules make that a wider,
separate refactor).

### 2. Retype the nine sites and let the typed table remove casts

- In `unpaper.py`, import `TypedDict` under `TYPE_CHECKING`, define
  `UnpaperOption`, and annotate `self.options` plus all eight
  `options`/`hashref` parameters as `dict[str, UnpaperOption]`. Drop
  the `Any` import.
- Remove three `cast("dict[str, dict[str, object]]", ...["options"])`
  expressions now that the nested map has a concrete value type, and
  remove the redundant `cast("float", ...["step"])` because `step` is
  already `int | float`.
- Add one narrow cast, `cast("str", options[option])`, where
  `_combobox_set_option` indexes the nested options map with a dynamic
  value from its `dict[str, object]` argument.
- Wrap the optional `fractional` lookup as
  `bool(hashref[option].get("fractional", False))`, preserving the
  original falsy-for-missing semantics while satisfying ty's optional
  truthiness rule.

No test edits are needed: the scratch candidate passes the full type
check with the existing tests.

### 3. Full-copy verification and a downward-only baseline

Verify the candidate on a full copy before landing, then re-record with
`python3 dev/check_explicit_any.py --update` and assert the diff deletes
only the `unpaper.py` entry: 23 -> 14 occurrences, 4 -> 3 files, cast
0 -> 0, type-argument 23 -> 14, bare 0 -> 0, with no entry reduced,
added or raised. A clean `python3 dev/check_explicit_any.py` must exit 0
with no `[RATCHET]` advisory.

## Risks / Trade-offs

- [`widget: object` does not type GTK widget methods.] → Accepted as
  the honest boundary: the table picks widgets by a runtime method name
  and multiple concrete controls share the field. The enforced gain is
  the table keys and metadata fields, not widget APIs.
- [A recursive TypedDict could drift when a new table key is added.] →
  ty checks literal keys and all annotated consumers; adding a key
  makes the missing field visible in the type check until this type is
  updated.
- [The truthiness wrapper could change behaviour.] → `bool` is applied
  to the same lookup with a `False` default, preserving truthiness for
  missing, `None`, `False` and present values; full tests and coverage
  remain required gates.
- [Removing casts could hide a real mismatch.] → Each removed cast is
  superseded by the concrete recursive shape, while the one new cast is
  a static assertion on the existing dynamic key lookup; `ty check .`
  must pass before and after.
- [Baseline edits could waive a regression.] → Assert the exact counts
  and the one-entry-deletion diff.

## Migration Plan

- Land the `unpaper.py` edit and the lowered baseline as one reviewable
  sequence; rollback is reverting both and running `--update` again. No
  runtime behaviour ships.
- Later increments: `savethread.py` (11), `window_contract.py` (2) and
  `docthread.py` (1), plus the uncounted `ConfigDict` base in
  `config.py:186`.

## Open Questions

- Whether a shared payload module should later host any repeated
  option shapes once the remaining domains are typed. This decision
  does not alter the current approach or task breakdown.
