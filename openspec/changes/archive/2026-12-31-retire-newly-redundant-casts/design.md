# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 176 occurrences in 23 files: 80 cast, 61
  type-argument, 35 bare. Verification uses a full copy of
  `src/scantpaper` plus a `ty.toml` replicating `[tool.ty]`
  (`all = "error"` minus `missing-attribute` and
  `missing-union-attribute`); the untouched copy is ty-clean.
- A per-file probe deleting all bare `cast("Any", ...)` sites in one
  file at a time gives 1–13 diagnostics per file across 15 files, so no
  blanket deletion is safe. A per-site probe of all 56 remaining bare
  casts found 5 individually redundant sites, and deleting all 5
  jointly gives zero diagnostics: four in
  `tests/test_dialog_scan_sane.py` and one in
  `tests/test_docthread.py`.
- A per-file `dict[str, Any]` → `dict[str, object]` annotation probe
  now has **no** clean file (1–112 diagnostics each). A per-site probe
  of the 24 `cast("dict[str, Any]", ...)` targets found 9 individually
  clean `cast("dict[str, object]", ...)` swaps (3 in `document.py`, 1 in
  `importthread.py`, 1 in `page.py`, 4 in `savethread.py`); applying all
  9 jointly also gives zero diagnostics.
- The combined candidate copy with all 14 edits passes `ty check` with
  zero diagnostics, `ruff format --check` on all 161 files, and no
  `F401`/`F821`/`TC` findings. The gate's own `count_file` projects
  176 → 162 occurrences in 23 unchanged files: cast 80 → 66,
  type-argument 61 → 61, bare 35 → 35; six entries shrink
  (`test_dialog_scan_sane.py` 17 → 13 cast, `test_docthread.py` 5 → 4,
  `document.py` 6 → 3, `importthread.py` 6 → 5, `page.py` 3 → 2,
  `savethread.py` 8 → 4), none added, deleted or raised.
- Six files are touched, four of them shipped code. No executable
  statements are added: every edit is a deletion or a cast-target
  string change. `dev/check_test_coverage.py` requires zero unexecuted
  statements and ratchets partial branches at 73 (test) and 164
  (shipped).
- Pattern worth recording: deleting casts changes ty's inference
  nearby, which revealed these 5 new redundancies after the previous
  ratchet. Per-site probing should be repeated before declaring the
  mechanical phase finished; a "no easy wins left" claim is only valid
  for the current tree.

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 14 occurrences with pure deletions and cast
  target swaps, no new casts, suppressions, dependencies or behaviour
  changes.
- Verify every candidate site individually and jointly before editing.

**Non-Goals:**

- The remaining 51 bare casts, the 15 `dict[str, Any]` cast targets,
  the 60 `dict[str, Any]` annotations, `window_contract.py`'s 35 bare
  attributes, and the `MagicMock` sweep.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Per-site verification on the current tree

Scratch files resolve cross-file imports against the unmodified repo;
per-file sweeps miss sites that only become redundant after other
edits. Full-copy per-site probes (5 deletions + 9 swaps) plus a joint
check are the evidence for this change.

### 2. Delete rather than retype where ty no longer needs a cast

`cast("Any", ...)` is a static assertion with no runtime effect. Where
ty no longer needs it, deletion is the honest outcome — unlike a
`cast("MagicMock", ...)` sweep, which asserts a false type.

### 3. `dict[str, object]` only for the nine verified cast targets

Those values are used for membership checks, `.update()` or indexing
where `object` is accurate and ty's enforced rules still verify each
consumer. The other 15 targets and the 60 `dict[str, Any]` annotations
produce 98 and 365 diagnostics respectively under a bare `object`
sweep, so they stay.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 176 → 162 occurrences, 23 files
unchanged, cast 80 → 66, type-argument 61 → 61, bare 35 → 35, six
entries reduced, and no added, deleted or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [The 5 newly redundant casts could become load-bearing after a later
  edit.] → That is the gate and ty's enforced rules doing their job; the
  joint full-copy check shows the current tree is clean.
- [Nine shipped-code cast target changes could hide a wrong element
  type.] → `object` values cannot be used without narrowing; ty's
  enforced rules verify every consumer on the real tree.
- [Cross-file effects can hide until the real tree is edited.] → Each
  task group runs `ty check .` on the real tree; the final gates repeat.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for six decreases only and confirm the exact counts.

## Migration Plan

- Land deletions, cast swaps and the lowered baseline in one reviewable
  sequence; rollback is reverting them and running `--update` again.
- Deferred designed work: `window_contract.py` typing (35 bare
  attributes; 20 diagnostics with `object`, zero with `gi.repository`
  types that resolve to `Unknown`), an options payload
  `TypedDict`/Protocol (60 `dict[str, Any]` annotations, 365
  diagnostics for a bare `object` sweep), and the `MagicMock` sweep
  (a suppression in disguise).

## Open Questions

- Whether to run another per-site probe after this ratchet or move to a
  designed change. A future decision; it does not alter this approach
  or the task breakdown.
