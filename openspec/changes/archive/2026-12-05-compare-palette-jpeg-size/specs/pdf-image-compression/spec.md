# Spec Delta

## MODIFIED Requirements

### Requirement: Automatic compression selection

When `auto` is selected (the default), scantpaper SHALL choose an encoding per
page from its colour model: bilevel pages per the bilevel codec preference
(CCITT Group 4 by default; lossless JBIG2 when configured and available),
lossless Flate for an image with an alpha channel or a posterised grayscale
page, indexed Flate for a low-colour colour page whose palette stream is
smaller than its JPEG stream, and JPEG for every other continuous-tone (8-bit
grayscale, RGB or CMYK) page.

#### Scenario: Bilevel page with automatic compression and default preference

- **WHEN** a PDF is saved with automatic compression for a bilevel page and the
  bilevel preference is its default
- **THEN** the page image SHALL be embedded with CCITT Group 4 encoding

#### Scenario: Bilevel page with automatic compression and the JBIG2 preference

- **WHEN** a PDF is saved with automatic compression for a bilevel page, the
  bilevel preference is `jb2` and the encoder is available
- **THEN** the page image SHALL be embedded with lossless JBIG2 encoding

#### Scenario: Continuous-tone page with automatic compression

- **WHEN** a PDF is saved with automatic compression for a genuinely
  continuous-tone grayscale or colour page
- **THEN** the page image SHALL be embedded with JPEG encoding

#### Scenario: Low-colour-depth grayscale page with automatic compression

- **WHEN** a PDF is saved with automatic compression for a grayscale page whose
  pixels contain only a few distinct intensity levels
- **THEN** the page image SHALL be embedded losslessly with Flate encoding

#### Scenario: Transparent page with automatic compression

- **WHEN** a PDF is saved with automatic compression for an image with an alpha
  channel
- **THEN** the page image SHALL be embedded losslessly with Flate encoding

#### Scenario: Low-colour colour page with automatic compression

- **WHEN** a PDF is saved with automatic compression for a low-colour colour
  page whose encoded palette stream is smaller than the JPEG stream that would
  otherwise be embedded
- **THEN** the page image SHALL be embedded as an indexed image with Flate
  encoding
- **AND** it SHALL NOT be embedded with JPEG encoding

#### Scenario: Low-colour page whose palette is larger

- **WHEN** a PDF is saved with automatic compression for a low-colour colour
  page whose encoded palette stream is larger than the JPEG stream that would
  otherwise be embedded
- **THEN** the page image SHALL be embedded with JPEG encoding
- **AND** it SHALL NOT be embedded as an indexed Flate image

#### Scenario: Exact 16-colour page whose JPEG is smaller

- **WHEN** a PDF is saved with automatic compression for an RGB page with 16
  distinct colours and no existing palette, and its JPEG at the configured
  quality is smaller than its palette stream
- **THEN** the page image SHALL be embedded with JPEG encoding
- **AND** it SHALL NOT be embedded as an indexed Flate image

#### Scenario: Downsampled page uses the smaller downsampled stream

- **WHEN** a PDF is saved with automatic compression and downsampling for a
  low-colour page whose downsampled JPEG is smaller than its downsampled
  palette stream
- **THEN** the page image SHALL be embedded with JPEG encoding
- **AND** it SHALL NOT be embedded as an indexed Flate image

#### Scenario: Stored original JPEG is smaller than the palette

- **WHEN** a PDF is saved with automatic compression for an unmodified
  imported JPEG page whose stored JPEG bytes are smaller than its palette
  stream
- **THEN** the page image SHALL be embedded with the stored JPEG encoding
- **AND** the stored JPEG bytes SHALL be embedded verbatim

#### Scenario: Colour photograph with automatic compression

- **WHEN** a PDF is saved with automatic compression for a genuinely
  continuous-tone colour photograph
- **THEN** the page image SHALL be embedded with JPEG encoding

#### Scenario: Flat page containing a photographic inset

- **WHEN** a PDF is saved with automatic compression for a mostly flat colour
  page that contains a photographic inset
- **THEN** the page image SHALL be embedded with JPEG encoding
- **AND** the photograph SHALL NOT be reduced to a small palette

#### Scenario: Page already reduced to a palette

- **WHEN** a PDF is saved with automatic compression for a page already reduced
  to an indexed palette by the Reduce Colours tool
- **THEN** the page image SHALL be embedded as an indexed image with Flate
  encoding
- **AND** its existing palette SHALL be preserved without re-quantizing
