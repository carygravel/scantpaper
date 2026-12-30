# Design

## Context

See `proposal.md` for motivation and `specs/auto-rotate-pages/spec.md` for
the behaviour contract.

`orientation_detector()` (`src/scantpaper/tesseract.py:383`) opens an
OSD-only `PyTessBaseAPI` with `lang="osd"` and `PSM.OSD_ONLY`;
`detect_orientation()` passes the page's in-memory `L` pixels and returns
`PageOrientation(angle, confidence)` from `orient_deg` and `orient_conf`.
`orientation_correction()` returns `None` when `confidence` is below
`MIN_ORIENTATION_CONFIDENCE = 15.0` (`src/scantpaper/const.py:93`), whose
comment calls 15.0 Tesseract's "reasonably confident" value.
`do_auto_rotate()` logs the whole `PageOrientation` for every page it leaves
unchanged and a rotated/unchanged summary.

What `orient_conf` actually is (Tesseract 5.5.4 source):

- `OSResults::update_best_orientation()` in `osdetect.cpp` computes
  `best_result.oconfidence = first - second` from the four
  `orientations[0..3]` scores, which are sums of log-likelihoods over the
  evaluated blobs. It is a top-two margin, not an absolute score, and it
  grows with the amount of text.
- `min_orientation_margin` defaults to 7.0. In `pagesegmain.cpp`,
  `weak_margin = osd_margin < min_orientation_margin`, where `osd_margin` is
  the same best-minus-runner-up difference. On a weak margin AUTO_OSD refuses
  an upside-down correction for Latin horizontal text, but otherwise uses the
  detected orientation.
- `PyTessBaseAPI.set_min_orientation_margin()` has no effect on the OSD-only
  result: setting 0, 7, 20 and 100 left `DetectOS()` and
  `DetectOrientationScript()` at exactly 14.2185 on the same image. The gate
  therefore stays in our code.

Evidence collected for this change:

- `log:373`: `PageOrientation(angle=90, confidence=13.283050537109375)` for a
  300 dpi bilevel A4 scan; the user then rotated that page by 90 manually
  (`log:522`), so the angle was correct.
- Rendering the saved PDF at 300 dpi and probing all four rotations through
  the app's own OSD helper: angles 0/270/180/90 all correct, margins
  13.72/12.01/13.12/14.22 — the whole document sits below 15.
- Preprocessing does not lift it: bilevel 11.76, 2x 11.36, half-size 4.49,
  blur 7.82, 10% crop 12.06.
- The archived `2026-12-13-auto-rotate-pages` design calibrated 15.0 on one
  300 dpi page (18.2-21.8) against the same page at 100 dpi (1.5-4.0, which
  swapped upright and upside-down). That bad sample remains below 7.

## Goals / Non-Goals

**Goals:**

- One evidence-backed acceptance rule shared by the Tools action and scan
  postprocessing, unchanged in shape (a single comparison in
  `orientation_correction()`).
- Keep the conservative rejection of weak margins, including the
  upright/upside-down failure that motivated the original gate.
- Keep the per-page margin in the log so the next calibration has evidence.

**Non-Goals:**

- A user-configurable threshold, a preference control or a new translation
  string.
- Adopting `PSM.AUTO_OSD` (PSM 1) as an OCR mode, fusing detection into OCR,
  or setting `min_orientation_margin` on the API.
- Corroborating weak margins with hOCR `baseline` slope or `textangle`. With
  the app's default PSM, hOCR baselines separate horizontal from vertical
  lines but not 0 from 180, `textangle` only appears with PSM 1 (not offered
  in `page_segmentation_modes`), and scan auto-rotate runs before OCR while
  the Tools action must work on pages with no text layer. That is a separate
  user-visible behaviour and needs its own change.
- Changing the postprocessing order, the OSD availability checks, the undo
  batch or the text-layer rotation logic.

## Decisions

### Lower the constant to 7.0 and name it after the margin

Replace `MIN_ORIENTATION_CONFIDENCE = 15.0` with
`MIN_ORIENTATION_MARGIN = 7.0` in `src/scantpaper/const.py`, documenting that
it is Tesseract's `min_orientation_margin` and that `orient_conf` is the
difference between the two best orientation scores.
`orientation_correction()` compares against the renamed constant and its
docstring says "margin" instead of "confidence".

Keep the `PageOrientation.confidence` field name: it mirrors Tesseract's
`orient_conf` key and the existing per-page log line. Renaming the dataclass
field and every test construction would be churn without a behaviour change.

Alternative considered: leave 15.0 and make it a preference. Rejected because
the evidence is about the engine's own margin semantics, not user taste, and
a preference adds UI, config, translation and documentation scope to a
one-line calibration fix.

### One gate, no separate 180-degree rule

Because `orient_conf` equals the `osd_margin` used by AUTO_OSD, Tesseract's
weak-margin upside-down guard applies only to margins below 7.0 — exactly
the region this change rejects in full. A second, stricter threshold for 180
degree corrections would therefore be dead code on current evidence, and
would introduce a second behaviour without a fixture to calibrate it.

Alternative considered: accept 90/270 above 7 but keep 15 for 180. Rejected:
the archived design's wrong upside-down detections scored 1.5-4.0, so they
are rejected by the single 7.0 gate; a split gate would reject correct
upside-down pages in the 7-15 band for no evidence-backed reason.

### Recalibrate tests with the observed margin, not a new fixture

Use the numeric margin 13.28 (rounded from the log) as the representative
real-scan case in `test_tesseract.py` and `test_docthread.py`: assert that
`orientation_correction()` returns the angle for 7.0 and 13.28, rejects
6.9, and that a batch whose detection has a 13.28 margin rotates its page.
Keep the existing "below minimum", zero-angle, "no result" and PIL sign
assertions. No binary test fixture and no real-toolchain canary is needed:
the calibration is a decision about a returned number, so a mocked OSD
result tests the contract deterministically.

### Leave the reporting and postprocessing chain alone

The spec's "record pages left unchanged" requirement is already met by the
per-page log line and the summary. Surface that information in the UI only
in a separate change, so this one stays one user-visible behaviour.

## Risks / Trade-offs

- **More pages rotate, and some in the 7-15 band may be wrong** → the gate
  still requires a winner at Tesseract's own margin, the 100 dpi swapped
  sample (1.5-4.0) stays rejected, every skipped/rotated page keeps its
  margin in the log, and a multi-page Tools run is one undo step.
- **The margin scales with blob count, so sparse pages remain unrotated** →
  unchanged conservative behaviour; manual rotate stays available and the
  log states the margin. No normalisation is attempted without a corpus.
- **A future Tesseract changes `min_orientation_margin`** → 7.0 is pinned in
  `const.py` as our contract (per the spec), not read at runtime, so an
  upstream change cannot silently alter behaviour.
- **Renaming the constant misses an import** → only `tesseract.py` and the
  tests import it; `ruff check .` and `ty check .` catch leftovers.

## Migration Plan

No data migration: the saved `"auto-rotate on scan"` setting, session data and
text-layer format are unchanged. Rollback is restoring the constant to 15.0
and reverting the delta requirement; no user file needs repair.
