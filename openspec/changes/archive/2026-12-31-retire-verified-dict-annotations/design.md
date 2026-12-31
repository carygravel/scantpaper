# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 127 occurrences in 23 files: 66 cast, 61
  type-argument, 0 bare. A full copy of `src/scantpaper` plus a
  `ty.toml` replicating `[tool.ty]` (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`) is ty-clean before
  any edit.
- Typing `window_contract.py` with `object` changed ty's inference, so
  all probes were rerun: 51 bare-cast deletions give 0 individually
  redundant sites, 15 `cast("dict[str, Any]"` → `dict[str, object]`
  swaps give 0 individually clean sites, and per-file `dict[str, Any]`
  annotation sweeps still have no clean file (1–112 diagnostics each;
  356 for the blanket sweep).
- A **per-site annotation** probe of the 59 single-line
  `dict[str, Any]` annotations found 21 individually clean
  `dict[str, object]` replacements. Applying all 21 jointly produces
  exactly one diagnostic: `test_savethread.py:1475` passes
  `dict[str, datetime | str]` to `prepare_output_metadata`, whose
  parameter and return annotations share `savethread.py:1437` (two
  occurrences on one line).
- The 20-site variant (skip `savethread.py:1437`) is jointly ty-clean
  with **no new casts**. After `ruff format` on `document.py` and
  `unpaper.py`, the full copy passes `ty check` with zero diagnostics,
  all 161 files are formatted, and there are no `F401`/`F821`/`TC`
  findings. The 21-site variant plus one test-only cast through
  `object` is also clean and would reach 105 instead of 107.
- The gate's own `count_file` projects 127 → 107 occurrences in 23
  unchanged files: cast 66 → 66, type-argument 61 → 41, bare 0 → 0.
  Seven entries shrink: `canvas.py` 3 → 1, `doc_policy.py` 3 → 2,
  `document.py` 11 → 8, `page.py` 4 → 3, `savethread.py` 19 → 14,
  `unpaper.py` 16 → 9, `window_contract.py` 3 → 2. None added,
  deleted or raised.
- The 20 verified sites, by file and line: `canvas.py` 1361, 1364;
  `doc_policy.py` 212; `document.py` 207, 225, 338; `page.py` 951;
  `savethread.py` 364, 471, 493, 614, 737; `unpaper.py` 584, 595,
  602, 607, 620, 624, 637; `window_contract.py` 42.
- No executable statements are added: every edit is an annotation
  string change plus formatting. `dev/check_test_coverage.py` requires
  zero unexecuted statements and ratchets partial branches at 73
  (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 20 occurrences with honest `object`
  annotations, no new casts, suppressions, dependencies or behaviour
  changes.
- Verify each site individually and jointly before editing.

**Non-Goals:**

- `savethread.py:1437` and its `test_savethread.py` cast, the other
  39 `dict[str, Any]` annotations, the 15 `dict[str, Any]` cast
  targets, the 51 bare casts, and the full payload design.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Per-site annotation verification, not per-file sweeps

Per-file `dict[str, Any]` → `dict[str, object]` sweeps show 1–112
diagnostics per file, but individual annotations are often clean
because their consumers already use `object`-safe operations. Full-copy
per-site probes (as with the cast ratchets) plus a joint check are the
evidence for this change.

### 2. Prefer the no-new-casts variant

The 20-site variant reaches 107 with pure annotation changes; the
21-site variant reaches 105 but needs a test-only invariance cast.
The cleaner variant is chosen and the extra site is recorded as the
deferred -2 follow-up.

### 3. `dict[str, object]` where it is accurate

At the 20 sites ty's enforced rules verify that no consumer needs `Any`
values (no `invalid-argument-type`, `not-subscriptable`,
`unsupported-operator` or `no-matching-overload` diagnostics). The
other 39 annotation sites still need a payload type or narrowing.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 127 → 107 occurrences, 23 files
unchanged, cast 66 → 66, type-argument 61 → 41, bare 0 → 0, seven
entries reduced, and no added, deleted or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 5. Fold formatting into the same tasks

`document.py` and `unpaper.py` need `ruff format` because the shorter
annotations change line wrapping; doing it in the same task prevents
`ruff format --check` from failing a partially applied group.

## Risks / Trade-offs

- [Individually clean sites can interact badly when combined.] → The
  joint full-copy check found the one interaction (line 1437) and it is
  excluded; each task group repeats `ty check .` on the real tree.
- [Cross-file effects can hide until the real tree is edited.] → Full
  copy verification plus per-group `ty check .` on the real tree; the
  final gates repeat it.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for seven decreases only and confirm the exact counts.
- [This is another small ratchet, not the payload design.] → Accepted;
  the payload `TypedDict`/Protocol remains a separate designed change
  (356 diagnostics for a blanket `object` sweep).

## Migration Plan

- Land annotation changes, formatting and the lowered baseline in one
  reviewable sequence; rollback is reverting them and running
  `--update` again.
- Deferred: `savethread.py:1437` plus `test_savethread.py:1475` (would
  reach 105), then the options payload design.

## Open Questions

- Whether to take the -2 deferred site next or move to the payload
  design. A future decision; it does not alter this approach or the
  task breakdown.
