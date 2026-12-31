# Tasks

## 1. Shipped fixture and helper casts

- [x] 1.1 Retype `src/scantpaper/conftest.py:271` as
      `Callable[..., object]` and `:895` as
      `dict[tuple[int, int], tuple[int, int, int]]`; add any needed
      `TYPE_CHECKING` import and drop the now-unused `Any` import. Verify
      `ruff check`, `ruff format --check` on the file, `ty check .` and
      `pytest -m "not integration"` are clean.
- [x] 1.2 Retype `src/scantpaper/file_menu_mixins.py:265` as `ConfigDict`,
      add the `TYPE_CHECKING` import from `scantpaper.config` and drop the
      unused `Any` import. Verify `ruff check`, `ruff format --check` on
      the file, `ty check .` and `pytest -m "not integration"` are clean.
- [x] 1.3 Replace the three `**cast("Any", kwargs)` forwarding sites with
      call-through casts: `helpers.py:377`
      (`Callable[..., subprocess.Popen[str]]`), `importthread.py:60` and
      `savethread.py:287`
      (`Callable[..., subprocess.CompletedProcess[str]]`); add the
      `Callable` type-only import in `importthread.py` and remove now-unused
      `Any` imports. Verify `ruff check`, `ruff format --check` on the
      three files, `ty check .` and `pytest -m "not integration"` are clean.

## 2. Test fixture casts

- [x] 2.1 Annotate `expected` as `list[dict[str, object]]` in
      `src/scantpaper/tests/test_bboxtree.py` and delete the five casts
      at 915–919; retype `tests/test_canvas.py:678` as `_CanvasRoot` and
      the four `tests/test_conftest_helpers.py` sites as `pytest.Config`
      via `cast("object", config)`; drop unused `Any` imports. Verify
      `ruff check`, `ruff format --check` on the three files,
      `ty check .` and `pytest -m "not integration"` are clean.
- [x] 2.2 Retype `tests/test_docthread.py:1478,1497,1523,1532` with the
      two pixel dict types, `tests/test_document.py:1776` as
      `ResponseInfo` and `tests/test_layer.py:1299,1302` as
      `Callable[..., object]` / `Request` via `cast("object", None)`; add
      the needed `TYPE_CHECKING` imports and drop unused `Any` imports.
      Verify `ruff check`, `ruff format --check` on the three files,
      `ty check .` and `pytest -m "not integration"` are clean.
- [x] 2.3 Verify `python3 dev/check_explicit_any.py` reports 35
      occurrences in 9 files with only `[RATCHET]` advisories for the
      affected files, no `[FAIL]`, and that `git diff --stat` shows only
      the 11 edited modules so far.

## 3. Baseline and quality gates

- [x] 3.1 Run `python3 dev/check_explicit_any.py --update` and inspect the
      diff: verify 58 → 35 occurrences, 19 → 9 files, 23 → 0 cast,
      35 type-argument and 0 bare unchanged, ten entries deleted and
      `savethread.py` reduced 12 → 11, with no added or raised entry.
      Verify a clean `python3 dev/check_explicit_any.py` exits 0 with no
      `[RATCHET]` advisory.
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
