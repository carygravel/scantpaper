# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 211 occurrences in 25 files: 99 cast, 77
  type-argument, 35 bare. Cast targets are 71 bare `Any`, 24
  `dict[str, Any]`, 3 `dict[str, dict[str, Any]]` and 1
  `tuple[Profile, Any]`. Annotation shapes are 60 `dict[str, Any]`,
  35 `Any`, 7 `list[Any]`, 4 `list[dict[str, Any]]`, 4
  `dict[str, Any] | None`, 1 `defaultdict[str, Any]` and 1
  `dict[str, dict[str, Any]]`.
- The previous change showed that scratch copies with
  `--extra-search-path` resolve cross-file imports against the unmodified
  repository, hiding `OptionLike` and invariance effects. Verification
  here uses a **full copy of `src/scantpaper`** plus a `ty.toml`
  replicating `[tool.ty]` (`all = "error"` minus `missing-attribute`
  and `missing-union-attribute`), with `--extra-search-path` pointing
  into that copy. The untouched copy passes `ty check` with zero
  diagnostics.
- Independent sweeps on full copies: nested-dict cast targets →
  `dict[str, dict[str, object]]` gives **0** diagnostics;
  `list[Any]` annotations → `list[object]` gives 3; the
  `tuple[Profile, Any]` cast → `tuple[Profile, object]` gives 1;
  35 `window_contract.py` bare attributes → `object` gives 20 in
  four mixins; `dict[str, Any]` annotations → `dict[str, object]`
  gives 365. The `MagicMock` sweep of bare casts gives ~17 real
  diagnostics (25 in the crude probe, including import-insertion
  syntax errors) but casts real objects to a mock type.
- The combined candidate copy passes `ty check` with zero diagnostics
  and `ruff format --check` on all five touched files. The gate's own
  `count_file` projects 211 → 201 occurrences in 24 files: cast
  99 → 96, type-argument 77 → 70, bare 35 → 35; one entry
  (`frontend/image_sane.py`) disappears and three shrink
  (`unpaper.py`, `tests/test_bboxtree.py`, `window_contract.py`).
- `frontend/image_sane.py` loses its last `Any` name use, so its
  `typing.Any` import must go (ruff `F401`). `tests/test_bboxtree.py`
  keeps its import because its five `cast("Any", ...)` targets are
  forward references (ruff `F821` / ty `unresolved-reference`).
- No executable statements are added: the two new casts live inside
  existing return and assignment statements. `dev/check_test_coverage.py`
  requires zero unexecuted statements and ratchets partial branches at
  73 (test) and 164 (shipped).

## Goals / Non-Goals

**Goals:**

- Lower the baseline by 10 occurrences with honest types, no
  suppressions, no new dependencies and no behaviour change.
- Verify cross-file effects with a full-copy ty check before any edit,
  then again on the real tree.
- Keep the baseline diff provably downward-only.

**Non-Goals:**

- The 66 remaining test-only bare casts, the 35 bare
  `window_contract.py` attributes, the 24 `dict[str, Any]` cast
  targets, the 60 `dict[str, Any]` annotations, and the
  `tuple[Profile, Any]` site in `test_dialog_scan.py`.
- Any change to `dev/check_explicit_any.py`, its CI steps, the ruff
  `ignore` list or the ty rule blacklist.

## Decisions

### 1. Verify on a full-repo copy, not scratch files

Scratch files plus `--extra-search-path` to the real `src/` resolve
imports against the unmodified modules, which is why the last ratchet
needed two mid-apply corrections. A copy of `src/scantpaper` with its
own `ty.toml` makes every cross-file import see the candidate edits.

### 2. Honest concrete list and dict types

- `unpaper.py:529,559,617`: `dict[str, dict[str, object]]` — the
  values are only iterated for keys or indexed for widget values.
- `tests/test_bboxtree.py:1460,1471,1502,1537`: `list[object]` — the
  bbox trees are passed through `Bboxtree`, not narrowed.
- `window_contract.py:44`: `list[list[str] | str]` — the tests assign
  both `["tesseract"]` and `[["tesseract", "Tesseract"]]`, and
  `scan_menu_item_mixins.py:381` reads `self._ocr_engine[0][0]`;
  `list[object]` would make that `not-subscriptable`.
- `window_contract.py:63`: `list[object]` — matches the
  `_DiscoveryWindow` stub's `list[object]` in
  `test_crash_recovery_lifecycle.py`. `list[TextIO]` was tried and
  caused `incompatible-attribute-override` in that stub.
- `frontend/image_sane.py:183`: `list[object]` plus
  `cast("list[object]", ...)` for the `Unknown` SANE return; without
  the cast ty reports `unsound-return`.
- `session_mixins.py:156`: `cast("list[object]", cast("object", locks))`
  bridges `list` invariance; `list[TextIO]` is disjoint from
  `list[object]`, so a direct cast fails `disjoint-cast`. This mirrors
  the `scan_mocks.py` pattern from the previous ratchet.

Alternatives considered:

- `cast("MagicMock", ...)` sweep (211 → ~145). Rejected: a suppression
  in disguise for real threads, GTK loops and pixel-access objects.
- `object` for all `window_contract.py` attributes. Rejected: 20
  diagnostics needing real widget/protocol types; a later change.
- `dict[str, object]` for the 60 remaining `dict[str, Any]`
  annotations. Rejected: 365 diagnostics; the options payload is
  genuinely gradual today.

### 3. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 211 → 201 occurrences, 25 → 24
files, cast 99 → 96, type-argument 77 → 70, bare 35 → 35, one entry
deleted and three reduced, with no added or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 4. Fold the import cleanup into the same task

`frontend/image_sane.py` loses the `typing.Any` import in the same task
as the annotation change that makes it unused, so `F401` cannot fail a
partially applied group; `test_bboxtree.py` keeps its import.

## Risks / Trade-offs

- [`list[list[str] | str]` is narrower than today's `list[Any]`.]
  → Both shapes are exercised by existing tests, and ty's enforced
  checks catch any new shape that does not fit.
- [A no-`Any` double cast in `session_mixins.py` is verbose.] → It is a
  static assertion with no runtime effect and matches the established
  `scan_mocks.py` pattern.
- [Cross-file effects can still hide until the real tree is edited.]
  → Each task group runs `ty check .` on the real tree, and the final
  gates repeat it.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for decreases/removals only and confirm the exact counts.

## Migration Plan

- Land edits, import cleanup and the lowered baseline in one
  reviewable sequence; rollback is reverting them and running
  `--update` again.
- Deferred sites: the `tuple[Profile, Any]` cast (one diagnostic, needs
  a concrete cast), the 66 test-only bare casts, the 35 bare
  `window_contract.py` attributes (20 diagnostics) and the options
  payload (365 diagnostics).

## Open Questions

- Whether to start the larger `window_contract.py` typing change next,
  or continue with smaller verified clusters. A future change; it does
  not alter this approach or the task breakdown.
