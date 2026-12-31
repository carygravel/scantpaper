# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 73 occurrences in 20 files: 38 cast, 35
  type-argument, 0 bare. A full copy of `src/scantpaper` plus a
  `ty.toml` replicating `[tool.ty]` (`all = "error"` minus
  `missing-attribute` and `missing-union-attribute`) is ty-clean before
  any edit.
- Six per-site strategies are exhausted: 23 bare-cast deletions → 0;
  23 `cast("object", ...)` swaps → 0; 15 `dict[str, object]` and 15
  `Mapping[str, object]` cast swaps → 0; 33 `dict[str, object]` and 33
  `Mapping[str, object]` annotation swaps → 0. The two non-`dict`
  annotation shapes (`defaultdict[str, Any]`,
  `dict[str, dict[str, Any]]`) give 20 and 7 diagnostics when changed
  to `object` forms. A blanket `dict[str, Any]` → `dict[str, object]`
  sweep gives 348 diagnostics; a single global 460-key `TypedDict`
  probe gives 892 (283 unknown-key, 88 syntax, 170 argument-type).
- The remaining cast targets are 23 bare `Any` (test fixtures) and 15
  `dict[str, Any]`. The 15 that this change targets are all thread
  request/response payload assertions:
  - `document.py` 185, 414, 445 (`response.info["row"]`,
    `["selection"]`, `["snapshot"]`).
  - `file_menu_mixins.py` 749, 778, 945
    (`response.request.args[0]["path"]`).
  - `importthread.py` 337, 420, 499, 600
    (`request.args[0]` as `args` with keys `dir`, `info`, `first`,
    `last`, `password`, `pidfile`).
  - `page.py` 1013 (`options["options"]` as `opts` with keys
    `compression`, `downsample`, `downsample dpi`, `quality`).
  - `savethread.py` 695, 828, 991 (`request.args[0]` as `args` /
    `options` with keys `dir`, `list_of_pages`, `options`, `path`,
    `pidfile`, `command`, `metadata`, `page`, `pages`,
    `post_save_hook`, `user-password`).
  - `tests/test_user_defined.py` 219 (`response.info["info"]`).
- `Request.args` is `tuple[object, ...]` (`basethread.py:54`) and
  `Response.info` is `object`, so a cast at these boundaries is
  genuinely required. Naming a TypedDict as the cast target replaces the
  `Any` escape hatch with a declared key/value contract that ty can
  check; ultimately the payloads stay plain dicts at runtime.
- A probe replacing those 15 targets with four `TypedDict`s whose
  fields were all typed `object` gives **103** diagnostics (41
  `invalid-argument-type`, 31 `not-subscriptable`, 18
  `unsupported-operator`, 11 `no-matching-overload`, 1 `not-iterable`,
  1 `unsound-return`). Fields therefore need precise types derived from
  consumers (`str`, `int`, `bool`, `list`, `dict`, callable types), with
  `object` only where a value is genuinely heterogeneous and a narrow
  cast at the use site.
- The gate's own `count_file` projects 73 → 58 occurrences in 20 → 19
  files: cast 38 → 23, type-argument 35 → 35, bare 0 → 0.
  `tests/test_user_defined.py` disappears; `document.py` 3 → 0 cast,
  `file_menu_mixins.py` 4 → 1, `importthread.py` 5 → 1, `page.py` 1 → 0
  and `savethread.py` 4 → 1 (their remaining entries are the bare
  casts and type-arguments deferred to later changes).
- No executable statements are added by typing-only declarations; narrow
  casts are expressions inside existing statements.
  `dev/check_test_coverage.py` requires zero unexecuted statements and
  ratchets partial branches at 73 (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Replace the 15 `Any` payload cast targets with a declared, checked
  payload contract and keep `ty check .` clean with no new `Any`,
  suppressions, dependencies or behaviour changes.
- Verify the shape on a full copy before editing, and keep the baseline
  diff downward-only.

**Non-Goals:**

- The 23 remaining bare casts in test fixtures, the 35 type-argument
  annotation sites (`dict[str, Any]` config/options annotations),
  the `MagicMock` sweep, and any change to
  `dev/check_explicit_any.py`, its CI steps, the ruff `ignore` list or
  the ty rule blacklist.

## Decisions

### 1. Per-domain `TypedDict`s, `total=False`

Four small types (`ResponseInfo`, `SaveOptions`, `ImportOptions`,
`SubOptions`) match the observed key sets. `total=False` reflects that
every request supplies only a subset of keys; keys that are not Python
identifiers (`downsample dpi`, `user-password`) use functional
`TypedDict` syntax. Alternatives considered and rejected:
- One global payload type: 892 diagnostics in the probe.
- A `PayloadValue` union behind `Mapping[str, PayloadValue]`: still
  requires narrowing at nearly every consumer, and the union would
  have to include `object` to cover callbacks, collapsing the gain.
- A `Protocol` with typed `__getitem__`: cannot express per-key value
  types, so it degenerates to the same `object` problem.

### 2. Precise field types, narrow casts only where heterogeneous

The 103-diagnostic probe proves `object`-valued fields are not enough.
Field types come from how each key is consumed; where a value is truly
polymorphic (nested `options`, `metadata`, callbacks), keep `object`
and use a narrow cast at the use site, never `Any`.

### 3. Verify with a full-repo copy before editing

Scratch files resolve cross-file imports against the unmodified repo.
The candidate `payload.py` plus the converted cast targets must pass
`ty check` on a full copy before the same edits land on the real tree;
each task group repeats `ty check .` there.

### 4. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 73 → 58 occurrences, 20 → 19 files,
cast 38 → 23, type-argument 35 → 35, bare 0 → 0, one entry deleted
and five reduced, with no added or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

## Risks / Trade-offs

- [TypedDict key churn as new keys appear.] → The four types are scoped
  to the observed domain; a new key is a deliberate, reviewable edit
  that ty's `invalid-typed-dict-key` rule will surface.
- [Narrow casts could proliferate at use sites.] → Cap them at sites
  justified by the 103-diagnostic probe; precise field types first.
- [Cross-file effects can hide until the real tree is edited.] → Full
  copy verification plus `ty check .` after each edit and in the gates.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for one deletion and five decreases only, and confirm the exact
  counts.
- [This is one designed increment, not the whole payload surface.] →
  Accepted; the config/options annotation domain and test fixture casts
  are recorded as follow-ups.

## Migration Plan

- Land `payload.py`, the 15 cast-target conversions, narrow casts and
  the lowered baseline in one reviewable sequence; rollback is reverting
  them and running `--update` again. No runtime behaviour ships.
- Later increments address the `dict[str, Any]` annotation domain and
  the remaining bare casts in test fixtures.

## Open Questions

- Which payload domain comes next (config/options annotations or test
  fixture casts). A future decision; it does not alter this approach or
  the task breakdown.
