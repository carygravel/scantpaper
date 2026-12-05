# Spec Delta

## ADDED Requirements

### Requirement: Automatic palettes preserve spot colours

When automatic compression chooses an indexed palette for a low-colour colour
page, it SHALL choose the smallest palette size that represents every
significant spot colour as well as the paper colour and dark ink and that
passes the page's fidelity checks. A palette size that would map a
significant spot colour to a neutral grey SHALL be rejected. If no palette
size up to the cap can represent every significant spot colour, the page
SHALL be embedded as a continuous-tone image instead.

#### Scenario: A page with a small spot colour

- **WHEN** a PDF is saved with automatic compression for a low-colour colour
  page whose black text and paper background dominate but which carries a
  significant spot colour
- **THEN** the page image SHALL be embedded as an indexed image whose palette
  contains the spot colour
- **AND** the spot colour SHALL NOT be mapped to grey

#### Scenario: The smallest preserving palette is chosen

- **WHEN** 2 colours would drop a significant spot colour but a larger size
  would keep it and pass the page's fidelity checks
- **THEN** the page image SHALL be embedded with the smallest such larger size
- **AND** it SHALL NOT be embedded with the 2-colour palette

#### Scenario: More spot colours than the cap can hold

- **WHEN** a low-colour colour page carries more significant spot colours than
  the palette cap can hold
- **THEN** the page image SHALL be embedded as a continuous-tone image
- **AND** it SHALL NOT be reduced to a palette that drops a spot colour
