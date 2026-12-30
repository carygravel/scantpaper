# Proposal

## Why

A real 300 dpi A4 scan made with Auto-rotate enabled was detected correctly as
90 degrees but was left unchanged, because the reported confidence of 13.28 fell
below the hardcoded 15.0 gate. That number is Tesseract's margin between the
best and second-best of four orientation scores, and Tesseract's own
`min_orientation_margin` is 7.0; the 15.0 value was calibrated on a single
page. Probing the saved document at all four rotations gives 12.0-14.2, with
the correct angle every time, so the current gate rejects this whole class of
document rather than one bad scan.

## What Changes

- Lower the acceptance gate for a detected quarter-turn orientation from
  15.0 to Tesseract's documented `min_orientation_margin` of 7.0, so a
  correct detection with a clear winner is applied.
- Keep rejecting detections whose margin is below the minimum, including
  the weak-margin upside-down case that the original gate was introduced to
  prevent; Tesseract's own AUTO_OSD policy refuses an upside-down correction
  on a weak margin.
- Recalibrate the unit and worker tests around the margin semantics, using
  the observed 13.28 result as the representative real-scan case.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `auto-rotate-pages`: the requirement "Auto-rotate rotates only confident
  detections" changes its acceptance rule to the orientation margin and its
  minimum of 7.0, with scenarios covering a real-scan margin above the
  minimum and a weak-margin upside-down detection.

## Impact

- `src/scantpaper/const.py`: the minimum orientation confidence constant.
- `src/scantpaper/tesseract.py`: `orientation_correction()` and its docs.
- `src/scantpaper/tests/test_tesseract.py`, `test_docthread.py`: gate and
  batch behaviour assertions.
- `README.md`: the Auto-rotate description, if the documented behaviour needs
  to state the new acceptance rule.
- No new dependencies, no change to the OCR pipeline, the scan postprocessing
  order, or the text-layer rotation logic.
