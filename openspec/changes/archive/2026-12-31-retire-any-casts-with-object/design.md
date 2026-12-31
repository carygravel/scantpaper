# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 101 occurrences in 23 files: 66 cast, 35
  type-argument, 0 bare. Cast targets are 51 bare `Any` and 15
  `dict[str, Any]`; annotation shapes are 33 `dict[str, Any]`, 1
  `defaultdict[str, Any]` and 1 `dict[str, dict[str, Any]]`.
  A full copy of `src/scantpaper` plus a `ty.toml` replicating
  `[tool.ty]` (`all = "error"` minus `missing-attribute` and
  `missing-union-attribute`) is ty-clean before any edit.
- All earlier per-site strategies are exhausted on this tree:
  51 bare-cast deletions → 0 individually redundant; 15
  `cast("dict[str, Any]"` → `dict[str, object]` swaps → 0 clean;
  15 such swaps to `Mapping[str, object]` → 0 clean; 33
  `dict[str, Any]` → `dict[str, object]` annotation swaps → 0 clean;
  33 such swaps to `Mapping[str, object]` → 0 clean. The blanket
  annotation sweep gives 356 diagnostics and the dishonest
  `MagicMock` sweep 4.
- `cast` is a static assertion with no runtime effect, so changing its
  target from `Any` to `object` is a pure typing change. `object`
  forces narrowing at use sites (ty's `not-subscriptable`,
  `invalid-argument-type`, `unsupported-operator` and
  `invalid-assignment` rules), which is the safety gain.
- A per-site probe of the 51 bare casts with `cast("object", ...)`
  found 28 individually clean replacements, and applying all 28
  jointly gives **zero** ty diagnostics. No `ruff format` changes are
  needed; three `Any` imports become unused and must be removed. The
  final copy passes `ty check` with zero diagnostics, is ruff clean,
  and all 161 files are formatted.
- The 28 verified sites, by file and line: `conftest.py` 372, 376;
  `page.py` 45; `tests/test_canvas.py` 3962, 4124;
  `tests/test_dialog_scan.py` 1742, 1775, 2606, 2704, 2800, 2919,
  2920; `tests/test_dialog_scan_sane.py` 1378, 1429, 1524, 1550,
  1566, 1582, 1600, 1632, 1815, 3201, 3202, 3205, 3206;
  `tests/test_imageview.py` 194, 209; `tests/test_layer.py` 1311.
  The three unused imports are in `tests/test_dialog_scan.py`,
  `tests/test_dialog_scan_sane.py` and `tests/test_imageview.py`
  (`from typing import TYPE_CHECKING, Any, cast` → drop `Any`).
- The gate's own `count_file` projects 101 → 73 occurrences in 23 → 20
  files: cast 66 → 38, type-argument 35 → 35, bare 0 → 0. Three
  entries disappear (`test_dialog_scan.py` 7,
  `test_dialog_scan_sane.py` 13, `test_imageview.py` 2) and four shrink
  (`conftest.py` 4 → 2 cast, `page.py` 2 → 1 cast,
  `test_canvas.py` 3 → 1 cast, `test_layer.py` 3 → 2 cast), with no
  added, raised or unexpected deleted entry.
- No executable statements are added: the edits are cast-target string
  changes and import removals. `dev/check_test_coverage.py` requires
  zero unexecuted statements and ratchets partial branches at 73
  (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 28 occurrences with honest `object` cast
  targets, no new casts, suppressions, dependencies or behaviour
  changes.
- Verify each site individually and jointly before editing.

**Non-Goals:**

- The other 23 bare casts, the 15 `dict[str, Any]` cast targets, the
  35 type-argument occurrences, and the payload design.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. `object` as the cast target, not a retyping of the value

`object` is the accurate gradual boundary: assignments to dynamic
GTK/SANE objects and test mocks remain valid, while ty's enforced
rules check each use. A `cast("MagicMock", ...)` sweep would assert a
false type and is explicitly declined.

### 2. Per-site verification and a joint check

Individually clean sites can interact badly when combined, as seen in
earlier ratchets. Full-copy per-site probes (51 candidates) plus the
joint 28-site check are the evidence for this change.

### 3. Fold import cleanup into the same edit

Removing the three unused `Any` imports in the same task prevents
ruff's `F401` from failing a partially applied group. No other import
or formatting work is needed.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 101 → 73 occurrences, 23 → 20
files, cast 66 → 38, type-argument 35 → 35, bare 0 → 0, three
entries deleted and four reduced, with no added or raised entry. A
clean `python3 dev/check_explicit_any.py` then exits 0 with no
`[RATCHET]` advisory.

## Risks / Trade-offs

- [Casts to `object` could expose ty diagnostics after later edits.]
  → That is the gate and ty's enforced rules doing their job; the
  joint full-copy check shows the current tree is clean.
- [Cross-file effects can hide until the real tree is edited.] → Full
  copy verification plus `ty check .` after each edit and in the gates.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for three deletions and four decreases only, and confirm the
  exact counts.

## Migration Plan

- Land the cast-target changes, import cleanup and the lowered
  baseline in one reviewable sequence; rollback is reverting them and
  running `--update` again.
- After this, the remaining work is designed: an options payload
  `TypedDict`/Protocol (356 diagnostics for a blanket `object` sweep).

## Open Questions

- When to start the payload design, or whether to probe other gradual
  shapes first. A future decision; it does not alter this approach or
  the task breakdown.
