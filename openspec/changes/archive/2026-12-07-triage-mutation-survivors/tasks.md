# Tasks

## 1. Simplify crop clipping

- [x] 1.1 Replace `_crop_axis`'s four-branch clipping chain in
  `src/scantpaper/bboxtree.py` with the equivalent clamp form
  `max(text1, crop1) - crop1, min(text2, crop2) - crop1`, keeping the initial
  no-overlap guard. Delete the now-dead `# gremlin: pardon[equivalent]`
  comment. Verify with `pytest src/scantpaper/tests/test_75_bboxtree.py` and
  confirm the existing boundary cases (`_crop_axis(0, 0, 0, 0)`,
  `_crop_axis(5, 10, 0, 10)`, `_crop_axis(0, 2, 2, 10)`) still pass.

- [x] 1.2 Remove the redundant `len(boxes) > 0` guard from
  `_prune_empty_branches`; the enclosing `while` loop already guarantees a
  non-empty list. Verify with
  `pytest --no-cov src/scantpaper/tests/test_75_bboxtree.py`.

## 2. Cover the lossless default

- [x] 2.1 Keep the `_saw_lossless_image = False` default in
  `src/scantpaper/savethread.py` and add an assertion to
  `test_save_pdf_cancelled_during_text_embed_raises` that the patched
  `_embed_text_layer` receives `has_lossless=False`; the default is read when
  `_assemble_pdf` is stubbed. Verify the test fails when the default becomes
  `True` and passes otherwise, and run
  `pytest --no-cov src/scantpaper/tests/test_savethread.py`.

## 3. Close the save-path assertion gaps

- [x] 3.1 Add a test that assembles a page whose `text_layer` is `None` and
  asserts no `*_ocr_hocr.hocr` or `*_hocr.json` sidecar is written to the
  output directory. Verify the test fails when the guard in `_assemble_pdf`
  is changed from `and` to `or`, and passes otherwise.

- [x] 3.2 Extend the oversized-output test (or add a sibling) so the estimate
  is exactly `_2GIB`, and assert the `RuntimeError` is raised. Verify the test
  fails when `>=` becomes `>` and passes otherwise.

- [x] 3.3 Strengthen `test_user_defined_batch_no_changes` to assert that an
  empty stderr emits no `{"type": "message", ...}` response. Verify the test
  fails when `!= ""` becomes `== ""` and passes otherwise.

- [x] 3.4 Add a direct test that `_restore_inline_bilevel_g4` returns `False`
  for a blank page with no inline bilevel image. Verify the test fails when the
  initial `changed = False` becomes `True` and passes otherwise.

- [x] 3.5 Assert the progress fraction in `test_savethread_progressbar_basic`
  (0.5 after `update(n=5)` on a total of 10, 0.8 after `update(completed=8)`).
  Verify the test fails when `/` becomes `*` and passes otherwise.

## 4. Integration verification

- [x] 4.1 Run `pytest` and confirm the full suite passes, including the new
  tests; confirm the coverage gate still passes (99%).

- [x] 4.2 Run `ruff check .`, `ruff format --check .` and `ty check .` using the
  pinned versions and confirm no diagnostics.

- [x] 4.3 Run `python3 dev/run_mutations.py --target src/scantpaper/bboxtree.py`
  and `--target src/scantpaper/savethread.py` in the pinned mutation environment
  and confirm the reported survivors (seven from the issue plus the two found on
  the current tree) are gone with no new survivors.

## Workflow follow-up

- Run `openspec validate --changes --strict --no-interactive` before pushing.
- Archive the change in the commit that ticks the last task, once review is
  satisfied.
