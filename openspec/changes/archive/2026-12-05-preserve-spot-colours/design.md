# Design

## Context

See `proposal.md` for motivation. The current palette path is:

- `page.quantize_image` calls Pillow `Image.quantize` with `FASTOCTREE` and no
  dithering. Octree allocates entries by pixel frequency, so the dominant
  neutral tones consume the budget first.
- `page.auto_palette_size` decimates a page to at most 900 px on its longest
  side, then tries 2, 4 and 16 colours. A candidate is accepted when its
  99th-percentile error is at most 48, the largest per-tile median error is at
  most 12, and its palette PNG is smaller than the JPEG sample.
- `page._is_effectively_grayscale` already distinguishes a neutral RGB copy of
  a grey scan from a page with a real spot colour.

On the reported page the blue logo covers 0.22% of the pixels. It sits below
the 99th percentile and never covers half of any tile, so both gates ignore it
and automatic compression accepts a 4-colour palette with no blue. The same
octree drops the blue when the tool is asked for 2 or 4 colours.

Constraints:

- Pillow is the only image library the project declares; there is no numpy
  dependency, and this change must not add one.
- The reported scan contains personal data. It is untracked and must not be
  committed, so the regression fixture must be synthetic.
- `quantize_image` is shared by the manual tool and the automatic PDF path, so
  a single change to it fixes both.

## Goals / Non-Goals

**Goals:**

- Preserve significant spot colours in the Reduce Colours tool at every
  requested size where the budget allows.
- Make automatic palette selection reject a size that would drop a
  significant spot colour, and keep the existing JPEG fallback.
- Keep the no-dither contract, the exact-palette shortcut, photo rejection and
  the size tie-breaker unchanged.
- Stay within Pillow and add a deterministic synthetic regression fixture.

**Non-Goals:**

- Perceptual colour spaces, dithering, or a libimagequant dependency.
- Guaranteeing every spot colour when the requested size cannot hold them all;
  a priority rule handles that case.
- Changing import storage, JPEG quality, or the tool's 2-16 colour range.
- A preview pane or a user-visible "keep spot colours" toggle.

## Decisions

### Decision: detect spot colours from a coarse analysis palette

Run detection on the existing decimated sample (at most 900 px), never on the
full image:

1. Quantize the sample to `SPOT_ANALYSIS_COLOURS` (32) with `FASTOCTREE` and no
   dithering.
2. Keep each used entry whose chroma, `max(R,G,B) - min(R,G,B)`, is at least
   `SPOT_CHROMA_MIN` (24) and whose share of the sample is at least
   `SPOT_MIN_SHARE` (0.0005, i.e. 0.05%).
3. Merge entries whose channels differ by at most `SPOT_MERGE_TOLERANCE` (24),
   weighting the merged centre by pixel count.
4. Sort by count and keep at most `SPOT_MAX_CLUSTERS` (3).

The reported blue has chroma in the 55-95 range and covers 0.22% of the page,
so it survives comfortably. JPEG chroma noise around neutral text is mostly
below 24, and the share floor and merge step remove scattered survivors.

Alternatives considered:

- Raise the p99 gate to 0.999. It would make automatic compression pick 16 for
  this page, but it is fragile for a smaller logo and leaves the manual tool
  broken at 2 and 4.
- A per-pixel chroma mask and connected components. More code and more passes
  for the same cluster information.
- A full-image histogram. It cannot see through scanner noise and is expensive
  on a 9 MP page.
- Switch to `MAXCOVERAGE`. It kept more blue on this page, but the previous
  change measured it as less reliable for rare inks and larger at 16 colours.

### Decision: reserve paper, ink and spots, then fill with neutral octree

`quantize_image` builds the palette in priority order:

1. `neutral_min` is 2 when the analysis finds both a light neutral cluster
   (luma at least 180) and a dark neutral cluster (luma at most 80) above the
   share floor; otherwise it is 1.
2. `n_spots = min(len(spots), max(0, colours - neutral_min))`.
3. `n_neutral = colours - n_spots`.
4. Quantize the image to `n_neutral` with `FASTOCTREE` and no dithering, and
   take its used RGB entries.
5. The palette is those neutral entries followed by the spot centres, with
   exact duplicates removed.
6. Map the image to the palette with `quantize(palette=palette_image,
   dither=NONE)`. Convert a mode `P` input to RGB first: Pillow rejects `P`
   for a custom palette.

If no spots are found, return the plain `FASTOCTREE` result so the neutral
path is unchanged and no redundant remap happens.

For the reported page at 4 colours this yields paper, black and the two blues;
at 2 colours the paper and black win, because both neutral clusters are
present. For a blue-on-white form with no dark ink, `neutral_min` is 1, so 2
colours gives paper and blue.

Alternatives considered:

- Reserve spots first and give neutrals what is left. This can starve paper and
  ink at low counts and make text unreadable.
- Always reserve two neutral entries. This wastes a slot on a spot-only form
  at 2 colours and breaks the existing two-colour requirement.
- Split the image into chromatic and neutral masks and quantize each. More
  passes without improving cluster detection.

### Decision: automatic selection rejects a size that cannot hold every spot

`auto_palette_size` computes spots and `neutral_min` once on the sample, then
for each candidate size in `PALETTE_SIZES`:

- skip the size when `len(spots) > colours - neutral_min`;
- otherwise build the reserved palette, map the sample, and apply the existing
  p99, tile-median and size checks;
- accept the first size that passes, or return `None` for the JPEG fallback.

Measured on the reported page: the reserved 4-colour palette has p99 49, one
over the 48 gate, because only two neutral entries remain for text edges. The
detector therefore selects 16 (p99 18). Both keep the blue, and 16 is still far
smaller than JPEG. This is the intended trade-off: the gate protects neutral
fidelity, and the spot is preserved at whatever size the gate accepts.

Alternatives considered:

- Relax the p99 gate when spots are reserved. It would admit harsher text on
  every page.
- Add a separate spot-coverage tolerance after mapping. The budget check
  already guarantees that every significant spot has an entry, so it would be
  redundant.

### Decision: shared thresholds in `const.py`

Add the following next to the existing palette constants:

| constant | initial value | meaning |
| --- | --- | --- |
| `SPOT_ANALYSIS_COLOURS` | 32 | colours used for spot detection |
| `SPOT_CHROMA_MIN` | 24 | minimum channel spread of a spot |
| `SPOT_MIN_SHARE` | 0.0005 | minimum share of the sample |
| `SPOT_MERGE_TOLERANCE` | 24 | channel distance that merges clusters |
| `SPOT_MAX_CLUSTERS` | 3 | most spots reserved per page |
| `PAPER_LUMA_MIN` | 180 | light neutral cluster threshold |
| `INK_LUMA_MAX` | 80 | dark neutral cluster threshold |

They are tuning knobs shared by the implementation and the tests; changing a
value does not change the spec.

### Decision: synthetic fixture, never the reported scan

Add a deterministic helper to the page tests, for example
`_spot_logo_form()`, that builds a noisy paper background, black text and a
small two-tone blue logo covering about 0.2%, then round-trips it through JPEG
at quality 70. Tests cover:

- a 4-colour reduction keeps both blue shades;
- automatic selection returns a size whose palette keeps the blue;
- a page with more spots than the cap falls back to a continuous-tone image;
- chroma noise around neutral text is not a spot;
- photographs are still rejected.

The reported `low_col.jpeg.jpg` stays untracked and is used only for local
validation. No binary fixture derived from it is committed.

## Risks / Trade-offs

- [Chromatic scanner noise is mistaken for a spot] -> chroma threshold, share
  floor, merge step and cluster cap; a dedicated noise test.
- [Reserving spots lowers neutral fidelity at low counts] -> paper and ink take
  priority; the automatic gate may choose a larger size; the tool is
  destructive by design and undoable.
- [Files grow when a spot is reserved] -> the size tie-breaker still applies;
  the reserved 4-colour sample measured the same order as the octree result.
- [Extra passes slow a large page] -> detection runs on the decimated sample;
  the neutral quantize and the palette map are C-level Pillow operations.
- [A photograph with colourful regions gets spot reservation] -> automatic
  compression still rejects photographs through the error gates; the manual
  tool caps the number of spots.
- [Mode `P` input breaks the custom-palette map] -> convert to RGB first; the
  exact-palette shortcut still returns an unchanged image.
- [Pillow custom-palette behaviour changes] -> covered by a regression test
  that maps a known image to a known palette.

## Migration Plan

No database or settings migration. Existing sessions and stored blobs are
unchanged, and a stored palette page is still embedded as-is. Automatic
compression may now choose a different size, or fall back to JPEG when no size
can hold every spot; both are within the new spec. Rollback is a code revert;
stored images are untouched.

## Open Questions

- The initial thresholds are tuned on the synthetic fixture and the reported
  page. Broader testing may adjust them; they are constants, so the spec,
  approach and task breakdown do not change.
