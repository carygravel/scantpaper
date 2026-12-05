# Proposal

## Why

Automatic PDF compression chooses indexed-palette Flate for a low-colour
RGB page, but the only size check runs on a decimated sample. Pages with
16 or fewer distinct colours skip the check entirely, so a page whose
palette PNG is larger than its JPEG is still written as Flate. At low
JPEG quality the difference can be substantial: a synthetic 16-colour
high-frequency page is about 1.65x larger as palette PNG at quality 30
and 3.25x larger at quality 10.

The changelog and README present the indexed palette as a size win. It
is a typical win, not a guarantee, and the save pipeline has no
full-resolution comparison.

## What Changes

- For an automatic RGB palette candidate, compare the full-resolution
  palette PNG with the JPEG that would actually be embedded, after any
  downsampling. Choose the smaller stream.
- Compare against the stored original JPEG bytes when those would be
  embedded verbatim, and against a JPEG encoded at the configured
  quality otherwise.
- Keep the sampled palette/JPEG check as a cheap prefilter and the
  existing fidelity and spot-colour gates as the palette size selector.
- Return the actual chosen codec from the image writer. The save loop
  uses it for the lossless-PDF/A flag and the 2 GiB size estimate,
  instead of assuming the codec resolved before writing.
- Include exact RGB palettes in the comparison, so a 16-colour page can
  fall back to JPEG when that is smaller. Existing palette (mode `P`)
  pages and explicit compression options keep their current behaviour.
- Leave the manual **Reduce Colours** tool unchanged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `pdf-image-compression`: automatic compression chooses the smaller of
  the indexed-palette and JPEG streams and reports the codec it actually
  wrote.

## Impact

- `src/scantpaper/page.py`: palette/JPEG comparison at write time,
  actual codec return value, and tests for the image writer.
- `src/scantpaper/savethread.py`: use the actual codec for
  `saw_lossless` and the page size estimate.
- Tests in `src/scantpaper/tests/test_04_page.py` and
  `src/scantpaper/tests/test_1111_save_pdf.py`.
- README and changelog wording: indexed Flate is chosen when it is
  smaller, not unconditionally.
- No new dependencies, storage format changes, or session migration.
