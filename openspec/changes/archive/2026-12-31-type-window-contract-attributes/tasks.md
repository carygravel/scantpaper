# Tasks

## 1. Contract annotation

- [x] 1.1 Replace the 35 bare `: Any = None` annotations in
      `src/scantpaper/window_contract.py` with `: object = None`, keeping
      the `Any` import for the three `dict[str, Any]` entries. Verify a
      full-copy `ty check` reports exactly the 20 diagnostics enumerated
      in `design.md`, `ruff check` and `ruff format --check` on the file
      are clean, and `python3 dev/check_explicit_any.py` reports 127
      occurrences with only a `[RATCHET]` advisory for
      `window_contract.py`.

## 2. Narrow use-site fixes

- [x] 2.1 Resolve the 8 diagnostics in `edit_menu_mixins.py` (149,
      428–434, 439, 441) with `MetadataDialogLike`, `DropDown` and
      narrow casts; add only type-only imports under `TYPE_CHECKING`.
      Verify `ty check .` reports no diagnostics from that file,
      `ruff check`, `ruff format --check` on it and
      `pytest -m "not integration"` are clean.
- [x] 2.2 Resolve the 6 diagnostics in `file_menu_mixins.py` (100,
      113, 578, 957, 1032, 1038). Verify `ty check .` reports no
      diagnostics from that file, `ruff check`, `ruff format --check` on
      it and `pytest -m "not integration"` are clean.
- [x] 2.3 Resolve the 2 diagnostics in `scan_menu_item_mixins.py`
      (166, 623). Verify `ty check .` reports no diagnostics from that
      file, `ruff check`, `ruff format --check` on it and
      `pytest -m "not integration"` are clean.
- [x] 2.4 Resolve the 4 diagnostics in `session_mixins.py` (430, 431,
      581, 588). Verify a full `ty check .` is clean with zero
      diagnostics, `ruff check` and `ruff format --check .` are clean,
      and no `Any`, `noqa` or ty rule blacklist entry was added.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 162 → 127 occurrences, 23 files unchanged, 66 cast
      and 61 type-argument unchanged, 35 → 0 bare, one entry reduced,
      and no added, deleted or raised entry. Verify a clean
      `python3 dev/check_explicit_any.py` exits 0 with no `[RATCHET]`
      advisory.
- [x] 3.2 Run the full `pytest` suite and then
      `python3 dev/check_test_coverage.py`; confirm the 99% coverage gate
      passes, zero unexecuted statements, and partial branches at the 73
      and 164 baselines.
- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
      confirm all are clean.
- [x] 3.4 Run `openspec validate --specs --strict --no-interactive`,
      `openspec validate --archived --no-interactive`,
      `openspec validate --changes --strict --no-interactive`,
      `python3 dev/check_generated_instructions.py` and
      `python3 dev/check_change_archive.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied, in
  the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.
