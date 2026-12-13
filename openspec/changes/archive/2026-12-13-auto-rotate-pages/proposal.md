# Proposal

## Why

Scanned pages that are fed sideways or upside down must be rotated one page at
a time with the three manual rotate actions, and a page that is already OCR'd
misaligns its text layer when it is rotated. Tesseract's orientation and
script detection (OSD) can identify the 90-degree correction and its
confidence, so the page and its text layer can be uprighted together.

## What Changes

- Add a **Tools > Auto-rotate** action for the selected pages. It detects each
  page's orientation with Tesseract OSD, rotates pages detected at 90, 180 or
  270 degrees by the detected correction, and leaves pages whose orientation
  is not detected or not confident enough unchanged.
- Rotate the page's text layer by the same amount whenever a page is rotated,
  including the existing manual rotate actions, so the text layer stays
  aligned with the image. Baselines that cannot survive the rotation are
  dropped.
- Record an auto-rotate of several selected pages as one undoable action, so a
  single undo restores every page image and text layer.
- Add an **Auto-rotate pages** checkbox to the scan dialog's Postprocessing
  section. It is off by default, its state is saved, and when enabled each
  scanned page is auto-rotated after the configured facing/reverse/alternate
  rotation and before image clean-up, user-defined tools and OCR.
- Detect the Tesseract `osd` language data with `get_tesseract_codes()`.
  Warn at startup when it is missing, and make the Tools action and the scan
  checkbox insensitive and inactive. The opt-in never becomes a surprise
  failure.

PSM `AUTO_OSD` is not used to detect the angle. It makes recognition tolerate a
rotated page, but the public binding exposes the angle only through a separate
`OSD_ONLY` analysis, and calling the detector after an `AUTO_OSD` recognition
crashes this Tesseract build. OSD stays a separate, confidence-reporting pass.

## Capabilities

### New Capabilities

- `auto-rotate-pages`: detects 90-degree page orientation with Tesseract OSD,
  rotates confident pages and their text layers, exposes the on-demand tool,
  and runs the same step from scan postprocessing.

### Modified Capabilities

- `startup-dependency-warnings`: add the missing Tesseract OSD language data
  to the startup warning.
- `scan-dialog-initialization`: include the auto-rotate postprocessing control
  in the settings the scan dialog restores, and ghost it when OSD data is
  unavailable.

## Impact

- `src/scantpaper/tesseract.py`: OSD availability helper and detection call.
- `src/scantpaper/bboxtree.py`: rotation of text-layer boxes, text angles and
  page bounds.
- `src/scantpaper/docthread.py`: orientation detection and page rotation in the
  worker, including text-layer rotation in the existing rotate step.
- `src/scantpaper/tools_menu_mixins.py`: the Auto-rotate action and its undo
  batch.
- `src/scantpaper/document.py`, `src/scantpaper/scan_menu_item_mixins.py`: the
  scan postprocessing hook and its control.
- `src/scantpaper/app_window.py`, `src/scantpaper/menu.ui`,
  `src/scantpaper/dependencies.py`: menu wiring, availability and the startup
  warning.
- Tests, translations and `README.md` gain the new behaviour and strings. No
  new dependency.
