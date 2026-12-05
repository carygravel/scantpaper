# Design

## Context

See `proposal.md` for motivation. The current automatic palette path is:

- `page.auto_palette_size` decimates a page to at most 900 px, tries 2, 4 and
  16 colours, and accepts a size when the p99 error, tile-median error and
  spot-colour budget pass. Its only size check is `_palette_is_smaller`, which
  compares a palette PNG of the sample with a JPEG of the sample.
- A page with at most 16 distinct colours returns a size without any trial, so
  it never reaches the size check.
- `page.write_image_for_pdf` resolves the codec before downsampling, then
  `_write_encoded_image` writes a palette PNG or a JPEG. `img2pdf` detects the
  content and embeds it.
- `savethread._assemble_pdf` resolves the codec before writing and uses that
  value for `saw_lossless` and `_estimate_page_pdf_size`.

Constraints:

- The comparison must use the JPEG bytes that would actually be embedded, not
  an arbitrary JPEG.
- It must run after downsampling, because the written image is downsampled.
- It must not change explicit compression choices or existing palette pages.
- The PNG file is a conservative upper bound on the PDF Flate image stream:
  its IDAT chunk is the Flate stream and its PLTE chunk holds the palette, so
  a PNG smaller than the JPEG implies the embedded Flate image is also
  smaller.
- The save loop already holds one page at a time; two encoded buffers per
  candidate are acceptable.

## Goals / Non-Goals

**Goals:**

- Never choose an indexed palette whose encoded stream is larger than the
  JPEG stream that would otherwise be embedded.
- Keep the sampled check as a cheap prefilter and preserve the existing
  fidelity and spot-colour behaviour when a palette is chosen.
- Report the codec actually written so the lossless flag and size estimate
  stay correct.
- Cover exact RGB palettes, which currently bypass every size check.

**Non-Goals:**

- Guaranteeing that a palette is always chosen when the full-resolution
  comparison would find it smaller; the sample prefilter may reject a
  marginal win.
- Changing explicit compression options, the manual **Reduce Colours** tool,
  or existing palette pages.
- Parsing the final PDF to compare embedded stream sizes, or changing the
  PDF/A pass.
- Adding dependencies or changing the storage format.

## Decisions

### Decision: compare full-resolution encoded candidates at write time

`write_image_for_pdf` will compare the actual encoded bytes after
downsampling, when automatic compression selected a palette for an RGB page:

1. Quantize the image to the resolved palette size and encode the PNG.
2. Build the JPEG candidate:
   - the stored original bytes when the existing unmodified-JPEG passthrough
     would apply;
   - otherwise a full-resolution `_encode_jpeg(image, quality)` of the same
     image.
3. If the JPEG is smaller, write the JPEG bytes and report JPEG; otherwise
   write the PNG and report palette.

The temporary file suffix stays `.png`; `img2pdf` detects content, and the
existing code already writes JPEG bytes to a `.png` temporary file.

Comparing the full PNG file is intentionally conservative. If the PNG is
smaller than the JPEG, the PDF Flate stream, which is the PNG's IDAT plus the
palette lookup, is also smaller. If the PNG is larger, the code chooses JPEG
even though the Flate stream might be marginally smaller. That trade-off
keeps the guarantee without parsing PNG chunks.

Alternatives considered:

- Keep the sample comparison only. It cannot bound the full-resolution
  output and misses the exact-palette bypass.
- Compare the embedded PDF streams after `img2pdf`. Too late to choose the
  encoder and much more expensive.
- Parse the PNG IDAT and PLTE chunks for an exact stream size. More code for
  a marginal gain; the conservative file-size comparison is safe.
- Always quantize and write the palette, then replace it if larger. Still
  needs the JPEG candidate and writes two files; in-memory buffers are
  simpler.

### Decision: keep the sampled check as a prefilter

`auto_palette_size` keeps `_palette_is_smaller` and the fidelity gates. If the
sample check rejects, the codec is JPEG and no full-resolution comparison
runs. If it accepts, the write-time comparison makes the final decision.

The exact RGB path bypasses the sample check but still reaches the write-time
comparison, so the low-quality 16-colour case is covered. A page the sample
prefilter rejects may still have a smaller full-resolution palette; this is an
accepted missed win, because the guarantee is about never choosing a larger
palette, not about always choosing the smaller one.

Alternatives considered:

- Remove the sample size check and always compare full resolution. This would
  capture more palette wins but adds a JPEG encode for every RGB palette
  candidate and changes `auto_palette_size` behaviour and tests.
- Keep the sample check authoritative. It is the source of the current
  counterexample and is not a guarantee.

### Decision: return the codec actually written

`Page.write_image_for_pdf` and `Page._write_encoded_image` will return the
codec they wrote. `savethread._assemble_pdf` will capture that value and use
it for `saw_lossless` and for `_estimate_page_pdf_size`.

A fallback inside the writer would otherwise leave the pre-resolved codec
stale: a page that resolves to palette but writes JPEG could set
`saw_lossless` when no lossless image exists, changing the PDF/A request on
older OCRmyPDF versions. The size estimate also needs the actual codec to
choose between the written file size and the pixel-data estimate.

Alternatives considered:

- Have the writer mutate a callback or instance flag. Explicit return values
  are easier to test and type-check.
- Re-resolve the codec after writing by inspecting the file. Duplicates the
  decision and loses the exact palette size.

### Decision: compare against the bytes that would be embedded

For an unmodified imported JPEG, the existing passthrough embeds
`Page._stored_bytes` verbatim. The comparison uses those bytes, so it is
exact and avoids a redundant JPEG encode. For a scan or a modified page, the
saver re-encodes at the configured quality, so the comparison uses
`_encode_jpeg` of the downsampled image.

Using the stored bytes for every page would be wrong: a q92 storage JPEG is
not the q75 save output, and a stale blob is not the current pixels.

### Decision: exact RGB palettes participate; mode P palettes do not

An RGB page with at most 16 distinct colours is an automatic candidate and is
compared, so a low-quality JPEG can win and the page is embedded as JPEG. A
mode `P` page is an existing palette and stays on indexed Flate under the
existing preservation requirement. The manual Reduce Colours tool still
stores a palette without a size comparison.

An exact RGB page can lose its exact colours when JPEG is smaller. That is
the intended automatic-compression trade-off; users who need exact palette
preservation use Reduce Colours, whose result is stored as a palette page and
therefore protected by the existing-palette rule.

### Decision: compare after downsampling

The palette and JPEG candidates are both built from the image after
`_resize_image`, so the comparison reflects the actual written dimensions.
The palette size was resolved on the full image; using it to quantize the
downsampled image is unchanged from the current behaviour. The write-time
decision may flip the pre-resolved codec, which makes the pre-resolution a
prefilter rather than the final word.

### Decision: no new constants or dependencies

The implementation reuses `_encode_jpeg`, `_encoded_size`, `quantize_image`,
and the existing codec constants. No tuning knobs are needed: the comparison
is exact byte lengths, not a threshold.

## Risks / Trade-offs

- [Exact RGB pages can lose exact colours when JPEG wins] -> automatic
  compression optimises size; Reduce Colours remains the exact-palette path.
- [A spot-colour page may be saved as JPEG when that is smaller] -> the
  spot-colour requirement is conditional on choosing an indexed palette; the
  size comparison deliberately allows the continuous-tone fallback.
- [The sample prefilter can miss a full-resolution palette win] -> the
  guarantee is one-sided: a palette is never chosen when larger. A later
  change could drop the prefilter if the missed wins matter.
- [An extra JPEG encode per palette candidate] -> measured at about 0.03 s
  for a 9 MP page, against about 0.14 s for the palette quantisation; original
  JPEGs reuse their stored bytes and skip the encode.
- [Two encoded buffers per candidate increase peak memory] -> each is roughly
  the size of one page stream, and the save loop already processes one page at
  a time.
- [A stale `saw_lossless` would change the PDF/A request] -> use the returned
  codec, with a save-level test.
- [Downsampling can flip the codec] -> the comparison runs on the downsampled
  image, and a dedicated test covers it.
- [PNG file size is not exactly the PDF stream size] -> the file size is a
  conservative upper bound, so a chosen palette is never larger; the cost is
  occasionally choosing JPEG when the Flate stream would have been slightly
  smaller.

## Migration Plan

No database or settings migration. Existing sessions load unchanged. The
behaviour change applies only to automatic PDF saves of RGB palette
candidates: a page previously written as indexed Flate may now be written as
JPEG when that is smaller. Explicit compression options, existing palette
pages, and the manual Reduce Colours tool are unchanged. Rollback is a code
revert; stored images are untouched.

## Open Questions

None.
