# Design

## Context

See `proposal.md` for motivation and `specs/` for the behaviour contract.

The existing rotate path is the anchor:

- `ToolsMenuMixins._rotate` queues one `do_rotate` request per selected page
  inside `begin_undo_batch`/`end_undo_batch`, so the batch is one undo step.
- `Document._post_process_scan` applies scan postprocessing as a chain:
  depth enforcement, facing/reverse/alternate rotation, unpaper, user-defined
  tool, then OCR. Each step continues the chain from its page update.
- `do_rotate` rotates the image and swaps width/height and resolution for a
  quarter turn, but it does not touch `page.text_layer`.
- `Bboxtree` flattens the hOCR tree into a list of boxes with
  `[x1, y1, x2, y2]`, a `depth`, an optional `textangle` and an optional
  `baseline`. It already has a mutating `crop` method.
- `dependencies.DEPS` is the single registry for startup probes and warnings;
  `get_tesseract_codes()` already exists and lists the installed traineddata
  codes, including `osd`.
- tesserocr 2.12.0 exposes `PyTessBaseAPI.DetectOrientationScript()`, which
  returns `orient_deg` (0/90/180/270), `orient_conf`, `script_name` and
  `script_conf`.

## Goals / Non-Goals

Goals:

- One confidence-gated orientation detection implementation shared by the
  on-demand tool and scan postprocessing.
- Keep the text layer aligned whenever a page is rotated, including the
  existing manual rotate actions.
- Keep the feature off by default and invisible when its language data is
  missing.

Non-goals:

- Arbitrary skew correction or deskewing. That remains unpaper's job.
- Rotating pages automatically on import. Only scans opt in.
- Changing the OCR page-segmentation choices or fusing orientation detection
  into OCR. See the decision below.
- Adding the action to the context menus.

## Decisions

### Detect with an OSD-only pass, not PSM.AUTO_OSD

Use a dedicated `PyTessBaseAPI` initialised with `lang="osd"` and
`PSM.OSD_ONLY`, then call `DetectOrientationScript()`.

Rejected alternative: run OCR with `PSM.AUTO_OSD` and rotate from the same
pass. It is reliable at recognizing rotated text (all four rotations produced
identical text in a real-scan probe), but:

- tesserocr exposes no getter for the orientation found by `AUTO_OSD`.
  `DetectOrientationScript()` and `DetectOS()` are the only accessors.
- Calling `DetectOrientationScript()` after `Recognize()` on the same API
  aborted with `std::out_of_range` on tesseract 5.5.4 / tesserocr 2.12.0.
  Even if that were fixed, it reruns the analysis, so no work is saved.
- `AUTO_OSD` forces PSM 1 semantics and would conflict with the user's chosen
  OCR segmentation mode. Auto-rotate must work whatever OCR settings are in
  effect.
- The confidence number that the "skip uncertain pages" rule depends on is
  part of the OSD result, not of an `AUTO_OSD` recognition.

`AUTO_OSD` may later be offered as an OCR segmentation mode for
orientation-tolerant recognition. It is not part of this change.

### Confidence threshold of 15.0

Tesseract documents 15.0 as "reasonably confident". A real 300 dpi page
rendered from `Wikimedia 2026-02-24.pdf` scored 18.2-21.8 for all four
rotations and was detected correctly. The same page at 100 dpi scored 1.5-4.0
and swapped upright and upside-down, so a threshold rejects it. Define
`MIN_ORIENTATION_CONFIDENCE = 15.0` in `const.py` because both the worker and
its tests use it. A page with no OSD result is treated as uncertain without
raising an error.

### The detected angle maps directly to the existing rotate angle

`DetectOrientationScript().orient_deg` is the clockwise rotation already
applied to the input. PIL's `Image.rotate()` is positive anticlockwise, so
passing `orient_deg` unchanged to `do_rotate` corrects the page: a page
rotated 90 degrees clockwise is detected as `orient_deg == 90` and corrected
with `Image.rotate(90)`. Verify this in a test; the tesserocr docstring reads
as if the angle were the clockwise correction, which would suggest the
opposite sign.

### One worker request per batch

`do_auto_rotate` takes the list of selected page ids, initialises the OSD API
once, and loops over the pages. One API initialisation per batch avoids
paying the model load for every page. Inside the loop:

1. `check_cancelled()`.
2. Load the page, call `DetectOrientationScript()` on its in-memory pixels.
3. Skip if the result is `None` or the confidence is below the threshold.
4. Otherwise rotate the image and text layer, then `replace_page()` so undo
   and the view update follow the existing rotate path.
5. Update `self.progress` and `self.message` for the progress bar.

After the loop, send a summary data message with the number of pages rotated
and left unchanged. The Tools action wraps the request in the existing undo
batch, so an all-uncertain batch performs no writes and creates no undo step.
The scan hook uses a one-page request and continues its postprocessing chain
when the summary arrives. A rotated page's normal page update still refreshes
the view.

### Rotate image and text layer through one helper

Extract the body of `do_rotate` into a helper used by both `do_rotate` and
`do_auto_rotate`. The helper:

- rotates `page.image_object` with `expand=True`,
- swaps width/height and resolution for 90/270,
- sets `dirty_time` and clears `saved`,
- when `page.text_layer` is present, parses it with `Bboxtree`, calls
  `rotate(angle)`, and stores the serialised result.

`Bboxtree.rotate(angle)` accepts quarter turns and follows `crop`'s mutating
style:

- Capture the page box dimensions before transforming any box.
- For a 90-degree anticlockwise PIL rotation, map `[x1, y1, x2, y2]` to
  `[y1, width - x2, y2, width - x1]`, and exchange the page dimensions.
- For 180 degrees, map to
  `[width - x2, height - y2, width - x1, height - y1]`.
- For 270 degrees, map to
  `[height - y2, x1, height - y1, x2]`, and exchange the page dimensions.
- Add the rotation to every `textangle` modulo 360; remove the key when the
  result is zero.
- Remove every `baseline`. A baseline is expressed relative to the bottom of
  a horizontal line box; after a rotation it cannot be represented by the
  canvas's horizontal-baseline model. The baseline is metadata only, so
  dropping it changes vertical alignment inside a tight line box, not the
  text or its box.

Mutating the text layer in `do_rotate` also fixes the existing manual rotate
actions: they currently leave an OCR text layer in the old frame.

### Scan hook placement

Add `"auto-rotate on scan": False` to `config.DEFAULTS` and an **Auto-rotate
pages** checkbox to the Postprocessing section, styled after the unpaper and
user-defined-tool controls. The scan options gain an `auto_rotate` key, and
`Document._post_process_scan` gains a step between the configured rotation and
unpaper:

```
depth enforcement -> configured rotation -> auto-rotate -> unpaper -> UDT -> OCR
```

This ordering makes OCR receive an upright page and keeps the text layer
consistent when OCR is enabled. If the page is uncertain, the step is a no-op
and the chain continues. The control is insensitive and inactive when
`_dependencies["osd"]` is false, and the saved value is restored only while
the data is available.

### Availability and warning

Add `probe_osd()` to `dependencies.py`, backed by
`get_tesseract_codes()`, and register
`Dependency("osd", probe_osd, _("Auto-rotate requires the tesseract osd language data"), warn_at_startup=True)`
after the tesseract entry. `_missing_packages_message` suppresses the OSD
message when tesseract itself is missing, so the user is not told to install
language data for an absent engine.

`_update_sensitivity` disables `auto-rotate` when `_dependencies["osd"]` is
false, and the scan control checks the same flag. A run also resolves the
configured tessdata directory and reports an actionable error if the data has
disappeared since startup. Startup detection uses the default or
`TESSDATA_PREFIX` directory, matching the existing OCR language warning; a
custom tessdata directory selected later is validated at run time.

## Risks / Trade-offs

- **OSD is unreliable on sparse, low-resolution or non-Latin pages** -> the
  confidence gate leaves the page unchanged and the summary tells the user;
  manual rotate remains available.
- **The 15.0 threshold is calibrated on a small sample** -> it matches
  Tesseract's documented meaning and separates the 300 dpi correct results
  from the 100 dpi wrong ones; log the confidence for each page so a future
  adjustment has evidence.
- **OSD costs time per page** (~0.5 s for a 300 dpi A4 page) -> the batch
  reuses one API, reports progress, and checks cancellation between pages.
- **Dropping the baseline slightly changes vertical text placement** -> only
  the baseline metadata is removed; the boxes and text angles are preserved.
- **A custom tessdata directory can make startup ghosting stale** -> the run
  validates the configured directory and reports the error; the checkbox is
  re-evaluated when the dialog is built.
- **Rotating a page with a text layer changes existing manual-rotate
  behaviour** -> this is the intended fix; tests cover the transformed boxes
  and text angles.

## Migration Plan

No data migration. The setting defaults off, the menu action and scan control
are disabled when OSD data is absent, and rolling back simply ignores the new
saved setting. Text layers stay ordinary hOCR JSON; only their coordinates
change when a page is rotated.

## Open Questions

None.
