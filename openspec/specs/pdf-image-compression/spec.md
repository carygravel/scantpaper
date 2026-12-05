# pdf-image-compression

## Purpose

Defines how page images are encoded when a PDF is written: the automatic
per-image codec selection, the bilevel codec preference, the JPEG quality
applied to lossy output, CCITT Group 4 and JBIG2 for bilevel pages, JPEG
2000 compression, and when an existing encoding is embedded without
re-encoding.

## Requirements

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

### Requirement: JPEG 2000 compression option

When the `jp2` compression option is selected, continuous-tone pages
(8-bit grayscale, RGB or CMYK) SHALL be embedded with lossy JPEG 2000
(JPXDecode) encoding. The colour-model rules of automatic compression
SHALL still apply: bilevel pages SHALL be encoded with CCITT Group 4 and
pages with an alpha channel SHALL be encoded losslessly with Flate.
Selecting `jp2` SHALL NOT change the behaviour of the `auto` option.

#### Scenario: Continuous-tone page with JPEG 2000 compression

- **WHEN** a PDF is saved with the `jp2` compression option for a grayscale or
  colour page
- **THEN** the page image SHALL be embedded with lossy JPEG 2000 (JPXDecode)
  encoding

#### Scenario: Bilevel page with JPEG 2000 compression

- **WHEN** a PDF is saved with the `jp2` compression option for a bilevel page
- **THEN** the page image SHALL be embedded with CCITT Group 4 encoding

#### Scenario: Transparent page with JPEG 2000 compression

- **WHEN** a PDF is saved with the `jp2` compression option for an image with an
  alpha channel
- **THEN** the page image SHALL be embedded losslessly with Flate encoding

#### Scenario: Automatic compression is unaffected

- **WHEN** a PDF is saved with the `auto` compression option
- **THEN** the page image SHALL be encoded as defined by automatic compression
  selection, without JPEG 2000

#### Scenario: Original image with JPEG 2000 compression

- **WHEN** a PDF is saved with the `jp2` compression option for a page imported
  from a JPEG file and not modified since
- **THEN** the page image SHALL be re-encoded as JPEG 2000 rather than embedded
  verbatim

### Requirement: JBIG2 compression option

With the `jb2` option selected and the JBIG2 encoder (`jbig2`) available,
bilevel pages SHALL be embedded as lossless JBIG2 directly, and
continuous-tone pages after thresholding to bilevel with the same conversion
as `g4`. Those streams SHALL then be upgraded to JBIG2 by the same
post-processing pass as automatic compression with the JBIG2 preference.
Pages with an alpha channel SHALL still be encoded losslessly with Flate.
Selecting `jb2` SHALL NOT change the behaviour of the `auto` option.

#### Scenario: Bilevel page with JBIG2 compression

- **WHEN** a PDF is saved with the `jb2` compression option for a bilevel page
  and the encoder is available
- **THEN** the page image SHALL be embedded with lossless JBIG2 encoding

#### Scenario: Continuous-tone page with JBIG2 compression

- **WHEN** a PDF is saved with the `jb2` compression option for a grayscale or
  colour page and the encoder is available
- **THEN** the page image SHALL be thresholded to bilevel and embedded with
  lossless JBIG2 encoding

#### Scenario: Thresholding matches explicit Group 4

- **WHEN** the same grayscale or colour page is saved once with the `jb2`
  compression option and once with the `g4` compression option
- **THEN** both saved pages SHALL extract as 1-bit images produced by the same
  bilevel conversion

#### Scenario: Transparent page with JBIG2 compression

- **WHEN** a PDF is saved with the `jb2` compression option for an image with an
  alpha channel
- **THEN** the page image SHALL be embedded losslessly with Flate encoding

#### Scenario: Automatic compression is unaffected

- **WHEN** a PDF is saved with the `auto` compression option
- **THEN** the page image SHALL be encoded as defined by automatic compression
  selection, without thresholding continuous-tone pages or applying JBIG2
  encoding

#### Scenario: Quality does not affect JBIG2 output

- **WHEN** the same page is saved with the `jb2` compression option at two
  different quality settings
- **THEN** the embedded page images SHALL be identical

### Requirement: JBIG2 encoder unavailable

Without the encoder, the `jb2` option SHALL NOT be offered, and pages SHALL
be encoded as for explicit Group 4 compression.

#### Scenario: JBIG2 encoder unavailable

- **WHEN** the JBIG2 encoder is not installed
- **THEN** the `jb2` compression option SHALL NOT be offered, and pages SHALL be
  encoded as for explicit Group 4 compression when a stored `jb2` preference is
  loaded

### Requirement: Bilevel codec preference for automatic compression

A user preference SHALL determine which codec automatic compression uses
for bilevel pages. The default SHALL be CCITT Group 4. When the
preference is `jb2`, bilevel pages SHALL be embedded with lossless JBIG2
if the encoder is available, and with CCITT Group 4 otherwise. The
preference SHALL NOT affect the codec chosen for continuous-tone or
alpha pages.

#### Scenario: Default preference

- **WHEN** automatic compression is used for a bilevel page and the bilevel
  preference is its default
- **THEN** the page image SHALL be embedded with CCITT Group 4 encoding

#### Scenario: JBIG2 preference with the encoder available

- **WHEN** automatic compression is used for a bilevel page, the bilevel
  preference is `jb2` and the encoder is available
- **THEN** the page image SHALL be embedded with lossless JBIG2 encoding

#### Scenario: JBIG2 preference without the encoder

- **WHEN** automatic compression is used for a bilevel page, the bilevel
  preference is `jb2` and the encoder is not available
- **THEN** the page image SHALL be embedded with CCITT Group 4 encoding

#### Scenario: Preference does not affect other colour models

- **WHEN** a JPEG 2000 preference is not the issue and a PDF is saved with
  automatic compression for a continuous-tone or alpha page
- **THEN** the page SHALL still be embedded with JPEG or Flate encoding as
  defined by automatic compression selection

### Requirement: Selectable PDF compression options

The PDF compression choices offered when saving SHALL be Automatic, G4,
Flate, JPEG and JPEG 2000, plus JBIG2 when its encoder is available. None
SHALL NOT be offered, because it resolved to the same Flate codec as the
Flate choice under a label that promised no compression and no
re-encoding. G3 and LZW SHALL NOT be offered, because the G4 and Flate
options already produce those streams.

#### Scenario: G3 and LZW are not offered

- **WHEN** the PDF compression choices are presented when saving
- **THEN** they SHALL NOT include G3 or LZW

#### Scenario: G4 and Flate are offered

- **WHEN** the PDF compression choices are presented when saving
- **THEN** they SHALL include G4 and Flate

#### Scenario: A stored G3 or LZW preference migrates

- **WHEN** the configuration stored a `pdf compression` of `g3` or `lzw` and it
  is loaded
- **THEN** the value SHALL become `g4` or `png` respectively, so the same Group
  4 or Flate output is produced and the menu shows a valid selection

#### Scenario: None is not offered

- **WHEN** the PDF compression choices are presented when saving
- **THEN** they SHALL NOT include None

#### Scenario: A stored None preference migrates

- **WHEN** the configuration stored a `pdf compression` of `none` and it is
  loaded
- **THEN** the value SHALL become `png`, so the same Flate output is produced
  and the menu shows a valid, honest selection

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

### Requirement: Bilevel pages encoded as Group 4

Bilevel page images SHALL be encoded with CCITT Group 4 when the `g4`
compression is selected, or when automatic compression resolves them to
Group 4 (the default bilevel preference), and SHALL extract as 1-bit
images. When automatic compression resolves a bilevel page to JBIG2, the
page SHALL extract as a lossless JBIG2 image.

#### Scenario: Automatic compression resolving to Group 4

- **WHEN** a PDF is saved with automatic compression for a bilevel page and the
  bilevel preference is its default
- **THEN** the extracted page image SHALL be 1-bit and Group 4 encoded

#### Scenario: Explicit Group 4 compression

- **WHEN** a PDF is saved with the `g4` compression option
- **THEN** the extracted page image SHALL be 1-bit and Group 4 encoded

### Requirement: Original images embedded without re-encoding

When `auto` selects JPEG and the page's stored image is an unmodified
original imported image, scantpaper SHALL embed the stored image stream
verbatim without re-encoding it.

#### Scenario: Imported JPEG with automatic compression

- **WHEN** a PDF is saved with automatic compression for a page imported from a
  JPEG file and not modified since
- **THEN** the embedded image stream SHALL be the original JPEG bytes

#### Scenario: Scanned page with automatic compression

- **WHEN** a PDF is saved with automatic compression for a scanned page
- **THEN** the image SHALL be encoded at the configured JPEG quality rather than
  embedded verbatim

### Requirement: Explicit compression options honoured

When a specific compression algorithm is selected, the page image SHALL be
encoded consistently with that algorithm.

#### Scenario: Explicit JPEG compression

- **WHEN** a PDF is saved with the `jpg` compression option
- **THEN** the page image SHALL be embedded with JPEG encoding

#### Scenario: Explicit Flate compression

- **WHEN** a PDF is saved with the `png` compression option
- **THEN** the page image SHALL be embedded losslessly with Flate encoding

### Requirement: Lossless page images survive PDF/A conversion

When a page image is written to the PDF with a lossless codec, the final
saved PDF SHALL still contain that lossless image stream; the OCRmyPDF
PDF/A conversion SHALL NOT transcode it to a lossy codec. scantpaper
SHALL request lossless PDF/A image handling explicitly rather than rely
on the OCRmyPDF default, whose meaning changed across versions.

A save whose page images are all JPEG SHALL keep them as JPEG, so the request
does not inflate an already-lossy document.

#### Scenario: Lossless Flate page preserved through save

- **WHEN** a PDF is saved with the Flate (`png`) compression option for a
  grayscale or colour page
- **THEN** the final PDF's page image SHALL be Flate-encoded
- **AND** it SHALL NOT be a JPEG

#### Scenario: Bilevel Group 4 page preserved through save

- **WHEN** a PDF is saved with the `g4` compression option
- **THEN** the final PDF's extracted page image SHALL be 1-bit and Group 4
  encoded

#### Scenario: JPEG-only save remains JPEG

- **WHEN** a PDF is saved with the `jpg` compression option and every page
  image is JPEG
- **THEN** the final PDF's page image SHALL be JPEG-encoded
- **AND** it SHALL NOT be re-encoded to a lossless codec

#### Scenario: Lossless save independent of OCRmyPDF version

- **WHEN** a PDF is saved with a lossless compression option on any
  supported OCRmyPDF version
- **THEN** the final PDF's page image SHALL be lossless in every case

### Requirement: Bilevel encoding is restored after PDF/A conversion

When the PDF/A converter rewrites a bilevel page image with a different
lossless codec, scantpaper SHALL restore CCITT Group 4 encoding before the
save completes. This SHALL cover page image XObjects and images the converter
inlined into the page content, SHALL decode to the same bitmap, and SHALL
leave an image that is already CCITT Group 4 or JBIG2 unchanged.

#### Scenario: Bilevel Group 4 page rewritten by the PDF/A converter

- **WHEN** a PDF is saved for a bilevel page selected for Group 4
- **AND** the installed PDF/A converter rewrites that image with another
  lossless codec
- **THEN** the final PDF's extracted page image SHALL be 1-bit and CCITT
  Group 4 encoded
- **AND** it SHALL decode to the bitmap written before the conversion

#### Scenario: Converted inline bilevel image restored

- **WHEN** the PDF/A converter inlines a bilevel page image into the page
  content stream and encodes it with another lossless codec
- **THEN** the final PDF's extracted page image SHALL be 1-bit and CCITT
  Group 4 encoded

#### Scenario: Already bilevel-compressed image left unchanged

- **WHEN** the PDF/A conversion leaves a page image in CCITT Group 4 or
  JBIG2
- **THEN** scantpaper SHALL NOT re-encode that image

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
