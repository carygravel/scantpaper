# Spec Delta

## MODIFIED Requirements

### Requirement: Two-colour reduction keeps spot colours

When a page whose only content is a spot colour on the paper is reduced to two
colours, the result SHALL keep the spot colour and the paper colour rather
than converting the page to black and white.

#### Scenario: A blue form reduced to two colours

- **WHEN** the user reduces a blue-on-white form that has no black or grey
  content to 2 colours
- **THEN** the page contains the blue and the paper colour
- **AND** it is not converted to black and white

## ADDED Requirements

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
