# Tasks

## 1. Palette helper and constants

- [x] 1.1 Add the shared palette constants to `src/scantpaper/const.py`
  (`PALETTE_MAX_COLOURS`, `PALETTE_SIZES`, `PALETTE_SAMPLE_MAX`,
  `PALETTE_TILE_GRID`, `PALETTE_TILE_MEDIAN_MAX`,
  `PALETTE_ERROR_P99_MAX`, `DEFAULT_PALETTE_COLOURS`) and verify they all
  import with `PYTHONPATH=src python3 -c "from scantpaper.const import
  PALETTE_MAX_COLOURS, PALETTE_SIZES, DEFAULT_PALETTE_COLOURS"`.
- [x] 1.2 Implement `quantize_image` and `auto_palette_size` in
  `src/scantpaper/page.py`: decimated pixel sampling, exact-colour
  short-circuit, octree quantization without dithering, the tile-median and
  99th-percentile gates, and the sample-size cross-check. Verify with unit
  tests in `src/scantpaper/tests/test_04_page.py` covering an exact two-colour
  page, a noisy low-colour form, a photograph, a flat page with a small photo
  inset, and the 2/4/16 choice.
- [x] 1.3 Add unit tests that the quantizer preserves distinct spot colours,
  introduces no dither pattern, and leaves a page already within the limit
  unchanged. Verify with `pytest src/scantpaper/tests/test_04_page.py -k
  "palette or quantize"`.

## 2. Automatic codec and PDF encoding

- [x] 2.1 Add `PDF_CODEC_PALETTE` and the `auto` palette branch to
  `resolve_pdf_codec` in `src/scantpaper/page.py`, including mode `P`
  pass-through with the 16-colour threshold, alpha/bilevel precedence, and the
  quality-aware sample cross-check. Update the colour-model table test in
  `src/scantpaper/tests/test_04_page.py` and run it.
- [x] 2.2 Add the palette branch to `write_image_for_pdf`: write a mode `P`
  image as indexed PNG unchanged, quantize an RGB or `L` image, and after
  downsampling re-quantize a palette page to its own colour count rather than
  the automatic cap. Verify with `test_04_page.py` tests for each path,
  including a reduced 4-colour page saved with downsampling.
- [x] 2.3 Resolve the codec and the chosen palette size once per page in
  `src/scantpaper/savethread.py::_assemble_pdf`, passing the configured
  quality, and pass both results to the writer and the size estimate; add
  `PDF_CODEC_PALETTE` to `_LOSSLESS_PDF_CODECS` so OCRmyPDF is asked for
  lossless PDF/A image handling. Verify with
  `src/scantpaper/tests/test_savethread.py` tests for `saw_lossless` and for
  the decision being reused rather than recomputed.
- [x] 2.4 Update `_estimate_page_pdf_size` to use the written PNG size for
  palette pages, leaving the existing JPEG/JPEG 2000 and PNM rules unchanged.
  Verify with `src/scantpaper/tests/test_savethread.py` tests for a palette
  page, a non-resampled JPEG, and a bilevel G4/JBIG2 page.
- [x] 2.5 Update the automatic-compression paragraph in `README.md` to
  describe indexed Flate for low-colour colour pages, and verify the text
  matches the implemented choices.

## 3. Storage of palette pages

- [x] 3.1 Add the mode `P` branch to `Page.to_stored_bytes` so a reduced or
  imported palette image is stored as a palette PNG. Verify with
  `src/scantpaper/tests/test_04_page.py` that the stored blob is PNG, the
  palette is preserved, and a reloaded session keeps the same pixel colours.
- [x] 3.2 Update the stored-format sentence in `README.md` to mention palette
  pages, and verify the wording matches the storage rule.

## 4. Reduce Colours page operation

- [x] 4.1 Implement `do_reduce_colours` and the `reduce_colours` sender in
  `src/scantpaper/docthread.py`, register the method in
  `src/scantpaper/basedocument.py`, and handle exact palettes, mode `P`,
  skipping mode `1`/alpha/CMYK, marking the page unsaved, preserving the text
  layer and annotations, and setting `original = False`. Verify with document
  tests in `src/scantpaper/tests/test_211_tools.py` for a colour page reduced
  to 4 colours.
- [x] 4.2 Add a one-step undo test: call `begin_undo_batch`, reduce 3 pages,
  call `end_undo_batch`, undo once, and confirm all 3 return to their previous
  images. Verify in `src/scantpaper/tests/test_211_tools.py`.
- [x] 4.3 Add a mixed-range test: one transparent page and one RGB page in the
  same range; the RGB page is reduced and the transparent page is unchanged.
  Verify in `src/scantpaper/tests/test_211_tools.py`.

## 5. Dialog, menu and setting

- [x] 5.1 Add `"quantize colours": 16` to `src/scantpaper/config.py` and a
  config-loading test that the default appears when the key is absent and a
  stored value is preserved. Verify with
  `src/scantpaper/tests/test_8_config.py`.
- [x] 5.2 Implement the Reduce Colours dialog in
  `src/scantpaper/tools_menu_mixins.py` with the page-range frame, a 2-16
  colour spin defaulting to the stored value, the setting write-back, the
  batch undo boundaries, and the shared progress/cancel callbacks. Verify with
  dialog tests in `src/scantpaper/tests/test_tool_menu_mixins.py`.
- [x] 5.3 Add the menu item to `src/scantpaper/app.ui` and wire the action in
  `src/scantpaper/app_window.py` (action map, start-disabled list, and
  selection-sensitive list). Verify the action is enabled with a selection and
  disabled without one, with tests in
  `src/scantpaper/tests/test_app_window.py`.
- [x] 5.4 Add the tool to the Tools list and the workflow notes in
  `README.md`, including that it is destructive but undoable as one step and
  that 2, 4 and 16 colours are the efficient choices.
- [x] 5.5 Regenerate the translation template with
  `PYTHONPATH=src python3 dev/generate_pot.py` and verify the catalogs with
  `PYTHONPATH=src python3 dev/check_po.py`. Do not add a translation without
  the `#, fuzzy` marker.

## 6. Mode guards for the other tools

- [x] 6.1 Convert mode `P` and mode `1` to RGB in `do_brightness_contrast`
  and `do_unsharp` in `src/scantpaper/docthread.py`. Verify with
  `src/scantpaper/tests/test_211_tools.py` that a reduced page can be adjusted
  with Brightness / Contrast and a thresholded page with Unsharp Mask, without
  an unsupported-mode error.
- [x] 6.2 Verify the guards do not change the behaviour for `L`, `RGB` or
  `RGBA` pages, with the existing tool tests in
  `src/scantpaper/tests/test_211_tools.py`.

## 7. Integration and release gates

- [x] 7.1 Add a slow canary that saves a low-colour page with automatic
  compression and asserts the final PDF image is indexed and Flate-encoded,
  not JPEG, and that the PDF/A step preserves it. Verify with
  `pytest -m slow`.
- [x] 7.2 Run the full suite with `pytest` and verify every test passes and
  the coverage gate is met.
- [x] 7.3 Run `python3 dev/check_test_coverage.py` and verify no new
  unexecuted test statements beyond the recorded baseline.
- [x] 7.4 Run `ruff check .`, `ruff format --check .` and `ty check .` and
  verify all three are clean.
- [x] 7.5 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive` and
  `openspec validate --archived --no-interactive` and verify all three pass.
- [x] 7.6 Smoke-test the reported form: import it, reduce page 2 to 16
  colours, save with Automatic, and confirm the page image is indexed Flate
  and the PDF is materially smaller. Record the before/after sizes in the
  change notes.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, per the project's
  change-lifecycle gate.
- Seed any new translation strings into the catalogs as fuzzy entries and
  leave approval to the translation review workflow.
