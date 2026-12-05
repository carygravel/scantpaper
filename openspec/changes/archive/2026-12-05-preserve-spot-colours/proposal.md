# Proposal

## Why

Reducing a page to a small palette can silently discard a small but
meaningful spot colour. On a real A4 scan whose content is black text and a
two-tone blue logo, automatic PDF compression chose four colours and mapped
the entire logo to grey: the blue covers only 0.22% of the page, so both the
99th-percentile and the per-tile median error gates ignored it. The Reduce
Colours tool loses the same blue at 2 and 4 colours because Pillow's octree
quantizer spends every slot on the dominant neutral tones. The existing spec
already requires a two-colour reduction to keep a spot colour; it only holds
when the page has no competing black or grey content.

## What Changes

- Quantization reserves palette entries for significant chromatic (spot)
  clusters before spending the remaining entries on the neutral paper, black
  and grey content.
- A palette size is accepted only when every significant spot colour is
  represented within a small tolerance, so automatic PDF compression cannot
  silently drop one.
- Automatic compression may choose a larger palette (or fall back to JPEG)
  when the smallest palette cannot represent the page's spot colours.
- The Reduce Colours tool keeps spot colours at every offered count, not only
  when the page happens to contain just two tones.
- A synthetic fixture reproduces the failure mode; the reported personal scan
  is used only for local validation and is never committed.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `page-colour-reduction`: define what counts as a significant spot colour and
  require the quantizer to preserve it at the requested palette size.
- `pdf-image-compression`: require automatic palette selection to reject a
  palette size that would drop a significant spot colour, and to keep the
  codec choice consistent with that constraint.

## Impact

- `src/scantpaper/page.py`: `quantize_image`, `auto_palette_size` and the
  helpers that detect and score colour clusters.
- `src/scantpaper/const.py`: new thresholds for spot detection and coverage.
- `src/scantpaper/docthread.py`: the Reduce Colours worker inherits the new
  quantizer; no interface change.
- Tests and fixtures under `src/scantpaper/tests/`, plus README wording for
  Reduce Colours and automatic compression.
- No new dependencies; Pillow remains the only image-quantization library.
