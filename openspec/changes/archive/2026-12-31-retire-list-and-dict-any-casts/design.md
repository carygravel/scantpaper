# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 230 occurrences in 29 files: 110 cast, 85
  type-argument, 35 bare. Remaining cast targets are 71 bare `Any`, 28
  `dict[str, Any]`, 7 `list[Any]`, 3 `dict[str, dict[str, Any]]` and 1
  `tuple[Profile, Any]`.
- A scratch copy of all nine affected files passed `ty check` under the
  project's rule set, but that check resolved cross-file imports against
  the unmodified repository, so two cross-file effects were missed:
  `OptionLike`'s protocol shape and `list` invariance in `scan_mocks.py`.
  Applying the edits to the real tree and adjusting for those effects
  now gives a clean full `ty check .` (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`). The gate's own
  `count_file` projects 230 → 211
  occurrences in 25 files: cast 110 → 99, type-argument 85 → 77,
  bare 35 → 35; four entries disappear and five shrink, none added or
  raised.
- Probing all 28 `dict[str, Any]` cast targets as `dict[str, object]`
  found only three clean files (`canvas.py`, `unpaper.py`,
  `docthread.py`'s helper); the other five produce 1–53 diagnostics
  each (`invalid-argument-type`, `not-subscriptable`,
  `no-matching-overload`), so no wider dict sweep is safe.
- With `list[object]` elements, `d_sane(constraint)` in
  `dialog/sane.py:392` is `invalid-argument-type`: `d_sane` is
  `gettext.gettext` and expects `str`, while the narrowed typed branch
  leaves `~int & ~float*`. `dialog/scan.py` already uses the
  `d_sane(str(entry))` form.
- `test_document.py`'s three clipboard casts are disjoint from
  `list[object]` (the value is `list[list[object]] | None`), so they
  need `cast("list[list[object]]", clipboard)`.
- Four files lose their last `Any` name use (`scanner/options.py`,
  `dialog/sane.py`, `dialog/scan.py`, `tests/scan_mocks.py`); their
  `from typing import ... Any ...` imports become unused and ruff's
  `F401` would fail. `test_dialog_scan_sane.py` (17 sites) and
  `test_document.py` (1 site) still have `cast("Any", ...)` string
  targets, which ruff's `F821` and ty's `unresolved-reference` treat as
  forward references, so those two imports must stay.
- `scanner/policy.py`'s `OptionLike` protocol already declares
  `constraint: list[object] | tuple[object, ...] | None`, so `Option`
  must keep that exact shape; `Sequence[object] | None` was tried and
  produced 58 diagnostics across the policy consumers. `list`
  invariance means `scan_mocks.py`'s `_src` and `_depth` helpers cannot
  pass `list[str]` / `list[int]` directly; two test-only casts through
  `object` bridge that without changing any runtime value.
- These are annotation and cast-target changes plus one `str()` move;
  no executable statements are added to shipped code. The two new
  test-only casts are expressions in existing constructors.
  `dev/check_test_coverage.py`
  requires zero unexecuted statements and ratchets partial branches at
  73 (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 19 occurrences using only `object`-based types,
  with no suppressions, no new dependencies and no behaviour change.
- Keep the baseline diff provably downward-only and verifiable by exact
  counts.

**Non-Goals:**

- The 66 remaining test-only bare `cast("Any", ...)` sites (a
  `cast("MagicMock", ...)` sweep would be a suppression in disguise),
  `window_contract.py`'s 35 bare attributes, and the
  `dict[str, Any]` options plumbing.
- Changing the docthread `_request_options` return annotation, or any
  of the other 24 `dict[str, Any]` cast targets.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. `object` with existing narrowing, not a concrete union

SANE constraints are C-extension values (`int`, `float`, `str` and
backend-specific shapes), so `list[object]` / `tuple[object, ...]` is
the accurate annotation; the `isinstance` checks in the dialogs already
narrow before formatting. `dict[str, object]` is accurate for the four
cast targets whose values are only checked for membership, assigned as
widgets, or stringified.

Alternatives considered:

- `int | float | str` for constraints. Rejected: it asserts a shape the
  SANE C extension does not guarantee and still needs narrowing.
- `Unknown` via unresolved imports or `cast("MagicMock", ...)`. Rejected:
  a numerical win with no type-safety gain.

### 2. Targeted fixes instead of suppressions

Use `d_sane(str(constraint))` in `dialog/sane.py` (matching
`dialog/scan.py`), and `cast("list[list[object]]", clipboard)` for the
three clipboard sites. `d_sane` is `gettext.gettext` and returns `str`,
so dropping its redundant outer `str()` and converting the argument to
`str` is equivalent for the string constraints that reach that branch.
For the two invariant `list[str]` / `list[int]` values in
`scan_mocks.py`, use
`cast("list[object] | tuple[object, ...] | None", cast("object", constraint))`:
a cast is a static assertion with no runtime effect, and the outer
`object` cast is needed because `list[object]` is disjoint from
`list[str]` under invariance.

### 3. Keep the docthread helper's declared boundary

Only its cast target becomes `dict[str, object]`; the return annotation
stays `dict[str, Any]`. Changing the annotation as well produced 41 ty
diagnostics at the 19 callers (verified), so the gradual boundary stays
where it is.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 230 → 211 occurrences, 29 → 25
files, cast 110 → 99, type-argument 85 → 77, bare 35 → 35, four
entries deleted, five reduced, and no added or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 5. Fold import cleanup into the same tasks

The four files that lose their last `Any` name use also lose the import
in the same task as the edits that make it unused, so ruff's `F401`
and `F821` cannot fail a partially-applied group. The two test modules
that keep `cast("Any", ...)` targets keep their import.

## Risks / Trade-offs

- [The `str()` move in `dialog/sane.py` could change what users see for
  a non-string constraint value.] → `d_sane` is `gettext.gettext`, so its
  result is already `str`; the branch only receives string constraints,
  and `dialog/scan.py` uses the identical form. The integration-marked
  dialog tests cover combo-box population.
- [`list[object]` could hide a wrong element type at a consumer that
  ty cannot see.] → ty's enforced narrowing rules still apply; the
  remaining `Any` in the options mapping is unchanged.
- [A baseline edit can waive a real regression.] → Inspect the
  `--update` diff for decreases/removals only and confirm the exact
  counts above.
- [Nine files make the change wider than the last ratchet.] → The task
  groups land their own lint, type and fast-lane checks, and the final
  gates run the full suite.
- [Scratch verification resolves imports against the unmodified repo.]
  → A full `ty check .` was run on the real tree after applying the
  edits, which is what exposed the `OptionLike` and invariance effects;
  the per-task verification repeats it.

## Migration Plan

- Land edits, import cleanup and the lowered baseline in one
  reviewable sequence; no runtime logic ships, so rollback is reverting
  them and running `--update` again.
- Later ratchets lower the baseline further; the `[RATCHET]` advisory
  supplies the suggested edit each time.

## Open Questions

- Which cluster follows this one (test-only bare casts with honest
  concrete types, or the options plumbing). A future change; it does not
  alter this approach or the task breakdown.
