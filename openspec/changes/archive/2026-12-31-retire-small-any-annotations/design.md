# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 201 occurrences in 24 files: 96 cast, 70
  type-argument, 35 bare. A full copy of `src/scantpaper` plus a
  `ty.toml` replicating `[tool.ty]` (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`) passes `ty check`
  with zero diagnostics before any edit; `--extra-search-path` points
  into the copy so cross-file imports see candidate changes.
- Independent sweeps on full copies, with diagnostic counts:
  `tuple[Profile, Any]` cast → `tuple[Profile, object]` 1;
  `dict[str, Any] | None` → `dict[str, object] | None` 4;
  `list[dict[str, Any]]` → `list[dict[str, object]]` 5;
  deleting all 71 bare `Any` casts 66; the `MagicMock` sweep 17;
  `window_contract.py`'s 35 bare attributes → `object` 20;
  `cast("dict[str, Any]", ...)` → `dict[str, object]` 98;
  `dict[str, Any]` annotations → `dict[str, object]` 365;
  `defaultdict[str, Any]` → `defaultdict[str, object]` 20;
  the `dict[str, dict[str, Any]]` annotation → `object` form 7.
- The three chosen families produce 10 diagnostics in total, all
  `invalid-argument-type` / `redundant-cast` from `list` and `dict`
  invariance. With the fixes below, the combined candidate copy passes
  `ty check` with zero diagnostics and `ruff format --check` on all 161
  files.
- The gate's own `count_file` projects 201 → 192 occurrences in 24
  unchanged files: cast 96 → 95, type-argument 70 → 62, bare 35 → 35;
  five entries shrink (`unpaper.py`, `savethread.py`, `page.py`,
  `document.py`, `tests/test_dialog_scan.py`), none added or deleted.
- Exact fixes: `test_dialog_scan.py:1859` expects `Iterator[int]` (the
  real second parameter of `_set_option_profile`), so the cast becomes
  `tuple[Profile, Iterator[int]]` with a type-only `Iterator` import;
  `savethread.py:1192` loses a `cast("bool", ...)` that becomes redundant;
  and eight test call sites in `test_page.py`,
  `test_save_orchestration.py` and `test_document.py` use
  `cast("X", cast("object", value))` for invariance.
- Eight files are touched, five of which have baseline entries. No new
  executable statements are added: every cast is an expression inside an
  existing statement. `dev/check_test_coverage.py` requires zero
  unexecuted statements and ratchets partial branches at 73 (test) and
  164 (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by nine occurrences with honest types, no
  suppressions, no new dependencies and no behaviour change.
- Keep the ratchet sequence's verification discipline: full-copy ty
  check before editing, real-tree `ty check .` after each group.

**Non-Goals:**

- Typing `window_contract.py`'s 35 bare attributes, the `MagicMock`
  sweep of 71 bare casts, the 24 `dict[str, Any]` cast targets, the
  remaining `dict[str, Any]` annotations, and introducing a
  `TypedDict`/Protocol for the options payload.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Verify on a full-repo copy again

Scratch files resolve cross-file imports against the unmodified repo,
which caused mid-apply corrections two ratchets ago. The full copy keeps
this change's claims grounded in the same ty configuration CI uses.

### 2. `object` replacements with local invariance casts

Every replacement type is accurate for its consumers; the eight
`cast("X", cast("object", value))` forms bridge invariance where ty
would otherwise reject a `list[dict[str, str | int]]` or
`dict[str, dict[str, int]]` flowing into an `object`-valued container.
This is the pattern already used in `scan_mocks.py` and
`session_mixins.py`.

Alternatives considered:

- Keep `Any` at those call sites. Rejected: no ratchet.
- `MagicMock` sweep (201 → ~130). Rejected: casts real objects to a
  mock; a suppression in disguise.
- `object` for all `window_contract.py` attributes (201 → 166 with
  `gi.repository` types). Rejected as a documentation-only win that
  reverses a decision recorded in
  `2026-12-31-first-explicit-any-ratchet`; with plain `object` it needs
  20 real diagnostics fixed in four mixins.
- A payload type for the options plumbing. Rejected: 365 diagnostics,
  an architecture change rather than a ratchet.

### 3. Use the real parameter type for the profile tuple

`_set_option_profile(self, profile: Profile, itr: Iterator[int])` makes
`tuple[Profile, Iterator[int]]` the accurate cast target; an artificial
`cast("int", ...)` would hide the actual `Iterator` shape.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 201 → 192 occurrences, 24 files
unchanged, cast 96 → 95, type-argument 70 → 62, bare 35 → 35, five
entries reduced, and no added, deleted or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [Eight extra invariance casts are verbose for a nine-occurrence win.]
  → They are static assertions with no runtime effect and follow an
  established pattern; this is acknowledged as mechanical churn, not a
  large safety gain.
- [`dict[str, object] | None` annotations are shipped code.] → ty's
  enforced rules verify every consumer on the real tree, and the full
  suite exercises them.
- [Cross-file effects can hide until the real tree is edited.] → Each
  task group runs `ty check .` on the real tree; the final gates repeat.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for decreases only and confirm the exact counts.

## Migration Plan

- Land edits, formatting and the lowered baseline in one reviewable
  sequence; rollback is reverting them and running `--update` again.
- After this, the remaining work is designed rather than mechanical: the
  `window_contract.py` contract (35 bare attributes) or an options
  payload type (60 annotations + 24 casts).

## Open Questions

- Which designed change comes next. A future change; it does not alter
  this approach or the task breakdown.
