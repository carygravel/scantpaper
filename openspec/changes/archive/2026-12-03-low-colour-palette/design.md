# Design

## Context

See `proposal.md` for the measured motivation. The relevant current state:

- `page.resolve_pdf_codec(image, compression)` maps a colour model and the
  save option to a concrete codec. Under `auto`, only mode `L` has a
  low-colour predicate today (`_is_low_colour_depth`); RGB and CMYK always
  resolve to JPEG (unless they carry alpha).
- `page.write_image_for_pdf` writes one temporary file per page; `img2pdf`
  derives the PDF filter from the file's content, not its suffix.
- `page.to_stored_bytes` stores opaque colour pages as JPEG q92, mode `1`,
  alpha and low-level `L` as PNG. There is no `P` branch.
- `savethread._estimate_page_pdf_size` uses the written file's size for a
  non-resampled JPEG/JPEG 2000 page and an uncompressed width x height x bpp
  estimate otherwise.
- The Tools menu dialogs share `Dialog.add_page_range()`, the
  `post_process_progress` bar, and the SQLite snapshot undo model.
  `docthread.replace_page` stores a new image blob and repoints the current
  action at a new page row.

## Goals / Non-Goals

**Goals:**

- Recognise low-colour colour pages under `auto` and encode them as indexed
  Flate, without touching bilevel, alpha, explicit-codec or continuous-tone
  behaviour.
- Let the user reduce any supported page to a chosen palette, with the result
  stored losslessly and embedded unchanged.
- Keep the stored source lossless-enough for later explicit save choices: no
  palette at import for noisy scans.
- Keep the 2 GiB save guard meaningful and the PDF/A stream lossless.

**Non-Goals:**

- Import-time palette conversion of noisy scans. Only a `P` image that is
  already palette (imported or produced by the tool) is stored as palette
  PNG; a colour scan is still stored as JPEG until save.
- Dithering, a preview pane, arbitrary palette editing, or a per-page
  non-destructive colour setting.
- Promoting an exact black/white RGB page to G4/JBIG2; that is a separate
  behaviour with its own detection.
- Changing JPEG quality, JPEG 2000, JBIG2, TIFF or DjVu output.

## Decisions

### Decision: detect low colour from decimated pixels, not a resized image

Resampling invents intermediate colours, so a pure two-colour page is no
longer two-colour after a thumbnail resize. The detector takes a decimated
sample (`array[::k, ::k]`, target <= 900 px), which keeps the original pixel
values.

Order of tests:

1. `image.getcolors(PALETTE_MAX_COLOURS + 1)`: an exact count at or below the
   cap is a palette with no loss and short-circuits the rest. `getcolors`
   bails out cheaply when the cap is exceeded.
2. Otherwise quantize the sample to 2, 4 and 16 colours with Pillow's
   `FASTOCTREE` and no dithering. Accept the first size that passes:
   - the largest per-tile median error is at most
     `PALETTE_TILE_MEDIAN_MAX`;
   - the 99th-percentile pixel error is at most `PALETTE_ERROR_P99_MAX`.

The tile-median test is the important one: a photo inset raises the median
error of its tile even when it covers only a few percent of the page, so a
mostly flat page with a small photo is rejected. The p99 test catches a rare
ink whose colour would otherwise collapse. Initial values (12 and 48 on the
0-255 scale) are constants in `const.py`, so tests and the tool can share
them. They are deliberately conservative: a false negative keeps today's
JPEG; a false positive is a posterized document.

Alternatives considered:

- Count distinct colours on the full image. It cannot see through scanner
  noise, and a full histogram is expensive on a 9 MP photo.
- Coarse colour-bin coverage. A 10% photo inset still leaves the background
  dominant, so it would pass.
- Compare the palette stream with JPEG and choose the smaller. Size alone
  would choose a posterized photo; it is used only as a tie-breaker (below),
  not as the quality gate.

### Decision: palette sizes 2, 4 and 16, cap 16

An indexed PDF image uses 1, 2, 4 or 8 bits per pixel. 8 colours and 16
colours both need 4 bits, so offering 8 with automatic selection would add a
choice with no bit-depth benefit. The detector tries 2 and 4 first because
they are real wins on forms and typed pages, then 16 as the safe cap.

When the exact-colour shortcut fires, the palette is the page's own count
(which may be 3, 5, and so on); 2/4/16 are the candidates for a noisy page.

The manual tool exposes 2-16 because the user may want a specific count, but
it always produces at most the requested number; 16 is the default.

### Decision: quantize with FASTOCTREE and no dithering

Measured on the reported page, median cut split the noisy near-white area into
several near-identical entries and produced a 768 KB PNG; octree produced
210 KB with better ink fidelity. Max-coverage was smallest but dropped rare
inks. Octree is the best size/fidelity trade-off available in Pillow without
adding libimagequant as a dependency.

Dithering is intentionally absent: it turns flat paper into a stochastic
pattern that Flate cannot compress and looks wrong on a document. A page that
needs photographic treatment is not a palette page.

### Decision: a new internal codec, chosen only under automatic compression

Add `PDF_CODEC_PALETTE` (value `palette`) to `page.py`. `resolve_pdf_codec`
returns it only for `auto`/unset, never for `png` (Flate). Reusing
`PDF_CODEC_FLATE` would make the explicit Flate choice silently quantize,
which contradicts its lossless meaning. The codec is not added to the save
dialog's compression menu: it is an automatic decision, not a user option.

The encoding path writes a mode `P` PNG. `img2pdf` embeds it as
`/Indexed /DeviceRGB` with `/FlateDecode` and 1, 2 or 4 bits per component.
`_LOSSLESS_PDF_CODECS` includes the new codec so OCRmyPDF is asked for
lossless PDF/A image handling; a test on OCRmyPDF 17.10 confirmed the indexed
stream survives the PDF/A step.

### Decision: an existing palette is passed through, not re-quantized

A mode `P` page with at most 16 used entries is written as its existing PNG.
This preserves the manual tool's exact palette and avoids a second
quantization. A palette with more than 16 used entries keeps today's JPEG
resolution; an alpha palette stays Flate.

Downsampling is the exception: `_resize_image` converts `P` to RGB to resample
true colours. After the resize the page is re-quantized to the palette size it
had before, not to the automatic cap, so a page reduced to 4 stays at 4.

### Decision: store mode P as PNG; do not palette noisy scans at import

`to_stored_bytes` gains a branch that returns
`self._to_png_bytes()` for a mode `P` image.
A 16-colour RGB PNG of the reported page is 416 KB, while the same pixels as a
palette PNG are 210 KB; storing the palette is both smaller and the only way
the tool's result survives a session reload unchanged. JPEG would add noise
and could not represent the exact palette.

Import still stores a noisy colour scan as JPEG q92. Palette conversion at
import was rejected in exploration: it is irreversible before the user has
chosen anything, breaks the `original` verbatim path, and makes display
quality depend on whether the session was reopened.

### Decision: the Reduce Colours tool is destructive and page-range based

The tool follows Threshold/Brightness/Unsharp: `Dialog.add_page_range()`,
Selected by default, one `slist.reduce_colours(page=..., colours=...)` call
per page, progress and cancellation through `post_process_progress`. Unlike
those tools, the page loop is wrapped in `begin_undo_batch()`/
`end_undo_batch()` so one Apply is one undo step.

`do_reduce_colours` gets the page, leaves it unchanged if it is mode `1`, has
alpha, or is CMYK, otherwise quantizes to the requested count (or keeps the
existing exact colours when it is already within the limit), sets
`original = False`, marks the page unsaved, and calls `replace_page`. The
text layer and annotations live on the page row and are preserved.

`Threshold` is not extended: its contract is 1-bit output, its "Ink strength"
control has no meaning for a palette, and its value is shared with the
threshold-before-OCR path.

### Decision: guard the tools that cannot read mode P

Pillow's `ImageEnhance.Brightness`, `ImageEnhance.Contrast` and
`ImageFilter.UnsharpMask` raise `ValueError: image has wrong mode` on `P`.
They already fail on mode `1` today. `do_brightness_contrast` and
`do_unsharp` convert `P` and `1` to RGB first. Negate already does this;
threshold already converts to RGB.

Storing the reduced page as RGB would avoid the guard, but doubles the stored
blob and makes an explicit Flate save write truecolour; the guard is the
smaller change and fixes the existing 1-bit failure.

### Decision: estimate palette pages from the encoded file

`_estimate_page_pdf_size` uses the temporary file's size for palette pages.
The temp file is the actual encoded stream, so the 2 GiB guard stays accurate.
The current pixel-based estimate for a 300 dpi A4 RGB page is ~26 MB; a
100-page document would falsely approach the guard. The existing JPEG/JPEG
2000 rule is unchanged, including its pixel-based estimate when resampling.

The palette decision (the chosen size, or none) is computed once per page in
`_assemble_pdf` and passed, with the resolved codec, to the writer and the
estimate, rather than being recomputed by `resolve_pdf_codec` three times.
The resolver stays the single decision point; the optional codec and palette
arguments are only a cache. Direct callers of `write_image_for_pdf` resolve
them when they are absent.

### Decision: a sample-size cross-check rejects an unprofitable palette

The quality gate can admit a dense low-colour page whose 16-colour PNG is
larger than JPEG. To avoid an automatic regression, the detector also encodes
the sample as a palette PNG and as a JPEG at the configured quality and
rejects the palette if it is not smaller. This is a cheap check on the
<= 900 px sample, not a full-resolution double encode. It is a tie-breaker,
not a quality test.

## Risks / Trade-offs

- [A photo with a tiny inset passes the gate] -> the tile-median test catches
  insets down to a few percent; save-time-only means a bad automatic choice is
  recoverable by saving with explicit JPEG.
- [Palette output is lossy relative to the stored JPEG] -> it is applied only
  at save, the stored source is untouched, and explicit JPEG/JPEG 2000/Flate
  remain available. The spec describes it as indexed Flate, not as lossless
  relative to the source.
- [Mode P breaks Brightness/Contrast and Unsharp] -> convert P/1 to RGB in
  those handlers; tests cover both a reduced page and a thresholded page.
- [A user picks 2 colours and loses ink] -> exact-colour no-op, no dithering,
  tooltip, and one-step undo; the tool is destructive by design.
- [Repeated tool use grows the undo history] -> the existing snapshot model
  already retains image blobs; the tool adds no new retention policy.
- [OCR quality drops at aggressive palette sizes] -> 16 colours preserved OCR
  confidence on the reported page; 2 and 4 are the user's explicit choice.
- [The page range is asynchronous] -> use the existing progress bar and
  cancellation; batch boundaries are queued in the same order as the page
  operations.
- [A palette page with unused entries could use 4 bits] -> acceptable; the
  detector chooses 2/4 only when the exact count or the sample supports it.
- [PDF/A converter behaviour varies] -> request lossless explicitly and keep
  the existing restore pass independent of palette pages.

## Migration Plan

No database migration: existing JPEG/PNG blobs remain readable, and the new
setting takes its default when absent. Old sessions behave as before until a
page is reduced or saved with automatic compression. Rollback is safe: an old
build reads a palette PNG through the existing PNG path and re-encodes it to
JPEG on save, with no data loss beyond the already-applied palette.

## Verification

The slow canary saves a synthetic low-colour page through the real pipeline
and asserts the final PDF image is indexed Flate, not JPEG. The reported form's
page 2 was also exercised through `Page.write_image_for_pdf`, img2pdf and
OCRmyPDF 17.10: the 2480x3507 RGB page went from a 595 KB JPEG stream to a
176 KB indexed Flate stream (a 217 KB palette PNG and a 192 KB final PDF/A).

## Open Questions

- Whether to add a live preview to the Reduce Colours dialog later. The
  current tool matches Threshold/Brightness/Unsharp and relies on Undo.
- Whether to promote an exact black/white RGB page to G4/JBIG2 under `auto`.
  It would shrink a two-colour RGB page further but is a separate behaviour
  and can be proposed on its own.
