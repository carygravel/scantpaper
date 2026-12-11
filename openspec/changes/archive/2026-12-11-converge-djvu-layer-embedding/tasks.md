# Tasks

## 1. The DjVu payload helper

- [x] 1.1 Add `src/scantpaper/tests/test_djvu.py` with failing unit tests for
      `embed_payload()`: the payload file holds UTF-8 bytes when
      `locale.getpreferredencoding` is monkeypatched to "ascii"; a page call
      builds `select 1; set-txt <file>`; a whole-document call builds
      `set-meta <file>`; the temporary file is created in `dirname` and is the
      path passed to the command; the pidfile is forwarded to the runner; a
      non-zero status is returned rather than raised. Verify the module import
      fails before implementation.
- [x] 1.2 Implement `src/scantpaper/djvu.py` with `embed_payload()` as
      described in `design.md`, including the UTF-8 write and the
      `exec_command_run(cmd, pidfile, capture_output=True)` call. Verify 1.1
      passes, and that `ruff check src/scantpaper/djvu.py
      src/scantpaper/tests/test_djvu.py` and `ty check .` report nothing.

## 2. Embed layers and metadata from the save thread

- [x] 2.1 Add failing tests in `src/scantpaper/tests/test_savethread.py`: a
      page text layer is embedded with `set-txt` and the save's pidfile; an
      annotation layer with `set-ant`; a page with neither layer triggers no
      embedding; a stored layer that is not valid JSON is skipped with a
      warning and the save completes; a non-zero embedding status reports an
      error and no finished response; the same status with `cancel` set
      reports cancelled and neither an error nor a finished response. Verify
      the new tests fail against the current code.
- [x] 2.2 In `src/scantpaper/savethread.py`, replace
      `Page.write_image_for_djvu()`'s layer calls with the layer loop in
      `do_save_djvu()`, checking the return code before `check_cancelled()`
      and raising a complete, translatable message per layer. Move
      `_add_metadata_to_djvu()` onto `embed_payload()` with `page=None` and
      the same ordering. In `src/scantpaper/page.py`, remove
      `_add_txt_to_djvu()` and `_add_ann_to_djvu()` and their FIXME, and state
      in `write_image_for_djvu()`'s docstring that it writes the image only.
      Verify 2.1 passes.
- [x] 2.3 Update `src/scantpaper/tests/test_04_page.py`: remove the four
      `_add_*` assertions and the export-None patches, and confirm the
      remaining image-write and error tests still cover
      `write_image_for_djvu()`. Verify
      `pytest src/scantpaper/tests/test_04_page.py` passes.
- [x] 2.4 Update `test_save_djvu_metadata_run_is_checked` (and any test that
      patches `scantpaper.savethread.exec_command_run` for metadata) to assert
      that a non-zero metadata status fails the save rather than that
      `check=True` was passed. Verify the full `test_savethread.py` passes.
- [x] 2.5 Add end-to-end regression tests in
      `src/scantpaper/tests/test_121_save_djvu.py`: a text layer and metadata
      containing non-ASCII characters round trip through `djvutxt` and
      `djvused print-meta`; two saved pages whose text layers differ each
      return their own words. Verify the file passes.
- [x] 2.6 Add a `changelog.md` entry under the unreleased version covering
      non-ASCII DjVu layers and metadata, and cancellable embedding. Review
      the DjVu paragraph in `README.md` and change it only if it describes
      the old behaviour. Verify the entry renders as one bullet in the
      unreleased section.

## 3. Integration and quality gates

- [x] 3.1 Run the full `pytest` suite and confirm the 99% coverage gate
      passes with no newly uncovered or partially covered lines beyond the
      allowed `if TYPE_CHECKING:` imports.
- [x] 3.2 Run `python3 dev/check_test_coverage.py` and confirm the uncovered
      and partial counts are at or below the recorded baseline.
- [x] 3.3 Run `ruff format --check .` and `ruff check .` and confirm both are
      clean.
- [x] 3.4 Run `ty check .` and confirm there are no diagnostics.
- [x] 3.5 Run `openspec validate --changes --strict --no-interactive`,
      `openspec validate --specs --strict --no-interactive` and
      `openspec validate --archived --no-interactive`, plus
      `python3 dev/check_generated_instructions.py`, and confirm all pass.

## Workflow follow-up

- Archive the change once the project's review requirements are satisfied,
  in the same commit that ticks the last task.
- Re-run the archived validation and the generated-instructions check after
  the archive.
