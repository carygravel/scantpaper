# Design

## Context

See `proposal.md` — Why. Measured state that shapes the approach:

- The baseline holds 162 occurrences in 23 files: 66 cast, 61
  type-argument, 35 bare. All 35 bare annotations are in
  `window_contract.py`; the rest of that file's entry is 3
  `dict[str, Any]` type-arguments (`settings`, `_actions`,
  `_dependencies`).
- A full copy of `src/scantpaper` plus a `ty.toml` replicating
  `[tool.ty]` (`all = "error"` minus `missing-attribute` and
  `missing-union-attribute`) is ty-clean before any edit.
- Per-site deletion probes (51 bare casts), per-site
  `cast("dict[str, Any]"` → `dict[str, object]` swaps (15 targets) and
  per-file annotation sweeps (13 files, 1–112 diagnostics) find no clean
  candidate. There is no mechanical ratchet left.
- Changing all 35 bare annotations to `object` produces exactly **20**
  diagnostics in four mixins; using accurate `gi.repository` types
  instead produces **0** diagnostics, but GTK types resolve to `Unknown`
  under `allowed-unresolved-imports`, so that is documentation only and
  adds no enforcement. A probe assigning exact project/GTK types to all
  35 attributes produces **51** diagnostics (mock fixtures, GTK
  narrowing, `truthiness-test-of-none-union`), so a fully concrete
  contract is a much wider refactor.
- `object` is the right boundary for the contract: every assignment to
  these attributes (including test mocks) remains valid, and ty's
  enforced rules then check each *use*. `missing-attribute` and
  `missing-union-attribute` stay ignored, which is why narrowing is
  needed only at the 20 sites below.
- Projected baseline with the gate's own `count_file`: 162 → 127
  occurrences in 23 unchanged files (66 cast, 61 type-argument,
  35 → 0 bare); `window_contract.py` shrinks from
  `{"bare": 35, "type-argument": 3}` to `{"type-argument": 3}`.
- No executable statements are added by the annotation change itself;
  narrow casts at use sites are expressions inside existing statements.
  `dev/check_test_coverage.py` requires zero unexecuted statements and
  ratchets partial branches at 73 (test) and 164 (shipped).

### The 20 diagnostics to resolve

`edit_menu_mixins.py` (8):

- 149 `clear_metadata_if_empty` expects
  `Iterable[MetadataDialogLike | None]`, found `tuple[object, object]`
  — from `(self._windowi, self._windowe)`.
- 428–434 six `invalid-assignment` sites: `cycle_sane_handle`,
  `cancel_between_pages`, `allow_batch_flatbed`, `flatbed_scan_delay`,
  `ignore_duplex_capabilities` (and the `if self._windows:` narrowing)
  assigning `object` values to attributes on `~AlwaysFalsy`.
- 439 `include_time` on the narrowed `_windowi`.
- 441 `_update_list_user_defined_tools` expects
  `list[DropDown | None]`, found
  `list[object]` from `[self._pref_udt_cmbx, self._scan_udt_cmbx]`.

`file_menu_mixins.py` (6):

- 100 `clear_metadata_if_enabled` and 113 `clear_metadata_if_empty`
  expect the metadata-dialog iterable.
- 578 `no-matching-overload` for `TemporaryFile(dir=self.session, ...)`.
- 957 `invalid-assignment` of `DropDown` to `comboboxpsh` on a protocol
  narrowed `_windowi`.
- 1032 `write_config` expects `str`, found `object` (`_configfile`).
- 1038 `lockf` expects `int | HasFileno`, found `object` (`_lockfd`).

`scan_menu_item_mixins.py` (2):

- 166 `_update_postprocessing_options_callback` expects
  `SaneScanDialog`, found `~None`.
- 623 `_flatbed_source_active` expects `SaneScanDialog | None`, found
  `object` (`_windows`).

`session_mixins.py` (4):

- 430–431 `page_width` / `page_height` assignments of `Unknown` to
  attributes on `~None` (`_windowc`).
- 581, 588 `LayerEditor.__init__` expects `ImageView`, found `object`
  (`view`).

## Goals / Non-Goals

**Goals:**

- Retire all 35 bare `Any` annotations with an honest, enforced
  contract and zero new suppressions, `Any`, dependencies or behaviour
  changes.
- Resolve the 20 diagnostics with the narrowest accurate type or cast
  at each use site; verify on a full copy before and after editing.
- Keep the baseline diff downward-only and verifiable by exact counts.

**Non-Goals:**

- The 60 `dict[str, Any]` annotations, 15 `dict[str, Any]` cast
  targets, and 51 bare casts in other files.
- Changing ruff's `ignore` list, ty's rule blacklist,
  `allowed-unresolved-imports`, or `dev/check_explicit_any.py` and its
  CI steps.
- Replacing test mocks with real widgets or redesigning the mixins.

## Decisions

### 1. `object` plus narrow use-site fixes

`object` accurately describes attributes that can hold GTK widgets,
temporary directories, dialogs and test mocks. It forces narrowing at
the 20 sites ty flags, which is the actual safety gain. A
`gi.repository` annotation would be accurate as documentation but
ty sees `Unknown`, so it enforces nothing and reverses decisions
recorded in earlier ratchet designs.

### 2. Fix diagnostics at the use site, not by loosening the contract

Use existing project protocols (`MetadataDialogLike` in
`window_state.py`), concrete classes (`DropDown`, `ImageView`,
`SaneScanDialog`), and narrow casts where ty cannot see through a
GTK-derived `Unknown`. Do not reintroduce `Any`, add `noqa`, or add a
ty rule to the blacklist.

### 3. Re-record with `--update`, then inspect the diff

`python3 dev/check_explicit_any.py --update` writes sorted JSON from the
current tree. Verification asserts: 162 → 127 occurrences, 23 files
unchanged, cast 66 → 66, type-argument 61 → 61, bare 35 → 0, one entry
reduced, and no added, deleted or raised entry. A clean
`python3 dev/check_explicit_any.py` then exits 0 with no `[RATCHET]`
advisory.

### 4. Verify with a full-repo copy before editing

Scratch files resolve cross-file imports against the unmodified repo.
A full copy with the annotation change and the candidate fixes must
pass `ty check` before the same edits land on the real tree; each task
group repeats `ty check .` there.

## Risks / Trade-offs

- [`object` cannot catch a wrong widget type on assignment.] → True;
  the enforced gain is at the 20 use sites. Fully concrete annotations
  were probed and produce 51 diagnostics, which is a separate, wider
  refactor.
- [Narrow casts could proliferate at use sites.] → Cap them at the 20
  enumerated sites and prefer existing protocols/classes; every extra
  cast must be justified by a diagnostic in the list.
- [Cross-file effects can hide until the real tree is edited.] → Full
  copy verification plus per-group `ty check .` on the real tree.
- [A baseline edit can waive a regression.] → Inspect the `--update`
  diff for one decrease only and confirm the exact counts.
- [GTK `Unknown` limits what ty can prove.] → Accepted; this change
  does not pretend to type the GTK surface, only the contract's
  gradual boundary.

## Migration Plan

- Land the annotation change, the 20 narrow fixes, import cleanup and
  the lowered baseline in one reviewable sequence; rollback is
  reverting them and running `--update` again.
- After this, the remaining designed work is the options payload
  `TypedDict`/Protocol (60 `dict[str, Any]` annotations, 356
  diagnostics for a bare `object` sweep).

## Open Questions

- Whether the options payload design or the remaining 51 bare casts
  comes next. A future change; it does not alter this approach or the
  task breakdown.
