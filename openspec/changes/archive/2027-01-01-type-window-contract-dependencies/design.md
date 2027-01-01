# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 14 occurrences in 3 files (0 cast, 14 type-argument,
  0 bare). `window_contract.py` holds `_dependencies` and `settings`,
  both `dict[str, Any]`.
- `_dependencies` is populated by `_check_dependencies` with
  `ProbeResult.version` (`str | None`), optionally overridden with
  booleans (`ocr`, `osd` and similar) and passed to
  `ActionState(self._actions, self._dependencies)`, whose dependency
  parameter is `Mapping[str, object]`.
- Annotating it as `dict[str, str | bool | None]` produces 9
  diagnostics on a full copy: 5 `truthiness-test-of-none-union` in
  `file_menu_mixins.py` (3), `scan_menu_item_mixins.py` (1) and
  `session_mixins.py` (1), plus 4 `invalid-assignment` errors where
  tests assign concrete `dict[str, bool]` values to the invariant
  attribute in `test_app_window.py` (3) and
  `test_file_menu_mixins.py` (1).
- Wrapping the five checks in `bool(...)` and casting the four test
  assignments makes the scratch copy `ty check`-clean (0 diagnostics);
  `ruff check` and `ruff format --check` are clean on the six edited
  files with no reformatting needed. The gate on that copy reports 13
  occurrences in 3 files with one `[RATCHET]` advisory for
  `window_contract.py` (type-argument 1 below baseline 2).
- `window_contract.py` must keep `Any` for its remaining `settings`
  annotation; all edits are type-only or same-line `bool` wrappers.
  Full `pytest` plus the coverage audit remain mandatory because the
  wrappers touch executed lines.

## Goals / Non-Goals

**Goals:**

- Retire the `_dependencies` `Any` annotation with an honest value
  union and keep `ty check .` clean.
- Preserve dependency semantics and runtime behaviour, including
  version strings, booleans and missing/`None` entries.
- Keep the baseline diff downward-only and use no new `Any`, `noqa`,
  suppressions, dependencies or rule changes.

**Non-Goals:**

- The remaining `settings: dict[str, Any]` annotation in
  `window_contract.py`, which has 93 config keys and 28 diagnostics
  under a generic `dict[str, object]` sweep.
- The 12 other occurrences: `docthread.py` (1) and `savethread.py`
  (11), plus the uncounted `class ConfigDict(dict[str, Any])` base in
  `config.py:186`.
- Changes to `dependencies.py`, `ActionState`, the startup warning or
  dialog behaviour, `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. A concrete value union, not a fixed-key TypedDict

Annotate `_dependencies` as `dict[str, str | bool | None]`. The keys
are dependency names from the `DEPS` registry plus dynamic backend
names (`libtiff`, `pdf2ps`, `pdftops`) and derived flags (`ocr`), so a
fixed-key `TypedDict` would not fit. The value union is exact: probes
store version strings or `None`, and later assignments store booleans.
`Mapping[str, object]` is rejected because `_check_dependencies` and
the mixins mutate the mapping; a plain `dict[str, object]` would lose
the value-type check that this ratchet provides.

### 2. Fix the 9 diagnostics at the use sites

- Wrap the five optional-truthiness tests as `bool(...)`:
  `file_menu_mixins.py` for `pdfunite`, `djvu` and the selected
  backend; `scan_menu_item_mixins.py` for `unpaper`;
  `session_mixins.py` for `tesseract`. `bool(...)` applies exactly the
  truthiness test the existing `if` performed, for strings, booleans,
  `None` and empty values alike.
- Cast the four test assignments to
  `"dict[str, str | bool | None]"` because attribute assignment
  cannot carry an inline annotation, and the literal's inferred
  `dict[str, bool]` is invariant with the union value. The three
  `test_app_window.py` sites already have `cast` imported; add it to
  the `typing` import in `test_file_menu_mixins.py`. Reads and later
  item assignments remain checked against the attribute annotation.

### 3. Full-copy verification and a controlled baseline diff

Prove the six-file candidate on a full copy before landing, then
re-record with `python3 dev/check_explicit_any.py --update`. Verify
14 -> 13 occurrences in 3 -> 3 files (0 cast, 13 type-argument,
0 bare), that only the `window_contract.py` entry changes from 2 to 1,
and that no entry is added, deleted or raised. A clean
`python3 dev/check_explicit_any.py` must exit 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [Dependency values could later include another type.] → The union is
  the honest current shape; a new value type makes ty flag the write
  or read until the annotation is updated, instead of hiding behind
  `Any`.
- [Casts in tests could mask an incompatible fixture.] → All four
  casted literals contain only booleans, which are members of the
  union; the cast is needed for dict invariance, not to hide a wrong
  key or value. Reads and subsequent assignments keep checking.
- [`bool(...)` wrappers could change behaviour.] → Each wraps the
  exact expression already used as the `if` condition, so Python
  truthiness is unchanged, including empty-string and zero cases; full
  tests and coverage remain required gates.
- [Keeping `Any` for `settings` could look like a missed site.] → The
  change is explicitly scoped to `_dependencies`; `settings` has its
  own measured design cost and remains visible in the baseline at 1
  occurrence in this file.
- [A baseline edit could waive a regression.] → Assert the exact
  counts and that only the single window-contract entry decreases.

## Migration Plan

- Land the six file edits and the lowered baseline as one reviewable
  sequence; rollback is reverting them and running `--update` again.
  No runtime behaviour ships.
- Later increments: `window_contract.py` `settings` (1),
  `docthread.py` (1) and `savethread.py` (11), plus the uncounted
  `ConfigDict` base in `config.py:186`.

## Open Questions

- Whether `settings` should next become a typed settings mapping or
  receive targeted casts at its 28 diagnostic sites. This decision
  does not alter the current approach or task breakdown.
