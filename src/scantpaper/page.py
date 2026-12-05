"""Class of data and methods for handling page objects."""

from __future__ import annotations

import io
import json
import locale
import logging
import math
import pathlib
import re
import subprocess
import tempfile
import uuid
from typing import Any, cast

import gi
from PIL import Image, ImageChops, ImageFile, ImageStat

from scantpaper import config
from scantpaper.bboxtree import Bboxtree
from scantpaper.const import (
    CM_PER_INCH,
    INK_LUMA_MAX,
    LOW_COLOUR_DEPTH_LEVELS,
    MM_PER_INCH,
    PALETTE_ERROR_P99_MAX,
    PALETTE_MAX_COLOURS,
    PALETTE_SAMPLE_MAX,
    PALETTE_SIZES,
    PALETTE_TILE_GRID,
    PALETTE_TILE_MEDIAN_MAX,
    PAPER_LUMA_MIN,
    POINTS_PER_INCH,
    SPOT_ANALYSIS_COLOURS,
    SPOT_CHROMA_MIN,
    SPOT_MAX_CLUSTERS,
    SPOT_MERGE_TOLERANCE,
    SPOT_MIN_SHARE,
)
from scantpaper.helpers import exec_command

cast("Any", ImageFile).LOAD_TRUNCATED_IMAGES = True

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import (  # noqa: E402
    GdkPixbuf,
    GLib,
)

PAGE_TOLERANCE = 0.02
JFIF_UNIT_CENTIMETER = 2
# 16-bit integer modes for which PIL's C Image.reduce is unsupported.
# These fall back to a direct resize.
_REDUCE_UNSUPPORTED = {"I;16", "I;16B", "I;16L", "I;12"}
MODE2DEPTH = {
    "1": 1,
    "L": 8,
    "P": 8,
    "RGB": 24,
    "RGBA": 32,
    "CMYK": 32,
    "YCbCr": 24,
    "LAB": 24,
    "HSV": 24,
    "I": 32,
    "F": 32,
}
logger = logging.getLogger(__name__)

# Concrete image codecs embedded in a PDF.
PDF_CODEC_G4 = "g4"
PDF_CODEC_JPEG = "jpeg"
PDF_CODEC_JP2 = "jp2"
PDF_CODEC_JBIG2 = "jb2"
PDF_CODEC_FLATE = "flate"
PDF_CODEC_PALETTE = "palette"

# Colour modes that carry an alpha channel and therefore cannot use JPEG.
ALPHA_MODES = ("RGBA", "LA", "PA")

# Lower JPEG 2000 quality means a higher compression rate, mirroring JPEG.
JP2_RATE_FACTOR = 0.32


def _has_alpha(image: Image.Image) -> bool:
    """Return True if the image carries an alpha channel."""
    if image.mode in ALPHA_MODES:
        return True
    return image.mode == "P" and "transparency" in image.info


def _is_low_colour_depth(image: Image.Image) -> bool:
    """Return True for a grayscale image with few distinct intensity levels.

    A posterised scan carries a handful of intensity levels. JPEG assumes
    smooth tone, so for such an image it both loses the level structure and
    usually produces a larger stream than a lossless codec. Only 8-bit
    grayscale (mode ``L``) is considered: colour, alpha, and bilevel pages
    keep their existing handling.
    """
    if image.mode != "L":
        return False
    return sum(1 for count in image.histogram() if count) <= LOW_COLOUR_DEPTH_LEVELS


def _codec_for_colour_model(image: Image.Image, continuous: str) -> str:
    """Resolve a colour model to a codec, using ``continuous`` for the rest."""
    if image.mode == "1":
        return PDF_CODEC_G4
    if _has_alpha(image):
        return PDF_CODEC_FLATE
    return continuous


def _explicit_pdf_encoding(
    image: Image.Image, compression: str | None
) -> tuple[str, int | None] | None:
    """Return an explicit codec choice, or None for automatic compression."""
    if compression == "g4":
        return PDF_CODEC_G4, None
    if compression in ("jpg", "jpeg"):
        return PDF_CODEC_JPEG, None
    if compression in ("jp2", "jpeg2000"):
        return _codec_for_colour_model(image, PDF_CODEC_JP2), None
    if compression == PDF_CODEC_JBIG2:
        return _codec_for_colour_model(image, PDF_CODEC_G4), None
    if compression not in (None, "", "auto"):
        return PDF_CODEC_FLATE, None
    return None


def _palette_encoding(
    image: Image.Image, quality: float | None
) -> tuple[str, int | None] | None:
    """Return the palette encoding for a P or RGB page, or None."""
    if image.mode == "P":
        used = _used_palette_entries(image)
        if used <= PALETTE_MAX_COLOURS:
            return PDF_CODEC_PALETTE, max(2, used)
        return PDF_CODEC_JPEG, None
    if image.mode == "RGB":
        colours = auto_palette_size(image, quality)
        if colours is not None:
            return PDF_CODEC_PALETTE, colours
        return PDF_CODEC_JPEG, None
    return None


def _auto_pdf_encoding(
    image: Image.Image, quality: float | None
) -> tuple[str, int | None]:
    """Resolve automatic compression to a codec and palette size."""
    if image.mode == "1":
        return PDF_CODEC_G4, None
    if _has_alpha(image):
        return PDF_CODEC_FLATE, None
    palette = _palette_encoding(image, quality)
    if palette is not None:
        return palette
    if image.mode == "L":
        codec = PDF_CODEC_FLATE if _is_low_colour_depth(image) else PDF_CODEC_JPEG
        return codec, None
    return _codec_for_colour_model(image, PDF_CODEC_JPEG), None


def resolve_pdf_encoding(
    image: Image.Image,
    compression: str | None,
    quality: float | None = None,
) -> tuple[str, int | None]:
    """Resolve a compression option and colour model to a codec and palette.

    ``auto`` (and an unset option) selects CCITT Group 4 for bilevel images,
    lossless Flate for images with an alpha channel or a posterised
    grayscale image (few distinct intensity levels), indexed Flate for a
    low-colour colour page, and JPEG for other continuous-tone images. The
    palette size is returned alongside the codec when the result is
    ``PDF_CODEC_PALETTE``; otherwise it is None. ``jp2`` follows the same
    colour-model rules with JPEG 2000 for continuous-tone images, and
    ``jb2`` with Group 4, so every page is thresholded to bilevel and its
    stream is upgraded to JBIG2 later. Explicit options map directly to
    their codec; anything else falls back to lossless Flate.
    """
    explicit = _explicit_pdf_encoding(image, compression)
    if explicit is not None:
        return explicit
    return _auto_pdf_encoding(image, quality)


def resolve_pdf_codec(image: Image.Image, compression: str | None) -> str:
    """Resolve a compression option and colour model to a concrete PDF codec.

    See ``resolve_pdf_encoding`` for the full rule. This wrapper is for
    callers that do not need the chosen palette size.
    """
    return resolve_pdf_encoding(image, compression)[0]


def _encode_jpeg(image: Image.Image, quality: float) -> bytes:
    """Encode an image as JPEG bytes at the given quality."""
    img_byte_arr = io.BytesIO()
    if image.mode in ("I", "F", "P"):
        image = image.convert("RGB" if image.mode == "P" else "L")
    image.save(img_byte_arr, format="JPEG", quality=round(quality))
    return img_byte_arr.getvalue()


def _encode_jp2(image: Image.Image, quality: int) -> bytes:
    """Encode an image as lossy JPEG 2000 bytes at the given quality."""
    rate = max(1, round((100 - quality) * JP2_RATE_FACTOR) + 1)
    img_byte_arr = io.BytesIO()
    if image.mode in ("I", "F", "P"):
        image = image.convert("RGB" if image.mode == "P" else "L")
    image.save(
        img_byte_arr,
        format="JPEG2000",
        irreversible=True,
        quality_mode="rates",
        quality_layers=[rate],
    )
    return img_byte_arr.getvalue()


def _used_palette_entries(image: Image.Image) -> int:
    """Return the number of used palette entries, or one above the cap."""
    colours = image.getcolors(PALETTE_MAX_COLOURS + 1)
    if colours is None:
        return PALETTE_MAX_COLOURS + 1
    return len(colours)


def _max_channel_difference(first: Image.Image, second: Image.Image) -> Image.Image:
    """Return an L image of the largest per-channel difference."""
    difference = ImageChops.difference(first, second)
    red, green, blue = difference.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _percentile(histogram: list[int], fraction: float) -> int:
    """Return the value at ``fraction`` of a 256-bin histogram."""
    total = sum(histogram)
    if total == 0:
        return 0
    target = math.ceil(fraction * total)
    running = 0
    for value, count in enumerate(histogram):
        running += count
        if running >= target:
            return value
    return len(histogram) - 1


def _largest_tile_median(error: Image.Image, grid: int) -> float:
    """Return the largest per-tile median of an L error image."""
    width, height = error.size
    columns = min(grid, width)
    rows = min(grid, height)
    worst = 0.0
    for row in range(rows):
        top = row * height // rows
        bottom = (row + 1) * height // rows
        for column in range(columns):
            left = column * width // columns
            right = (column + 1) * width // columns
            tile = error.crop((left, top, right, bottom))
            worst = max(worst, ImageStat.Stat(tile).median[0])
    return worst


# Largest per-channel spread still treated as grey content. A colour page with
# a spot colour exceeds this; an RGB copy of a greyscale scan does not.
_PALETTE_GRAYSCALE_TOLERANCE = 8


def _is_effectively_grayscale(image: Image.Image) -> bool:
    """Return True when an RGB image carries no meaningful colour."""
    grey = image.convert("L").convert("RGB")
    difference = ImageChops.difference(image, grey)
    extrema = cast("tuple[tuple[int, int], ...]", difference.getextrema())
    return max(band[1] for band in extrema) <= _PALETTE_GRAYSCALE_TOLERANCE


def _sample_image(image: Image.Image) -> Image.Image:
    """Return a decimated RGB sample that keeps the original pixel values."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    step = max(1, max(image.size) // PALETTE_SAMPLE_MAX)
    if step == 1:
        return image
    return image.resize(
        (max(1, image.width // step), max(1, image.height // step)),
        resample=Image.Resampling.NEAREST,
    )


def _analysis_entries(
    image: Image.Image,
) -> list[tuple[int, tuple[int, int, int]]]:
    """Return the (count, RGB) entries of the coarse analysis palette."""
    sample = _sample_image(image)
    quantized = sample.quantize(
        colors=SPOT_ANALYSIS_COLOURS,
        method=Image.Quantize.FASTOCTREE,
        dither=Image.Dither.NONE,
    )
    palette = quantized.getpalette() or []
    entries: list[tuple[int, tuple[int, int, int]]] = []
    for count, index in quantized.getcolors(SPOT_ANALYSIS_COLOURS) or []:
        palette_index = cast("int", index)
        entries.append(
            (
                count,
                (
                    palette[palette_index * 3],
                    palette[palette_index * 3 + 1],
                    palette[palette_index * 3 + 2],
                ),
            )
        )
    return entries


def _chroma(rgb: tuple[int, int, int]) -> int:
    """Return the channel spread of a colour."""
    return max(rgb) - min(rgb)


def _spots_from_entries(
    entries: list[tuple[int, tuple[int, int, int]]],
) -> list[tuple[int, tuple[int, int, int]]]:
    """Return significant chromatic clusters, largest first."""
    total = sum(count for count, _ in entries)
    if total == 0:
        return []
    candidates = [
        (count, rgb)
        for count, rgb in entries
        if _chroma(rgb) >= SPOT_CHROMA_MIN and count / total >= SPOT_MIN_SHARE
    ]
    merged: list[tuple[int, tuple[int, int, int]]] = []
    for count, rgb in sorted(candidates, reverse=True):
        for index, (merged_count, merged_rgb) in enumerate(merged):
            distance = max(
                abs(channel - other)
                for channel, other in zip(rgb, merged_rgb, strict=True)
            )
            if distance > SPOT_MERGE_TOLERANCE:
                continue
            combined = merged_count + count
            merged[index] = (
                combined,
                (
                    round((merged_count * merged_rgb[0] + count * rgb[0]) / combined),
                    round((merged_count * merged_rgb[1] + count * rgb[1]) / combined),
                    round((merged_count * merged_rgb[2] + count * rgb[2]) / combined),
                ),
            )
            break
        else:
            merged.append((count, rgb))
    merged.sort(reverse=True)
    return merged[:SPOT_MAX_CLUSTERS]


def _neutral_min_from_entries(
    entries: list[tuple[int, tuple[int, int, int]]],
) -> int:
    """Return 2 when the page has both paper and dark ink, otherwise 1."""
    total = sum(count for count, _ in entries)
    if total == 0:
        return 1
    light = False
    dark = False
    for count, rgb in entries:
        if _chroma(rgb) >= SPOT_CHROMA_MIN or count / total < SPOT_MIN_SHARE:
            continue
        luma = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
        if luma >= PAPER_LUMA_MIN:
            light = True
        if luma <= INK_LUMA_MAX:
            dark = True
    return 2 if light and dark else 1


def _analyse(
    image: Image.Image,
) -> tuple[list[tuple[int, tuple[int, int, int]]], int]:
    """Return the significant spot clusters and the neutral entry minimum."""
    entries = _analysis_entries(image)
    return _spots_from_entries(entries), _neutral_min_from_entries(entries)


def _spot_clusters(
    image: Image.Image,
) -> list[tuple[int, tuple[int, int, int]]]:
    """Return the significant chromatic clusters, largest first."""
    return _spots_from_entries(_analysis_entries(image))


def _neutral_minimum(image: Image.Image) -> int:
    """Return 2 when the page has both paper and dark ink, otherwise 1."""
    return _neutral_min_from_entries(_analysis_entries(image))


def _encoded_size(image: Image.Image, fmt: str) -> int:
    """Return the byte length of an encoded image."""
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return len(buffer.getvalue())


def _palette_is_smaller(
    palette: Image.Image, sample: Image.Image, quality: float
) -> bool:
    """Return True when the palette PNG is smaller than the JPEG sample."""
    return _encoded_size(palette, "PNG") < len(_encode_jpeg(sample, quality))


def _octree_palette(image: Image.Image, colours: int) -> Image.Image:
    """Return Pillow's octree quantization of ``image`` to ``colours``."""
    return image.quantize(
        colors=colours,
        method=Image.Quantize.FASTOCTREE,
        dither=Image.Dither.NONE,
    )


def _reserved_quantize(
    image: Image.Image,
    colours: int,
    spots: list[tuple[int, tuple[int, int, int]]],
    neutral_min: int,
) -> Image.Image:
    """Quantize to ``colours``, reserving entries for spot colours.

    Paper and dark ink take priority, then the largest spot clusters, and the
    remaining entries come from the octree quantizer. The image is mapped to
    the combined palette without dithering. With no spot clusters this is the
    plain octree result.
    """
    n_spots = min(len(spots), max(0, colours - neutral_min))
    if n_spots == 0:
        return _octree_palette(image, colours)
    n_neutral = colours - n_spots
    neutral = _octree_palette(image, n_neutral)
    palette = neutral.getpalette() or []
    entries: list[tuple[int, int, int]] = []
    for _count, index in neutral.getcolors(n_neutral) or []:
        palette_index = cast("int", index)
        entries.append(
            (
                palette[palette_index * 3],
                palette[palette_index * 3 + 1],
                palette[palette_index * 3 + 2],
            )
        )
    entries.extend(rgb for _count, rgb in spots[:n_spots])
    entries = list(dict.fromkeys(entries))
    palette_image = Image.new("P", (1, 1))
    flat = [channel for rgb in entries for channel in rgb]
    # Pillow always treats a palette image as 256 entries. Repeat the last
    # colour so the unused entries cannot attract pixels to a new colour.
    flat.extend(entries[-1] * ((768 - len(flat)) // 3))
    palette_image.putpalette(flat)
    source = image if image.mode == "RGB" else image.convert("RGB")
    return source.quantize(palette=palette_image, dither=Image.Dither.NONE)


def quantize_image(image: Image.Image, colours: int) -> Image.Image:
    """Return an indexed-palette copy of ``image`` with at most ``colours``.

    The image is mapped to the nearest palette entry without dithering. When
    the image already carries no more colours than requested, its pixels are
    preserved exactly; otherwise the palette reserves entries for significant
    spot colours before spending the rest on the neutral content.
    """
    if image.mode in ALPHA_MODES or image.mode in ("1", "CMYK"):
        msg = f"Cannot reduce a {image.mode} image to a palette"
        raise ValueError(msg)
    colours = max(2, min(colours, PALETTE_MAX_COLOURS))
    exact = image.getcolors(colours + 1)
    if exact is not None:
        return _octree_palette(image, max(2, len(exact)))
    spots, neutral_min = _analyse(image)
    return _reserved_quantize(image, colours, spots, neutral_min)


def auto_palette_size(image: Image.Image, quality: float | None = None) -> int | None:
    """Return the smallest palette size for a low-colour RGB page, or None.

    A page that already has no more than the cap of distinct colours is
    accepted without trial. Otherwise a decimated sample (nearest-neighbour,
    so no new colours are invented) is quantized to 2, 4 and 16 colours and
    accepted only when the palette can hold every significant spot colour,
    every tile keeps a low median error, the 99th-percentile error is low, and
    the palette encodes smaller than the JPEG sample.
    """
    if image.mode != "RGB":
        return None
    exact = image.getcolors(PALETTE_MAX_COLOURS + 1)
    if exact is not None and len(exact) <= PALETTE_MAX_COLOURS:
        return max(2, len(exact))
    if _is_effectively_grayscale(image):
        return None
    sample = _sample_image(image)
    if quality is None:
        quality = cast("float", config.DEFAULTS["quality"])
    spots, neutral_min = _analyse(sample)
    for colours in PALETTE_SIZES:
        if len(spots) > max(0, colours - neutral_min):
            continue
        palette = _reserved_quantize(sample, colours, spots, neutral_min)
        error = _max_channel_difference(sample, palette.convert("RGB"))
        if _percentile(error.histogram(), 0.99) > PALETTE_ERROR_P99_MAX:
            continue
        if _largest_tile_median(error, PALETTE_TILE_GRID) > PALETTE_TILE_MEDIAN_MAX:
            continue
        if not _palette_is_smaller(palette, sample, quality):
            continue
        return colours
    return None


def _to_bilevel(image: Image.Image) -> Image.Image:
    """Threshold an image to 1 bit for CCITT encoding."""
    image = image.convert("L")
    threshold = 0.4 * 255
    image = image.point(lambda p: 255 if p > threshold else 0)
    return image.convert("1")


def _resize_image(
    image: Image.Image,
    size: tuple[int, int],
    resample: Image.Resampling = Image.Resampling.BICUBIC,
) -> Image.Image:
    """Resize an image, working around modes the C resampler cannot handle.

    Pillow resamples bilevel and palette images with nearest-neighbour
    whatever filter is requested. The Ubuntu builds of Pillow 12.1 (26.04)
    and 12.3 (26.10) raise a bare SystemError from that path. They carry a
    bad backport of an upstream commit written for Pillow 13: it tests the
    return value of ``ImagingTransform()`` as if 0 meant success, but in
    the 12.x trees that function returns the output image, so a successful
    transform is reported as a failure. The unpatched PyPI builds of the
    same versions, and Pillow 10.2 on 24.04, resample those modes
    correctly. Resample a converted copy instead: bilevel pages are
    averaged and thresholded back to one bit, and palette pages are
    resampled in their true colours.

    Switch back to a plain ``image.resize()`` once 26.04 and 26.10, the only
    affected series, reach end of life, or sooner if Ubuntu corrects the
    backport.
    """
    if image.mode == "1":
        return _to_bilevel(
            image.convert("L").resize(size, resample=Image.Resampling.BOX)
        )
    if image.mode == "P":
        mode = "RGBA" if "transparency" in image.info else "RGB"
        return image.convert(mode).resize(size, resample=resample)
    return image.resize(size, resample=resample)


class Page:
    """Class of data and methods for handling page objects."""

    width = None
    height = None
    size = (None, None, None)
    resolution = None
    text_layer = None
    annotations = None
    dir = None
    saved = False
    _depth = None
    std_dev = None
    mean = None
    image_id = None
    id = None
    _stored_bytes = None
    original = False
    image_object: Image.Image | None

    def __init__(self, **kwargs: object) -> None:
        """Initialise Page."""
        if ("image_object" not in kwargs and "filename" not in kwargs) or (
            "image_object" in kwargs and "filename" in kwargs
        ):
            msg = "Error: please supply either a filename or an image object"
            raise ValueError(msg)
        if "image_object" in kwargs and not isinstance(
            kwargs["image_object"], Image.Image
        ):
            msg = (
                f"Error: image_object is type {type(kwargs['image_object'])} not Image"
            )
            raise TypeError(msg)

        if "filename" in kwargs:
            self.image_object = Image.open(cast("str", kwargs["filename"]))
            if self.image_object.format in ("JPEG", "PNG"):
                with pathlib.Path(cast("str", kwargs["filename"])).open("rb") as fhd:
                    self._stored_bytes = fhd.read()
                self.original = True

        # set this before setting attributes from kwargs in order to reuse uuid
        # if necessary. Therefore, the uuid tracks the page through import,
        # threshold, rotate, unpaper, etc. steps but still allows the page
        # number to change.
        self.uuid = uuid.uuid1()

        for key, value in kwargs.items():
            setattr(self, key, value)

        if self.resolution and not isinstance(self.resolution, tuple):
            self.resolution = (self.resolution, self.resolution, "PixelsPerInch")

        # Log the in-memory pixel size without decoding the image: width,
        # height, and mode come from the file header, so the byte count can
        # be derived from them. tobytes() would force a full decode on every
        # page construction, retaining the decoded buffer even though most
        # pages are never touched as pixels.
        size = (
            self.image_object.width
            * self.image_object.height
            * MODE2DEPTH.get(self.image_object.mode, 8)
            // 8
        )
        logger.info(
            "New page size %s, format %s, (%s)",
            size,
            self.image_object.mode,
            self.uuid,
        )

    def to_stored_bytes(self) -> bytes:
        """Return the image as bytes for SQLite, choosing a compact PDF-compatible format."""
        if (
            self.image_object.format in ("JPEG", "PNG")
            and self._stored_bytes is not None
        ):
            return cast("bytes", (self._stored_bytes))
        if self.image_object.mode == "1":
            return self._to_png_bytes()
        if self.image_object.mode in ("RGBA", "LA", "PA"):
            return self._to_png_bytes()
        if self.image_object.mode == "P":
            return self._to_png_bytes()
        if _is_low_colour_depth(cast("Image.Image", self.image_object)):
            return self._to_png_bytes()
        return self._to_jpeg_bytes()

    def _to_png_bytes(self) -> bytes:
        """Return the image encoded as PNG bytes."""
        img_byte_arr = io.BytesIO()
        image = self.image_object
        image.save(img_byte_arr, format="PNG")
        return img_byte_arr.getvalue()

    def _to_jpeg_bytes(self) -> bytes:
        """Return the image encoded as JPEG bytes at the storage quality."""
        return _encode_jpeg(cast("Image.Image", self.image_object), 92)

    @classmethod
    def from_bytes(cls: type[Page], blob: bytes, **kwargs: object) -> Page:
        """Create a page from bytes."""
        page = Page(image_object=Image.open(io.BytesIO(blob)))
        page._stored_bytes = blob
        page.get_size()
        for key in [
            "id",
            "image_id",
            "resolution",
            "mean",
            "std_dev",
            "saved",
            "text_layer",
            "annotations",
            "original",
        ]:
            if key in kwargs and kwargs[key] is not None:
                setattr(page, key, kwargs[key])
        return page

    def import_hocr(self, hocr: str) -> None:
        """Import hocr."""
        bboxtree = Bboxtree()
        bboxtree.from_hocr(hocr)
        json_text = bboxtree.json()
        self.text_layer = None if json_text == "[]" else json_text

    def export_hocr(self) -> str:
        """Export hocr, including an empty page box when there is no text."""
        if not bool(self.text_layer) or self.text_layer == "[]":
            tree = Bboxtree()
            tree.from_page(*self.get_size())
            return tree.to_hocr()
        return Bboxtree(self.text_layer).to_hocr()

    def import_djvu_txt(self, djvu: str) -> None:
        """Import djvu text."""
        tree = Bboxtree()
        tree.from_djvu_txt(djvu)
        self.text_layer = tree.json()

    def export_djvu_txt(self) -> str | None:
        """Export djvu text."""
        if self.text_layer is None:
            return None
        return Bboxtree(self.text_layer).to_djvu_txt()

    def export_text(self) -> str:
        """Export simple text."""
        if self.text_layer is None:
            return ""
        return Bboxtree(self.text_layer).to_text()

    def import_pdftotext(self, html: str) -> None:
        """Import text layer from PDF."""
        tree = Bboxtree()
        res = self.get_resolution()
        tree.from_pdftotext(html, res[:2], self.get_size())
        # Only set text_layer if there's actual content, not an empty tree
        json_text = tree.json()
        self.text_layer = None if json_text == "[]" else json_text

    def import_annotations(self, hocr: str) -> None:
        """Import annotation layer from hocr."""
        bboxtree = Bboxtree()
        bboxtree.from_hocr(hocr)
        # Only set annotations if there's actual content, not an empty tree
        json_text = bboxtree.json()
        self.annotations = None if json_text == "[]" else json_text

    def import_djvu_ann(self, ann: str) -> None:
        """Import annotation layer from djvu."""
        imagew, imageh = self.get_size()
        tree = Bboxtree()
        tree.from_djvu_ann(ann, imagew, imageh)
        self.annotations = tree.json()

    def export_djvu_ann(self) -> str | None:
        """Export annotation for djvu."""
        if self.annotations is None:
            return None
        return Bboxtree(self.annotations).to_djvu_ann()

    def get_size(self) -> tuple[int, int]:
        """Get the image size."""
        if self.width is None or self.height is None:
            self.width = self.image_object.width
            self.height = self.image_object.height

        return cast("tuple[int, int]", (self.width, self.height))

    def get_resolution(
        self, paper_sizes: dict[str, dict[str, float]] | None = None
    ) -> tuple[float, float, str]:
        """Get the resolution."""
        if isinstance(self.resolution, (int, float)) or (
            isinstance(self.resolution, tuple) and self.resolution[0] is not None
        ):
            return cast("tuple[float, float, str]", (self.resolution))

        locale.setlocale(locale.LC_NUMERIC, "C")
        if self.size != (None, None, None):
            width, height = self.get_size()
            logger.debug("PDF size %sx%s %s", self.size[0], self.size[1], self.size[2])
            logger.debug("image size %s %s", width, height)
            if self.size[2] != "pts":
                msg = f"Error: unknown units '{self.size[2]}'"
                raise ValueError(msg)

            self.resolution = (
                width / self.size[0] * POINTS_PER_INCH,
                height / self.size[1] * POINTS_PER_INCH,
                "PixelsPerInch",
            )
            logger.debug("resolution %s %s", self.resolution[0], self.resolution[1])
            return self.resolution

        units = "PixelsPerInch"
        if self.image_object.format is not None and re.search(
            r"^P.M$", self.image_object.format, re.MULTILINE | re.DOTALL | re.VERBOSE
        ):
            # Return the first match based on the format
            for value in self.matching_paper_sizes(paper_sizes).values():
                xresolution = value
                yresolution = value
                self.resolution = (xresolution, yresolution, units)
                return self.resolution

            # Default to 72
            self.resolution = (POINTS_PER_INCH, POINTS_PER_INCH, units)
            return self.resolution

        xresolution, yresolution = 72, 72
        for key in ["dpi", "aspect", "jfif_density"]:
            # for some reason PIL reports TIFFs e.g. in test 11271 as resolution==1
            if key in self.image_object.info and self.image_object.info[key][0] > 1:
                xresolution, yresolution = self.image_object.info[key]
            if not isinstance(xresolution, float):
                xresolution, yresolution = float(xresolution), float(yresolution)

        if (
            "jfif_unit" in self.image_object.info
            and self.image_object.info["jfif_unit"] == JFIF_UNIT_CENTIMETER
        ):
            units = "PixelsPerCentimeter"
            xresolution *= CM_PER_INCH
            yresolution *= CM_PER_INCH

        # if no units for resolution, rewrite the resolution, which forces units
        # tested by test_1114_save_pdf_different_resolutions.py
        self.resolution = (xresolution, yresolution, units)
        return cast("tuple[float, float, str]", (self.resolution))

    def matching_paper_sizes(
        self, paper_sizes: dict[str, dict[str, float]] | None
    ) -> dict[str, float]:
        """Given paper dimensions (mm) and paper sizes, return matching resolutions (ppi)."""
        matching = {}
        if paper_sizes is None:
            return matching
        width, height = self.get_size()
        ratio = height / width
        if ratio < 1:
            ratio = 1 / ratio
        for key in paper_sizes:
            if (
                paper_sizes[key]["x"] > 0
                and abs(ratio - paper_sizes[key]["y"] / paper_sizes[key]["x"])
                < PAGE_TOLERANCE
            ):
                matching[key] = (
                    (max(width, height)) / paper_sizes[key]["y"] * MM_PER_INCH
                )

        return matching

    def get_pixbuf(self) -> GdkPixbuf.Pixbuf | None:
        """Return a pixbuf of the image."""
        if self.image_object is None:
            logger.warning("Cannot get pixbuf from None")
            return None

        try:
            self.image_object.load()
            image = self.image_object
            has_alpha = image.mode in ("RGBA", "LA", "PA")
            if has_alpha:
                img_pb = image.convert("RGBA") if image.mode in ("LA", "PA") else image
            elif image.mode == "1":
                img_pb = image.convert("L").convert("RGB")
            else:
                img_pb = image.convert("RGB")
            data = img_pb.tobytes()
            rowstride = img_pb.width * (4 if has_alpha else 3)
            return GdkPixbuf.Pixbuf.new_from_data(
                data,
                GdkPixbuf.Colorspace.RGB,
                has_alpha=has_alpha,
                bits_per_sample=8,
                width=img_pb.width,
                height=img_pb.height,
                rowstride=rowstride,
            )
        except (GLib.Error, TypeError) as exc:
            logger.warning("Caught error getting pixbuf: %s", exc)
            return None

    def get_pixbuf_at_scale(
        self, max_width: int, max_height: int
    ) -> GdkPixbuf.Pixbuf | None:
        """Logic taken from at_scale_size_prepared_cb() in.

        https://gitlab.gnome.org/GNOME/gdk-pixbuf/blob/2.40.0/gdk-pixbuf/gdk-pixbuf-io.c

        Returns the pixbuf scaled to fit in the given box.
        """
        if self.image_object is None:
            logger.warning("Cannot get pixbuf from None")
            return None
        xresolution, yresolution, _units = self.get_resolution()
        width, height = self.get_size()
        width, height = _prepare_scale(
            width, height, xresolution / yresolution, max_width, max_height
        )
        pixbuf = None
        with tempfile.NamedTemporaryFile(dir=self.dir, suffix=".png") as filename:
            # Force PIL to load the data before the file is deleted.
            # The upgrade to gdk-pixbuf 2.44.5+dfsg-3/4 without this threw
            # "contains no data", caused by a race condition where PIL attempted
            # to lazy-load data from a deleted temporary file.
            self.image_object.load()
            image = self.image_object
            # Normalise modes that would otherwise lose anti-aliasing through
            # PIL's resize (bilevel, palette) or that reduce cannot handle
            # (16-bit integer images). Only the thumbnail is affected, never
            # the stored page image.
            if image.mode in ("I", "1"):
                image = image.convert("L")
            elif image.mode == "P":
                image = image.convert("RGB")
            width = max(1, int(cast("float", width)))
            height = max(1, int(cast("float", height)))
            # Downscale with a cheap box-decimation to roughly twice the target,
            # then a high-quality LANCZOS resize to the exact size, so the
            # expensive pass runs on a small intermediate image. Small source
            # images are still resized to fill the box (existing behaviour).
            if image.size != (width, height):
                target_max = max(width, height)
                factor = max(1, max(image.size) // (2 * target_max))
                factor = min(factor, image.width, image.height)
                if factor > 1 and image.mode not in _REDUCE_UNSUPPORTED:
                    image = image.reduce(factor)
                image = image.resize((width, height), resample=Image.Resampling.LANCZOS)
            image.save(filename.name)
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    filename.name, width, height, preserve_aspect_ratio=False
                )
            except (GLib.Error, TypeError) as exc:
                logger.warning("Caught error getting pixbuf: %s", exc)
        return pixbuf

    def get_depth(self) -> int:
        """Return image depth based on mode provided by PIL."""
        if self._depth is None:
            self._depth = MODE2DEPTH[self.image_object.mode]
        return cast("int", (self._depth))

    def _equalize_resolution(self) -> tuple[float, Image.Image]:
        """c44 and cjb2 do not support different resolutions in the x and y directions, so resample."""
        xresolution, yresolution, units = self.get_resolution()
        width, height = self.width, self.height
        if xresolution != yresolution:
            resolution = max(xresolution, yresolution)
            width = cast("float", width) * resolution / xresolution
            height = cast("float", height) * resolution / yresolution
            logger.info("Upsampling to %sx%s %s", resolution, resolution, units)
            return resolution, _resize_image(
                cast("Image.Image", self.image_object),
                (int(width), int(height)),
                resample=Image.Resampling.BOX,
            )
        return xresolution, cast("Image.Image", self.image_object)

    def _original_jpeg_bytes(
        self, compression: str | None, opts: dict[str, Any]
    ) -> bytes | None:
        """Return stored JPEG bytes when they would be embedded verbatim."""
        if (
            self.original
            and compression in (None, "", "auto")
            and not opts.get("downsample")
            and self._stored_bytes is not None
            and self.image_object is not None
            and self.image_object.format == "JPEG"
        ):
            return cast("bytes", self._stored_bytes)
        return None

    def _write_palette_or_jpeg(
        self,
        image: Image.Image,
        filename: str,
        palette_size: int,
        quality: int,
        jpeg_bytes: bytes | None,
    ) -> str:
        """Write the smaller of a palette PNG and the JPEG candidate."""
        palette = quantize_image(image, palette_size)
        xresolution, yresolution, _units = self.get_resolution()
        buffer = io.BytesIO()
        palette.save(buffer, format="PNG", dpi=(xresolution, yresolution))
        png_bytes = buffer.getvalue()
        if jpeg_bytes is None:
            jpeg_bytes = _encode_jpeg(image, quality)
        if len(jpeg_bytes) < len(png_bytes):
            pathlib.Path(filename).write_bytes(jpeg_bytes)
            return PDF_CODEC_JPEG
        pathlib.Path(filename).write_bytes(png_bytes)
        return PDF_CODEC_PALETTE

    def write_image_for_pdf(
        self,
        filename: str,
        options: dict[str, Any] | None,
        *,
        codec: str | None = None,
        palette_size: int | None = None,
    ) -> str:
        """Write the image as a file suitable for embedding in a PDF.

        The temporary file's format is chosen from the resolved codec and is
        detected by ``img2pdf`` from its content, not its suffix: JPEG bytes
        are embedded with DCTDecode, JPEG 2000 bytes with JPXDecode, 1-bit
        PNM is transcoded to CCITT Group 4, an indexed PNG is embedded as
        indexed Flate, and any other PNG is embedded with Flate. ``codec`` and
        ``palette_size`` may be supplied by a caller that has already resolved
        them; otherwise they are resolved here. Returns the codec actually
        written, which may differ from ``codec`` when an automatic palette is
        larger than its JPEG alternative.
        """
        image = cast("Image.Image", self.image_object)
        opts: dict[str, Any] = {}
        if options is not None and options.get("options") is not None:
            opts = cast("dict[str, Any]", options["options"])
        compression = cast("str | None", opts.get("compression"))
        quality = cast("int | None", opts.get("quality"))
        if quality is None:
            quality = cast("int", config.DEFAULTS["quality"])
        if codec is None:
            codec, palette_size = resolve_pdf_encoding(image, compression, quality)

        stored_jpeg = self._original_jpeg_bytes(compression, opts)

        # An unmodified imported JPEG is already in the desired encoding, so
        # embed the stored bytes verbatim rather than re-encoding them.
        if codec == PDF_CODEC_JPEG and stored_jpeg is not None:
            pathlib.Path(filename).write_bytes(stored_jpeg)
            return PDF_CODEC_JPEG

        resolution = cast("tuple[float, float, str]", self.resolution)
        downsample = bool(
            opts.get("downsample")
            and "downsample dpi" in opts
            and opts["downsample dpi"] < min(resolution[0], resolution[1])
        )
        if downsample:
            width = int(self.width * opts["downsample dpi"] // resolution[0])
            height = int(self.height * opts["downsample dpi"] // resolution[1])
            image = _resize_image(image, (width, height))

        if (
            codec == PDF_CODEC_PALETTE
            and image.mode == "RGB"
            and compression in (None, "", "auto")
        ):
            if palette_size is None:
                palette_size = auto_palette_size(image, quality)
            return self._write_palette_or_jpeg(
                image,
                filename,
                palette_size or PALETTE_MAX_COLOURS,
                quality,
                stored_jpeg,
            )

        return self._write_encoded_image(image, filename, codec, palette_size, quality)

    def _write_encoded_image(
        self,
        image: Image.Image,
        filename: str,
        codec: str,
        palette_size: int | None,
        quality: int,
    ) -> str:
        """Write ``image`` to ``filename`` with the resolved codec."""
        if codec == PDF_CODEC_G4:
            _to_bilevel(image).save(filename, format="PPM")
            written = PDF_CODEC_G4
        elif codec == PDF_CODEC_JPEG:
            pathlib.Path(filename).write_bytes(_encode_jpeg(image, quality))
            written = PDF_CODEC_JPEG
        elif codec == PDF_CODEC_JP2:
            try:
                pathlib.Path(filename).write_bytes(_encode_jp2(image, quality))
            except OSError:
                logger.warning("Falling back to Flate: JPEG 2000 encoding failed")
                xresolution, yresolution, _units = self.get_resolution()
                image.save(filename, format="PNG", dpi=(xresolution, yresolution))
                written = PDF_CODEC_FLATE
            else:
                written = PDF_CODEC_JP2
        elif codec == PDF_CODEC_PALETTE:
            if image.mode == "P":
                palette = image
            else:
                if palette_size is None:
                    palette_size = auto_palette_size(image, quality)
                palette = quantize_image(image, palette_size or PALETTE_MAX_COLOURS)
            xresolution, yresolution, _units = self.get_resolution()
            palette.save(filename, format="PNG", dpi=(xresolution, yresolution))
            written = PDF_CODEC_PALETTE
        else:
            xresolution, yresolution, _units = self.get_resolution()
            image.save(filename, format="PNG", dpi=(xresolution, yresolution))
            written = PDF_CODEC_FLATE
        return written

    def write_image_for_djvu(self, filename: str, options: dict[str, Any]) -> None:
        """Save the image as a DjVu file."""
        # Check the image depth to decide what sort of compression to use

        # c44 and cjb2 do not support different resolutions in the x and y
        # directions, so resample
        resolution, image = self._equalize_resolution()

        # cjb2 can only use pnm and tif
        if image.mode == "1":
            compression = "cjb2"
            suffix = ".pbm"

        # c44 can only use pnm and jpg
        else:
            compression = "c44"
            suffix = ".pnm"

        with tempfile.NamedTemporaryFile(
            dir=cast("str | None", options.get("dir")), suffix=suffix
        ) as tempimage:
            image.save(tempimage.name)
            proc = exec_command(
                [
                    compression,
                    "-dpi",
                    str(int(resolution)),
                    tempimage.name,
                    filename,
                ],
                options["pidfile"],
            )
            if proc.returncode:
                logger.error("Error creating DjVu: %s", proc.stderr)
            self._add_txt_to_djvu(filename, options.get("dir"))
            self._add_ann_to_djvu(filename, options.get("dir"))

    def _add_txt_to_djvu(self, djvu: str, dirname: str | None) -> None:
        if self.text_layer is not None:
            try:
                txt = self.export_djvu_txt()
            except json.decoder.JSONDecodeError:
                return
            if txt is None:
                return
            logger.debug(txt)

            # Write djvusedtxtfile
            with tempfile.NamedTemporaryFile(
                mode="wt", dir=dirname, suffix=".txt"
            ) as fhd:
                fhd.write(txt)
                fhd.flush()

                # Run djvusedtxtfile
                cmd = [
                    "djvused",
                    djvu,
                    "-e",
                    f"select 1; set-txt {fhd.name}",
                    "-s",
                ]
                logger.info(cmd)
                subprocess.run(  # noqa: S603 - trusted internal binary + NamedTemporaryFile path; shell=False
                    cmd, check=True, shell=False
                )

    def _add_ann_to_djvu(self, djvu: str, dirname: str | None) -> None:
        """FIXME - refactor this together with _add_txt_to_djvu."""
        if self.annotations is not None:
            try:
                ann = self.export_djvu_ann()
            except json.decoder.JSONDecodeError:
                return
            if ann is None:
                return
            logger.debug(ann)

            # Write djvusedtxtfile
            with tempfile.NamedTemporaryFile(
                mode="w", dir=dirname, suffix=".txt"
            ) as fhd:
                fhd.write(ann)
                fhd.flush()

                # Run djvusedtxtfile
                cmd = [
                    "djvused",
                    djvu,
                    "-e",
                    f"select 1; set-ant {fhd.name}",
                    "-s",
                ]
                logger.info(cmd)
                subprocess.run(  # noqa: S603 - trusted internal binary + NamedTemporaryFile path; shell=False
                    cmd, check=True, shell=False
                )

    def write_image_for_tiff(self, filename: str, options: dict[str, Any]) -> None:
        """Save the image as a TIFF file."""
        with tempfile.NamedTemporaryFile(
            dir=cast("str | None", options.get("dir")), suffix=".tif"
        ) as infile:
            self.image_object.save(infile.name)
            xresolution, yresolution, units = cast(
                "tuple[float, float, str]", self.resolution
            )

            # Convert to tiff
            depth = []
            if "compression" in cast("dict[str, Any]", options["options"]):
                if options["options"]["compression"] == "jpeg":
                    depth = ["-depth", "8"]

                elif re.search(
                    r"g[34]",
                    options["options"]["compression"],
                    re.MULTILINE | re.DOTALL | re.VERBOSE,
                ):
                    depth = ["-threshold", "40%", "-depth", "1"]

            cmd = [
                config.CONVERT_COMMAND,
                infile.name,
                "-units",
                units,
                "-density",
                f"{xresolution}x{yresolution}",
                *depth,
                filename,
            ]
            subprocess.run(  # noqa: S603 - trusted ImageMagick binary + generated paths; shell=False
                cmd, check=True, shell=False
            )


def _prepare_scale(
    image_width: float,
    image_height: float,
    res_ratio: float,
    max_width: int,
    max_height: int,
) -> tuple[float, float] | tuple[None, None]:
    if image_width <= 0 or image_height <= 0 or max_width <= 0 or max_height <= 0:
        return None, None

    image_width = image_width / res_ratio
    if image_height * max_width > image_width * max_height:
        image_width = image_width * max_height / image_height
        image_height = max_height

    else:
        image_height = image_height * max_width / image_width
        image_width = max_width

    return image_width, image_height
