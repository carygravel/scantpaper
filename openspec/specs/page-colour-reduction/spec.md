# page-colour-reduction

## Purpose

Lets a user reduce the colours of a scanned page to a small indexed palette,
so a low-colour document can be saved as a compact lossless Flate image
instead of a larger, lossy JPEG.

## Requirements

### Requirement: Reduce Colours tool

The Tools menu SHALL offer a Reduce Colours action that reduces each page in
the chosen page range to at most a selected number of colours. The number
SHALL be selectable from 2 to 16, SHALL default to 16, and SHALL be
remembered between invocations. The page range SHALL offer Selected and All
and SHALL default to Selected.

#### Scenario: Default colour limit

- **WHEN** the user opens the Reduce Colours tool without having used it before
- **THEN** the colour limit is 16
- **AND** the Selected page range is active

#### Scenario: Chosen colour limit is remembered

- **WHEN** the user applies the tool with a colour limit of 4 and opens it again
- **THEN** the colour limit is 4

#### Scenario: Selected pages are reduced

- **WHEN** the user applies the tool with the Selected page range active
- **THEN** only the selected pages are reduced

#### Scenario: All pages are reduced

- **WHEN** the user applies the tool with the All page range active
- **THEN** every page in the document is reduced

#### Scenario: A page is reduced to at most the chosen limit

- **WHEN** the user applies the tool with a colour limit of 4 to a colour page
- **THEN** the page image contains no more than 4 distinct colours

### Requirement: Exact palettes are preserved

When a page already contains at most the selected number of distinct colours,
the tool SHALL leave its pixels unchanged rather than re-quantizing them.

#### Scenario: A page within the limit is unchanged

- **WHEN** the user applies a colour limit of 16 to a page containing 3 colours
- **THEN** the page's pixels retain exactly those 3 colours
- **AND** no palette approximation is introduced

### Requirement: Reduction does not dither

The tool SHALL map each pixel to the nearest palette colour without dithering,
so uniform areas stay uniform and the result compresses well with Flate.

#### Scenario: A uniform background stays uniform

- **WHEN** the user reduces a page with a uniform paper background
- **THEN** the background pixels share one palette entry
- **AND** no dither pattern is introduced

### Requirement: Two-colour reduction keeps spot colours

When a page whose only content is a spot colour on the paper is reduced to two
colours, the result SHALL keep the spot colour and the paper colour rather
than converting the page to black and white.

#### Scenario: A blue form reduced to two colours

- **WHEN** the user reduces a blue-on-white form that has no black or grey
  content to 2 colours
- **THEN** the page contains the blue and the paper colour
- **AND** it is not converted to black and white

### Requirement: Significant spot colours are preserved

A significant spot colour is a chromatic region covering at least a minimum
share of the page; JPEG chroma noise does not qualify. When the requested
palette can hold the paper colour, the dark ink and every significant spot
colour, the result SHALL contain an entry for each. A significant spot colour
SHALL NOT map to a neutral grey while the palette spends entries on
intermediate greys the page does not need.

#### Scenario: Black text and a small blue logo at four colours

- **WHEN** the user reduces a page containing black text, a paper background
  and a two-tone blue logo covering about 0.2% of the page to 4 colours
- **THEN** the page contains the paper colour, the black ink and both blue
  shades
- **AND** the blue is not mapped to grey

#### Scenario: Neutral content is unaffected

- **WHEN** the user reduces a page whose content is entirely neutral
- **THEN** no palette entry is reserved for a spot colour
- **AND** the page is quantized as before

#### Scenario: JPEG chroma noise is not a spot colour

- **WHEN** the user reduces a page whose only chromatic pixels are low-level
  JPEG chroma noise around black text
- **THEN** those pixels are not treated as a significant spot colour

### Requirement: Reduced images are stored losslessly

The full-size image of a reduced page SHALL be stored as a palette PNG and
SHALL reload with the same palette and pixel colours. The page SHALL be
marked unsaved after the reduction.

#### Scenario: A reduced page survives a session reload

- **WHEN** a reduced page is stored and the session is reopened
- **THEN** the page image is a palette image with the same colours
- **AND** no further colour loss has occurred

#### Scenario: A reduced page is marked unsaved

- **WHEN** the user applies the tool to a saved page
- **THEN** the page is marked unsaved
- **AND** the Save action becomes available for it

### Requirement: Reduction preserves the text layer

Applying the tool SHALL keep the page's text layer and annotations, so a
previously OCR'd page keeps its searchable text after the reduction.

#### Scenario: An OCR'd page keeps its text

- **WHEN** the user reduces a page that already has a text layer
- **THEN** the text layer is unchanged
- **AND** the annotations are unchanged

### Requirement: One undo step per application

Applying the tool to a page range SHALL be undoable as a single step, and
redoing it SHALL restore the reduced images for the whole range.

#### Scenario: Undo restores the whole range

- **WHEN** the user reduces 3 selected pages and then undoes the action
- **THEN** all 3 pages return to their previous images in one step

### Requirement: Unsupported pages are skipped

Pages that are bilevel, have an alpha channel, or use CMYK SHALL be left
unchanged, and a page that cannot be reduced SHALL NOT stop the rest of the
page range from being reduced.

#### Scenario: A bilevel page is skipped

- **WHEN** the user reduces a page range that contains a bilevel page
- **THEN** the bilevel page is unchanged
- **AND** it remains bilevel

#### Scenario: A transparent page is skipped

- **WHEN** the user reduces a page range that contains a page with an alpha
  channel
- **THEN** the transparent page is unchanged
- **AND** its transparency is preserved

#### Scenario: A CMYK page is skipped

- **WHEN** the user reduces a page range that contains a CMYK page
- **THEN** the CMYK page is unchanged
- **AND** it keeps its colour space

#### Scenario: A mixed range is partially reduced

- **WHEN** the user reduces a page range containing one transparent page and
  one RGB page
- **THEN** the RGB page is reduced
- **AND** the transparent page is unchanged

### Requirement: Reduced pages remain editable

Brightness / Contrast and Unsharp Mask SHALL accept a palette or bilevel page
by converting it to RGB before adjusting it, so a reduced or thresholded page
can still be edited afterwards.

#### Scenario: Brightness after a reduction

- **WHEN** the user applies Brightness / Contrast to a page reduced to a
  palette
- **THEN** the adjustment is applied without an unsupported-mode error

#### Scenario: Unsharp after thresholding

- **WHEN** the user applies Unsharp Mask to a bilevel page
- **THEN** the adjustment is applied without an unsupported-mode error
