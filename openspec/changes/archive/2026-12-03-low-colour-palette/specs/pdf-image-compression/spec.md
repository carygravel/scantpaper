# Spec Delta

## MODIFIED Requirements

### Requirement: Automatic compression selection

When `auto` is selected (the default), scantpaper SHALL choose an encoding per
page from its colour model: bilevel pages per the bilevel codec preference
(CCITT Group 4 by default; lossless JBIG2 when configured and available),
lossless Flate for an image with an alpha channel or a posterised grayscale
page, indexed Flate with a reduced palette for a low-colour colour page, and
JPEG for every other continuous-tone (8-bit grayscale, RGB or CMYK) page.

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
  page, such as a form printed in one or two spot colours with black type
- **THEN** the page image SHALL be embedded as an indexed image with Flate
  encoding
- **AND** it SHALL NOT be embedded with JPEG encoding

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

### Requirement: JPEG quality applied to output

The quality configured in the save options SHALL determine the quality of
lossy images written to the PDF, for both JPEG and JPEG 2000 encoding. The
quality SHALL always be applied as a valid integer in the supported range,
so saving never fails because the configured quality is fractional or
float-typed. The quality SHALL NOT affect lossless or indexed-palette output.

#### Scenario: Lower quality produces a smaller stream

- **WHEN** the same continuous-tone page is saved as PDF twice, once with a low
  JPEG quality and once with a high JPEG quality
- **THEN** the low-quality PDF SHALL contain a smaller image stream than the
  high-quality PDF

#### Scenario: Quality controls JPEG 2000 output

- **WHEN** the same continuous-tone page is saved as PDF with the `jp2` option,
  once at a low quality and once at a high quality
- **THEN** the low-quality PDF SHALL contain a smaller JPEG 2000 image stream
  than the high-quality PDF

#### Scenario: Float-typed quality produces a valid stream

- **WHEN** a continuous-tone page is saved as PDF with a float-typed quality
  value, such as `75.0`, for JPEG or JPEG 2000 compression
- **THEN** the page image SHALL be embedded as a valid lossy stream without
  raising an error

#### Scenario: Quality does not affect lossless output

- **WHEN** the same page is saved with a lossless encoding option, such as `g4`
  or `jb2`, at two different quality settings
- **THEN** the embedded page images SHALL be identical

#### Scenario: Quality does not affect palette output

- **WHEN** the same low-colour page is saved with automatic compression at two
  different quality settings
- **THEN** the embedded indexed page images SHALL be identical

### Requirement: Downsampling resamples every colour mode

When the downsampling option is selected and its target resolution is below
the page resolution, scantpaper SHALL resample the page image to the target
resolution whatever its colour mode. A bilevel page SHALL stay bilevel.
A palette page SHALL be resampled in its true colours, keeping transparency,
and SHALL be re-quantized to its own number of colours so the output stays
indexed with that palette size.

#### Scenario: Downsampling a bilevel page

- **WHEN** a PDF is saved with downsampling for a bilevel page
- **THEN** the embedded page image SHALL be bilevel
- **AND** its pixel dimensions SHALL correspond to the target resolution

#### Scenario: Downsampling a palette page

- **WHEN** a PDF is saved with downsampling for a palette page
- **THEN** the resampled image SHALL use the page's true colours rather than
  palette indices
- **AND** transparency SHALL be preserved when the page has it

#### Scenario: Downsampling keeps a palette page indexed

- **WHEN** a PDF is saved with downsampling for a page reduced to 4 colours
- **THEN** the embedded page image SHALL be indexed with no more than 4 colours
- **AND** it SHALL NOT gain the automatic 16-colour palette

#### Scenario: Continuous-tone downsampling is unchanged

- **WHEN** a PDF is saved with downsampling for a grayscale or colour page
- **THEN** the image SHALL be resampled as before

## ADDED Requirements

### Requirement: Palette size and bit depth

The indexed image for a low-colour opaque colour page SHALL use at most 16
palette entries. A page with at most 2 distinct colours SHALL use a 1-bit
index, 3 or 4 distinct colours SHALL use a 2-bit index, and a larger palette
SHALL use a 4-bit index. Distinct spot colours SHALL be preserved.

#### Scenario: Two-colour page uses a 1-bit index

- **WHEN** a two-colour colour page is saved with automatic compression
- **THEN** the embedded indexed image SHALL use a 1-bit index

#### Scenario: Four-colour page uses a 2-bit index

- **WHEN** a four-colour colour page is saved with automatic compression
- **THEN** the embedded indexed image SHALL use a 2-bit index

#### Scenario: A larger palette uses a 4-bit index

- **WHEN** a low-colour colour page needs more than 4 palette entries
- **THEN** the embedded indexed image SHALL use a 4-bit index
- **AND** it SHALL contain no more than 16 palette entries

#### Scenario: Spot colours are preserved

- **WHEN** a low-colour page contains black type, a blue form and a red logo
- **THEN** the embedded palette SHALL include each of those colours

### Requirement: Existing palettes are preserved

When a page image is already an indexed palette, automatic compression SHALL
embed its existing palette and pixel colours without re-quantizing them. A
palette image with more than 16 used entries SHALL NOT be forced to indexed
Flate and SHALL remain eligible for JPEG under automatic compression.

#### Scenario: Imported four-colour palette page

- **WHEN** a PDF is saved with automatic compression for an imported palette
  page that uses 4 colours
- **THEN** the page image SHALL be embedded losslessly as an indexed image
- **AND** its palette SHALL be unchanged

#### Scenario: Imported full-palette page

- **WHEN** a PDF is saved with automatic compression for an imported palette
  page that uses more than 16 colours
- **THEN** the page image SHALL be embedded with JPEG encoding

### Requirement: Indexed palette pages survive PDF/A conversion

When a page image is written as an indexed image with Flate encoding, the
final saved PDF SHALL still contain that indexed Flate image; the OCRmyPDF
PDF/A conversion SHALL NOT transcode it to a lossy codec.

#### Scenario: Indexed palette page preserved through save

- **WHEN** a PDF is saved with automatic compression for a low-colour colour
  page
- **THEN** the final PDF's page image SHALL be indexed and Flate-encoded
- **AND** it SHALL NOT be a JPEG
