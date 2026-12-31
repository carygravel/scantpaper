# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 192 occurrences in 24 files: 95 cast, 62
  type-argument, 35 bare. Cast targets are 71 bare `Any` and 24
  `dict[str, Any]`; annotations are 60 `dict[str, Any]`, 35 bare `Any`,
  1 `defaultdict[str, Any]` and 1 `dict[str, dict[str, Any]]`.
- Verification uses a full copy of `src/scantpaper` plus a `ty.toml`
  replicating `[tool.ty]` (`all = "error"` minus `missing-attribute`
  and `missing-union-attribute`), with `--extra-search-path` into the
  copy. The untouched copy is ty-clean.
- Deleting **all** bare casts in a file at once never produces a clean
  file (15 files, 1–13 diagnostics each), so a blanket deletion is
  not safe. A per-site probe on full copies found 15 individually
  redundant sites, and deleting all 15 jointly also gives zero
  diagnostics: six in `tests/test_canvas.py`, seven in
  `tests/test_layer.py`, one in `conftest.py` and one in
  `tests/test_dialog_scan.py`. These are attribute assignments/reads
  on objects ty already treats as `Unknown`-ish: no new casts or types
  are needed, only removing `cast("Any", ...)` wrappers.
- A per-file `dict[str, Any]` → `dict[str, object]` probe found just
  one clean file: `tests/tool_mocks.py` (its `call_kwargs` parameter).
  Every other file needs 1–112 consumer fixes.
- The combined candidate copy with the 15 deletions, the
  `tool_mocks.py` annotation change, its unused `Any` import removed
  and `ruff format` applied passes `ty check` with zero diagnostics,
  has no `F401`/`F821`/`TC` findings, and all 161 files are formatted.
- The gate's own `count_file` projects 192 → 176 occurrences in 23
  files: cast 95 → 80, type-argument 62 → 61, bare 35 → 35; the
  `tool_mocks.py` entry disappears and four entries shrink
  (`conftest.py` 5 → 4 cast, `test_canvas.py` 9 → 3,
  `test_layer.py` 10 → 3, `test_dialog_scan.py` 8 → 7).
- No executable statements are added: this change only removes casts,
  changes one annotation and removes one import. Removing statements
  cannot create new unexecuted statements for
  `dev/check_test_coverage.py` (baselines 73 test / 164 shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 16 occurrences with pure deletions, no new
  casts, suppressions, dependencies or behaviour changes.
- Verify every deletion individually and jointly before editing.

**Non-Goals:**

- The remaining 56 bare casts, the 24 `dict[str, Any]` cast targets,
  the 60 `dict[str, Any]` annotations, `window_contract.py`'s 35
  bare attributes, and the `MagicMock` sweep.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Per-site verification, not a per-file blanket deletion

The first ratchet deleted 21 casts after checking four files wholesale.
Here no whole file is clean, so each candidate site was probed alone and
then all 15 together. This avoids exposing `invalid-assignment` and
`invalid-argument-type` diagnostics at the remaining sites.

### 2. Delete rather than retype

`cast("Any", ...)` is a static assertion with no runtime effect. Where
ty no longer needs it, deletion is the most honest outcome — unlike a
`cast("MagicMock", ...)` sweep, which would assert a false type.

### 3. `dict[str, object]` for `tool_mocks.py`

`call_kwargs` is only read as a keyword mapping by the fake tool
boundary, so `object` values are accurate; the file was the sole
zero-diagnostic entry in the per-file annotation probe.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 192 → 176 occurrences, 24 → 23
files, cast 95 → 80, type-argument 62 → 61, bare 35 → 35, one entry
deleted and four reduced, with no added or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 5. Fold import cleanup and formatting into the same task

`tool_mocks.py` loses the `typing.Any` import in the same task as the
annotation change that makes it unused, and `ruff format` runs on
`test_canvas.py` where six shortened expressions collapse onto single
lines, so `F401` and `ruff format --check` cannot fail a partially
applied group.

## Risks / Trade-offs

- [Removing casts could expose ty diagnostics in later edits.]
  → That is the gate and ty's enforced rules doing their job; the joint
  full-copy check shows the current tree is clean.
- [Cross-file effects can hide until the real tree is edited.] → Each
  task group runs `ty check .` on the real tree; the final gates repeat.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for one deletion and four decreases only, and confirm the exact
  counts above.
- [This is the last mechanical ratchet.] → Record the designed
  alternatives explicitly so the next change starts from a decision
  rather than another probe.

## Migration Plan

- Land deletions, the annotation change, cleanup and the lowered
  baseline in one reviewable sequence; rollback is reverting them and
  running `--update` again.
- Deferred designed work: `window_contract.py` typing (35 bare
  attributes; 20 diagnostics with `object`, zero with `gi.repository`
  types that resolve to `Unknown`), an options payload
  `TypedDict`/Protocol (60 `dict[str, Any]` annotations, 365
  diagnostics for a bare `object` sweep), and the `MagicMock` sweep
  (a suppression in disguise).

## Open Questions

- Which designed change comes next: `window_contract.py` typing or the
  options payload type. A future change; it does not alter this approach
  or the task breakdown.
