# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 107 occurrences in 23 files: 66 cast, 41
  type-argument, 0 bare. A full copy of `src/scantpaper` plus a
  `ty.toml` replicating `[tool.ty]` (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`) is ty-clean before
  any edit.
- All probes were rerun on the current tree: the 51 bare-cast deletion
  sites give 0 individually redundant results, the 15
  `cast("dict[str, Any]"` → `dict[str, object]` swaps give 0 individually
  clean results, and per-file annotation sweeps have no clean file.
- A per-site annotation probe of the 39 single-line `dict[str, Any]`
  annotations found exactly 2 individually clean replacements, both
  **return** annotations on lines that also carry a parameter
  annotation:
  - `doc_policy.py:210`, `extract_metadata`: return at columns 46–60.
    Replacing the parameter annotation instead (27–41) produces 14
    diagnostics (`unescape_utf8` and `date.fromisoformat` expect `str`,
    and two tests pass `dict[str, str]`).
  - `savethread.py:1437`, `prepare_output_metadata`: return at
    columns 69–83. Replacing the parameter annotation instead (50–64)
    produces 1 diagnostic at `test_savethread.py:1475`
    (`dict[str, datetime | str]` is not `dict[str, object]`).
- Replacing only the two return annotations jointly gives **zero** ty
  diagnostics, no `ruff format` changes (all 161 files formatted), and
  no `F401`/`F821`/`TC` findings. No new casts are needed.
- The gate's own `count_file` projects 107 → 105 occurrences in 23
  unchanged files: cast 66 → 66, type-argument 41 → 39, bare 0 → 0;
  `doc_policy.py` shrinks 2 → 1 and `savethread.py` 14 → 13, with no
  added, deleted or raised entry.
- The remaining wall: a blanket `dict[str, Any]` → `dict[str, object]`
  sweep still gives 356 diagnostics, and the `MagicMock` sweep of the
  51 bare casts gives 4 diagnostics (numerically easy but a suppression
  in disguise).
- No executable statements are added: the edits are two annotation
  string changes. `dev/check_test_coverage.py` requires zero unexecuted
  statements and ratchets partial branches at 73 (test) and 164
  (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by two occurrences with honest `object` return
  types, no new casts, suppressions, dependencies or behaviour changes.
- Resolve the deferred `prepare_output_metadata` site from the previous
  change without the test cast that a whole-line replacement needs.

**Non-Goals:**

- The parameter annotations on both lines, the other 37
  `dict[str, Any]` annotations, the 15 `dict[str, Any]` cast targets,
  the 51 bare casts, and the payload design.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Return annotation only, not the whole line

Both sites have two `dict[str, Any]` annotations on one line. The
parameter side is where `dict` invariance bites (callers pass
`dict[str, str]` and `dict[str, datetime | str]`); the return side is
clean because consumers do not narrow the values. A text-wide replace on
the line would be wrong; edit only the return annotation span.

### 2. `dict[str, object]` where it is accurate

At these two returns ty's enforced rules verify that no consumer needs
`Any` values. Leaving the parameters as `Any` preserves the gradual
boundary where callers genuinely pass heterogeneous concrete dicts.

### 3. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 107 → 105 occurrences, 23 files
unchanged, cast 66 → 66, type-argument 41 → 39, bare 0 → 0, two
entries reduced, and no added, deleted or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 4. Verify with a full-repo copy before editing

Scratch files resolve cross-file imports against the unmodified repo.
The full-copy joint check plus per-task `ty check .` on the real tree
keep the claim grounded.

## Risks / Trade-offs

- [A two-occurrence ratchet is small overhead for a whole change.] →
  Accepted; this closes the last per-site-verified sites and records the
  payload-design decision explicitly.
- [Cross-file effects can hide until the real tree is edited.] → Full
  copy verification plus `ty check .` after each edit and in the final
  gates.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for two decreases only and confirm the exact counts.

## Migration Plan

- Land both annotation changes and the lowered baseline in one
  reviewable sequence; rollback is reverting them and running
  `--update` again.
- After this, the remaining work is designed: an options payload
  `TypedDict`/Protocol (356 diagnostics for a blanket `object` sweep),
  with the `MagicMock` sweep explicitly declined.

## Open Questions

- When to start the payload design. A future decision; it does not
  alter this approach or the task breakdown.
