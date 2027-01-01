# Design

## Context

See `proposal.md` — Why. Measured state shaping the approach:

- Baseline: 35 occurrences in 9 files (0 cast, 35 type-argument, 0 bare).
  A full copy of `src/scantpaper` plus a `ty.toml` replicating `[tool.ty]`
  (`all = "error"` minus `missing-attribute` and
  `missing-union-attribute`) is ty-clean before any edit.
- Every remaining occurrence is a `dict[str, Any]` annotation; there are
  **0** clean per-site `dict[str, object]` swaps and only one clean
  alternative in the whole domain
  (`tests/test_frontend_image_sane.py:769` → `object`).
  Joint sweeps of all 35 give 195 diagnostics (`dict[str, object]`),
  277 (`Mapping[str, object]`, including 102 `invalid-assignment` because
  these option mappings are mutated) and 125 (`Mapping[str, Any]`).
  A single 115-key `OptionsDict` TypedDict with `object` fields gives
  576 diagnostics, so one global payload type is not viable.
- The five isolated sites have the lowest per-site cost: `canvas.py:1400`
  → `dict[str, object]` (2 diagnostics), `page.py:1110,1149` →
  `dict[str, object]` (3 jointly), `doc_policy.py:210` →
  `Mapping[str, object]` (3), and
  `tests/test_frontend_image_sane.py:769` → `object` (0). Jointly they
  produce **8 diagnostics**: 6 `invalid-argument-type` and 2
  `not-subscriptable`, spread over `canvas.py` (1), `doc_policy.py` (3),
  `page.py` (3) and `tests/test_canvas.py` (1).
- Adding eight narrow casts makes that candidate **ty-clean (0
  diagnostics)** on the full copy; 5 files differ and `ruff format`
  would reformat 2 of the probe files, so formatting is part of the
  tasks. The gate's `count_file` projects 35 → 30 occurrences in
  9 → 5 files: cast 0 → 0, type-argument 35 → 30, bare 0 → 0. Four
  entries are deleted, none reduced, added or raised.
- The four annotated modules can drop their now-unused `Any` import;
  `tests/test_canvas.py` has none. `TYPE_CHECKING` imports
  (`Iterator`, `Mapping`, `TextIO`) are excluded from coverage by
  `[tool.coverage.report] exclude_lines`. The `opts` local in `page.py`
  is a new statement, so the coverage audit is a required gate.
  `dev/check_test_coverage.py` requires zero unexecuted statements and
  ratchets partial branches at 73 (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Retire the five isolated `Any` annotations with declared shapes and
  keep `ty check .` clean with no new `Any`, suppressions, dependencies
  or behaviour changes.
- Verify the shape on a full copy before editing and keep the baseline
  diff downward-only.

**Non-Goals:**

- The 30 clustered annotation sites, the `ConfigDict` class base, the
  `MagicMock` sweep, and any change to `dev/check_explicit_any.py`, its
  CI steps, the ruff `ignore` list or the ty rule blacklist.

## Decisions

### 1. Per-site shapes, not a global options type

- `canvas.py:1400` and `page.py:1110,1149` → `dict[str, object]`: the
  parameters are read and written through ordinary dicts, so invariance
  is not a problem at those call sites (one caller needs a double cast).
- `doc_policy.py:210` → `Mapping[str, object]`: callers pass
  `dict[str, str]` and other concrete dicts; `Mapping` is covariant, the
  same reasoning as the earlier four-annotation ratchet.
- `tests/test_frontend_image_sane.py:769` → `object`: `_run_with_fake`
  only forwards `scan_kwargs` with `**`, so annotate it at the gradual
  boundary and let ty narrow at the unpack site (0 diagnostics alone).

Alternatives rejected: `dict[str, object]` everywhere (195 diagnostics),
`Mapping[str, object]` everywhere (102 `invalid-assignment` on mutated
options), a single 115-key `OptionsDict` (576), and annotating with
`ConfigDict`. `ConfigDict` produces just 1 diagnostic per site only
because it is currently `class ConfigDict(dict[str, Any])`: it hides the
`Any` behind a subclass, like the declined `MagicMock` sweep. Converting
its base to `object` costs 22 diagnostics and makes `ConfigDict`
annotations worse (68+ in `window_contract.py`), so it is neither an
enabler nor part of this increment.

### 2. Eight narrow casts sized by the 8 diagnostics

- `canvas.py:1440`: `next(cast("Iterator[tuple[object, object]]", ...))`
  — the iterator's items are unpacked into two targets, so a bare
  `Iterator[object]` leaves a `not-iterable` diagnostic.
- `doc_policy.py:222,224`: `unescape_utf8(cast("str", value))` twice;
  `doc_policy.py:236`: `dt.datetime.fromisoformat(cast("str", ...))`.
- `page.py:1144`: `cast("TextIO | None", options["pidfile"])`;
  `page.py:1162,1167`: one `opts = cast("dict[str, object]",
  options["options"])` local, then `cast("str", opts["compression"])`
  for `re.search`.
- `tests/test_canvas.py:3096`: a concrete dict is passed into
  `dict[str, object]`, so use the existing double-cast pattern
  `cast("dict[str, object]", cast("object", options))` rather than a
  disjoint direct cast.

All are static assertions inside existing statements (plus the one
`opts` local); no `Any`, `noqa` or rule changes.

### 3. Full-copy verification, then a downward-only baseline

The candidate is proven on a full copy before edits land; the baseline
is re-recorded with `--update` and the diff inspected for exactly four
deletions and no added, raised or reduced entries, then a clean
`python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [Narrow casts could read as hiding errors.] → Each corresponds to one
  of the 8 probe diagnostics and uses no `Any` or suppression.
- [The `opts` local adds an executable statement.] → Full `pytest` plus
  `dev/check_test_coverage.py` are required gates; no new uncovered
  statement is accepted.
- [A `Mapping` parameter could later be mutated.] → `extract_metadata`
  only reads `info`; ty enforces the read-only contract.
- [Cross-file effects can hide until the real tree is edited.] →
  Full-copy verification plus `ty check .` after each task group.
- [A baseline edit can waive a regression.] → Assert the exact counts
  and the four-deletion-only diff.

## Migration Plan

- Land the 5 file edits and the lowered baseline as one reviewable
  sequence; rollback is reverting them and running `--update` again.
  No runtime behaviour ships.
- Later increments: per-domain TypedDicts for `savethread.py` (joint
  `SaveOptions` probe: 63 diagnostics), `unpaper.py` (33–46),
  `document.py` (14), `window_contract.py` (21–32) and `docthread.py`
  (35–41), plus the uncounted `ConfigDict` base (22).

## Open Questions

- Which clustered domain gets a TypedDict design first after this
  increment. A future decision; it does not alter this approach or the
  task breakdown.
