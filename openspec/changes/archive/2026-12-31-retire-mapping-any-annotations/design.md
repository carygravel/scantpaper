# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 105 occurrences in 23 files: 66 cast, 39
  type-argument, 0 bare. A full copy of `src/scantpaper` plus a
  `ty.toml` replicating `[tool.ty]` (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`) is ty-clean before
  any edit.
- All earlier per-site strategies are exhausted on this tree:
  51 bare-cast deletions → 0 individually redundant; 15
  `cast("dict[str, Any]"` → `dict[str, object]` swaps → 0 clean;
  37 `dict[str, Any]` → `dict[str, object]` annotation swaps → 0 clean.
  The blanket annotation sweep still gives 356 diagnostics, and the
  dishonest `MagicMock` sweep 4.
- `dict` is invariant in its value type, which is why the earlier
  annotation sweeps failed: callers pass `dict[str, str]` and
  `dict[str, datetime | str]` to parameters that would become
  `dict[str, object]`. `Mapping` from `collections.abc` is covariant,
  so `Mapping[str, object]` accepts those callers while still typing
  values as `object` rather than `Any`.
- A per-site probe of the 37 single-line `dict[str, Any]` annotations
  with `Mapping[str, object]` found exactly 4 individually clean
  sites, and applying all 4 jointly gives **zero** ty diagnostics:
  `document.py:298`, `page.py:1008`, `savethread.py:1224` and
  `savethread.py:1437` (the `prepare_output_metadata` parameter
  deferred twice already). A matching per-site probe of the 15
  `cast("dict[str, Any]", ...)` targets with `Mapping[str, object]`
  gives 0 clean sites — those consumers need mutation.
- Import and formatting work verified on the full copy:
  - `document.py`: add `Mapping` to the existing
    `from collections.abc import Callable, Iterator` line inside
    `if TYPE_CHECKING:`.
  - `page.py`: add `TYPE_CHECKING` to `from typing import ...` and a
    new `if TYPE_CHECKING:` block with
    `from collections.abc import Mapping`.
  - `savethread.py`: add `Mapping` to the existing
    `from collections.abc import Callable, Generator, Sequence` line
    inside `if TYPE_CHECKING:`.
  `ruff check --fix` sorts the resulting import blocks (`I001`), and
  `ruff format` wraps the two longer signatures. The final copy passes
  `ty check` with zero diagnostics, the three changed files are ruff
  clean, and all 161 files are formatted with no `F401`/`TC` findings.
- The gate's own `count_file` projects 105 → 101 occurrences in 23
  unchanged files: cast 66 → 66, type-argument 39 → 35, bare 0 → 0;
  `document.py` 8 → 7, `page.py` 3 → 2 and `savethread.py` 13 → 11,
  with no added, deleted or raised entry.
- No executable statements are added: the edits are annotations,
  type-only imports and formatting. `dev/check_test_coverage.py`
  requires zero unexecuted statements and ratchets partial branches at
  73 (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by four occurrences with honest covariant
  annotations, no new casts, suppressions, dependencies or behaviour
  changes.
- Complete the deferred `prepare_output_metadata` parameter without
  its test cast.
- Verify each site individually and jointly before editing.

**Non-Goals:**

- The other 33 `dict[str, Any]` annotations, the 15 `dict[str, Any]`
  cast targets, the 51 bare casts, and the payload design.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Covariant `Mapping[str, object]` for read-only parameters

All four sites only read their mapping (`options.get`, `in`, indexing),
so a read-only view is the accurate type. A blanket `Mapping` sweep of
cast targets was probed and rejected: those consumers mutate.

### 2. Type-only imports, placed by ruff's rules

`Mapping` is used only in lazy annotations, so `TC003` requires it in
`if TYPE_CHECKING:`. Doing that explicitly — then `ruff check --fix`
for `I001` — avoids F401/TC drift; `ruff format` in the same task
keeps `ruff format --check` green.

### 3. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 105 → 101 occurrences, 23 files
unchanged, cast 66 → 66, type-argument 39 → 35, bare 0 → 0, three
entries reduced, and no added, deleted or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 4. Verify with a full-repo copy before editing

Scratch files resolve cross-file imports against the unmodified repo.
The full-copy joint check plus per-task `ty check .` on the real tree
keep the claim grounded.

## Risks / Trade-offs

- [`Mapping` forbids mutation.] → Accurate here; ty's enforced rules
  verify all four consumers, and a mutation attempt would be caught.
- [Import placement can violate `TC003`/`F401`/`I001`.] → Use the
  existing `TYPE_CHECKING` blocks (or add one in `page.py`) and run
  `ruff check --fix` plus `ruff format` in the same task.
- [Cross-file effects can hide until the real tree is edited.] → Full
  copy verification plus `ty check .` after each edit and in the gates.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for three decreases only and confirm the exact counts.

## Migration Plan

- Land annotations, imports, formatting and the lowered baseline in
  one reviewable sequence; rollback is reverting them and running
  `--update` again.
- After this, the remaining work is designed: an options payload
  `TypedDict`/Protocol (356 diagnostics for a blanket `object` sweep).

## Open Questions

- When to start the payload design, or whether to probe other
  covariant shapes first. A future decision; it does not alter this
  approach or the task breakdown.
