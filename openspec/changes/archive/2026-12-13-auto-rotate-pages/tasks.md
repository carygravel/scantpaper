# Tasks

## 1. Detection core

- [x] 1.1 Add `MIN_ORIENTATION_CONFIDENCE = 15.0` to `src/scantpaper/const.py`
  and an `osd_available(tessdata_dir)` helper to
  `src/scantpaper/tesseract.py` that resolves the tessdata directory and
  checks `get_tesseract_codes()` for `osd`. Verify with unit tests for present,
  absent, unresolvable and custom directories.
- [x] 1.2 Add an orientation-detection helper that initialises a
  `PyTessBaseAPI` with `lang="osd"` and `PSM.OSD_ONLY`, supplies the page
  pixels in memory, and returns the detected angle and confidence or no
  result. Verify with unit tests for 0/90/180/270, `None`, low confidence and
  initialisation failure, and assert no temporary file is used.
- [x] 1.3 Verify the detected angle maps directly to the PIL rotate angle:
  a page reported as `orient_deg == 90` is corrected by
  `Image.rotate(90)`. Cover the sign in the detection helper test.

## 2. Availability and startup warning

- [x] 2.1 Add a `probe_osd` dependency backed by the installed language list
  and register it for startup warning after tesseract, with the message that
  Auto-rotate requires the tesseract osd language data. Verify with dependency
  tests for data present and data missing.
- [x] 2.2 Suppress the OSD warning when tesseract itself is missing. Verify
  with a startup-message test that a missing tesseract warns once and a
  missing OSD data set warns about OSD.

## 3. Text-layer rotation

- [x] 3.1 Implement `Bboxtree.rotate(angle)` for 90, 180 and 270 degree
  rotations: transform every box, exchange the page dimensions for quarter
  turns, adjust `textangle` modulo 360, and drop `baseline`. Verify with unit
  tests covering the three angles, the page box, text angles, baseline
  removal, an empty tree and an unsupported angle.
- [x] 3.2 Extract a shared page-rotation helper from `do_rotate` that rotates
  the image, exchanges width/height and resolution, marks the page dirty and
  rotates any text layer. Make both the manual rotate path and the new
  auto-rotate path call it. Verify existing rotate tests still pass and add a
  test that a manual rotate transforms the text-layer boxes.
- [x] 3.3 Document in `README.md` that rotating a page also rotates its text
  layer, and verify the documented behaviour against the new test.

## 4. Auto-rotate worker action and Tools menu

- [x] 4.1 Implement the batch `do_auto_rotate` worker method: one OSD API per
  batch, cancellation between pages, confidence-gated rotation, progress and
  message updates, page replacement only for rotated pages, and a final
  summary of rotated and unchanged pages. Verify with worker tests for a
  mixed batch, an all-uncertain batch, cancellation and a single API
  initialisation.
- [x] 4.2 Add the shallow document/list wrapper and the Tools > Auto-rotate
  action. Wrap the batch in the existing undo batch so it is one step, show
  the summary, and disable the action without a selection or without OSD
  data. Verify with tests for the single undo step, the summary and action
  sensitivity.
- [x] 4.3 Add the menu item to the live menu definition `src/scantpaper/app.ui` and confirm the action
  is reachable with a page selected and insensitive without one. Verify with
  the menu-loading test on the supported toolkit floor.
- [x] 4.4 Document the Tools action and the OSD language-data requirement in
  `README.md`, regenerate the template with
  `PYTHONPATH=src python3 dev/generate_pot.py`, and verify the new strings
  appear in the template.

## 5. Scan postprocessing hook

- [x] 5.1 Add the default `"auto-rotate on scan": False` setting and the
  **Auto-rotate pages** checkbox to the scan dialog's Postprocessing section.
  Restore its saved state, ghost it when OSD data is unavailable, and pass the
  choice in the scan options. Verify with scan-dialog tests for saved on,
  saved off, unavailable data and the options handed to `import_scan`.
- [x] 5.2 Add the auto-rotate step to `Document._post_process_scan` between
  the configured rotation and unpaper, continuing the chain after an
  uncertain page. Verify with document tests for the step order, a rotated
  page continuing to OCR, and an uncertain page continuing without error.
- [x] 5.3 Document the scan checkbox in `README.md` and verify the documented
  ordering against the scan postprocessing test.

## 6. Integration checks

- [x] 6.1 Run `pytest -m "not slow"`, then the complete `pytest`, and verify
  all tests pass and `--fail-on-skip` does not report a new skip.
- [x] 6.2 Run `ruff check .`, `ruff format --check .` and `ty check .`, and
  verify all three report no diagnostics.
- [x] 6.3 Run `python3 dev/check_test_coverage.py` after a complete run and
  verify zero unexecuted statements with no increase in partial coverage.
- [x] 6.4 Run `PYTHONPATH=src python3 dev/check_po.py` and
  `openspec validate --changes --strict --no-interactive`, and verify both
  pass.

## Workflow follow-up

- Archive the change once review is complete and every task is ticked.
