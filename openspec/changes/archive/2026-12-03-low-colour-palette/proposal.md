# Proposal

## Why

Automatic compression sends every continuous-tone colour page to JPEG, but
many scanned documents are not continuous tone: a form printed in one or two
spot colours with black type and pen annotations has a handful of real
colours. JPEG spends its budget on paper noise and hard edges, so it is both
lossy and much larger than necessary for these pages. On the reported page
(300 dpi RGB, a blue form with a red logo and pencil/pen marks) the current
JPEG stream is 595 KB; an indexed palette of 16 colours with Flate is 210 KB,
and 176 KB after the PDF/A step, while keeping the blue form, red logo and
pen strokes.

The same problem appears in dense colour documents and in imported PDF pages:
a two-colour black-and-white page encoded as RGB Flate can shrink from 262 KB
to 126 KB, and a dense colour page still drops by about 20%. The pages that
benefit are exactly the ones this application produces, so the default should
recognise them instead of always assuming photographic tone.

There is also no way for a user to ask for a palette on a page the automatic
detector leaves alone, or to reduce further than the automatic choice. The
threshold tool is not a substitute: it binarizes to black and white and loses
spot colours and stamps.

## What Changes

- Extend automatic PDF compression: a colour page that survives reduction to a
  small indexed palette is written as an Indexed colour space with Flate,
  instead of JPEG. The palette is capped at 16 colours, using 2 or
  4 colours when the page really has that few. Bilevel pages keep their
  existing G4/JBIG2 handling, images with an alpha channel stay lossless, and
  every explicit compression choice keeps its current meaning.
- Add a **Reduce Colours** tool for the selected or all pages. It reduces each
  page destructively to at most a chosen number of colours, is undoable as one
  step, and preserves the text layer and annotations. Transparent, CMYK and
  bilevel pages are skipped.
- Store a reduced-palette page losslessly as PNG in the session database
  instead of re-encoding it to JPEG, so the user's palette survives a session
  reload and the PDF save can embed it unchanged.
- Preserve an existing palette when saving: a mode `P` page is written as an
  indexed PNG without re-quantizing; downsampling re-quantizes to the page's
  own colour count rather than to the automatic cap.
- Estimate the saved size of palette pages from their encoded stream, so the
  2 GiB save guard is not inflated by an uncompressed-pixel estimate.
- Make Brightness / Contrast and Unsharp Mask convert palette and bilevel
  pages to RGB first, so applying them after Reduce Colours (or after
  Threshold) does not fail on an unsupported image mode.

Two-colour black-and-white promotion to G4/JBIG2 is intentionally left out of
this change; it is a separate behaviour and can be proposed on its own.

## Capabilities

### New Capabilities

- `page-colour-reduction`: the user-facing tool that reduces a page to at most
  a chosen number of colours, its supported modes, storage, undo semantics and
  page-range behaviour.

### Modified Capabilities

- `pdf-image-compression`: automatic compression gains an indexed-palette
  branch for low-colour colour pages; palette pages are passed through
  unchanged; downsampling preserves their palette size; JPEG quality does not
  affect them.
- `image-storage-format`: a page image in palette mode is stored losslessly as
  PNG, and a reduced-palette page's stored blob survives a session reload.
- `pdf-size-limit-warning`: the pre-save estimate uses the encoded palette
  stream size for a palette page, rather than the uncompressed pixel
  dimensions. The existing JPEG and JPEG 2000 rule is unchanged.

## Impact

- `src/scantpaper/page.py`: palette predicate and quantize helper, new
  internal codec, `resolve_pdf_codec`, `to_stored_bytes`,
  `write_image_for_pdf`, downsampling.
- `src/scantpaper/savethread.py`: lossless-codec set, per-page size estimate.
- `src/scantpaper/docthread.py`: `do_reduce_colours`, brightness/contrast and
  unsharp mode guards, method registration.
- `src/scantpaper/tools_menu_mixins.py`, `src/scantpaper/app.ui`,
  `src/scantpaper/app_window.py`: the dialog, menu entry and action wiring.
- `src/scantpaper/config.py`: the remembered colour count.
- `src/scantpaper/basedocument.py`: the new modify method.
- Tests under `src/scantpaper/tests/`; `README.md`; translation catalogs and
  the AppStream/desktop strings if new user-visible text is added.
