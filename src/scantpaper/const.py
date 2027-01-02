"""Constants that are used in multiple places."""

from __future__ import annotations

import datetime as dt
import importlib.metadata
import sys
from enum import Enum
from pathlib import Path
from typing import cast

if sys.version_info >= (3, 11):  # jammy (22.04) still has 3.10
    import tomllib
else:
    import tomli as tomllib

PROG_NAME = "scantpaper"
AUTHOR = "Jeffrey Ratcliffe"
AUTHOR_EMAIL = "jffry@posteo.net"
URL = "https://github.com/carygravel/scantpaper"
LOCAL_DOCS_URI = f"/usr/share/doc/C/{PROG_NAME}/documentation.html"
UNKNOWN_VERSION = "unknown"


def get_version() -> str:
    """Get the version from pyproject.toml or the installed metadata."""
    tomlfile_path = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if tomlfile_path.is_file():
        return cast(
            "str", (tomllib.loads(tomlfile_path.read_text())["project"]["version"])
        )
    version: str | None
    try:
        version = importlib.metadata.version(PROG_NAME)
    except importlib.metadata.PackageNotFoundError:
        version = None
    if version is None or version == "":
        for distribution in importlib.metadata.distributions():
            metadata = distribution.metadata
            name = metadata.get("Name")
            if not isinstance(name, str) or name.lower() != PROG_NAME:
                continue
            candidate = metadata.get("Version")
            if isinstance(candidate, str) and candidate:
                version = candidate
                break
    if isinstance(version, str) and version:
        return version
    return UNKNOWN_VERSION


VERSION = get_version()

ASTERISK = "*"
EMPTY = ""
EMPTY_LIST = -1
NOT_FOUND = -1
HALF = 0.5

# Test wait budgets in milliseconds. In-process waits cover callbacks, signals,
# database work and layout conditions; real-tool waits cover operations that
# can spawn an external tool or subprocess.
IN_PROCESS_WAIT_MS = 10_000
REAL_TOOL_WAIT_MS = 60_000
# The percent sign is a symbol, not a linguistic element: ISO 31-0/SI defines
# it universally and it is not localised in any locale. It is deliberately not
# wrapped in _(), so it never becomes a msgid that translators must confirm as
# unchanged. The sibling unit labels (mm, ppi, dpi, pel, bit, us, pixels) *are*
# wrapped in _(), because those locales do localise them.
PERCENT = "%"
SPACE = " "
# The focused slice is rendered at this logical em height when the focus level
# is 100%. The level scales it, and FOCUS_MARGIN keeps a border around the
# slice when the fit bound applies.
FOCUS_TEXT_HEIGHT = 64
FOCUS_MARGIN = 0.1
DEFAULT_FOCUS_ZOOM = 1.0
MIN_FOCUS_ZOOM = 0.5
MAX_FOCUS_ZOOM = 2.0
FOCUS_ZOOM_STEP = 0.05
ANNOTATION_COLOR = "cccf00"
# GTK4 removed the Gtk.STYLE_CLASS_* constants; the CSS class names are the
# same strings in the default theme.
STYLE_CLASS_BACKGROUND = "background"
STYLE_CLASS_IMAGEVIEW = "imageview"
STYLE_CLASS_RUBBERBAND = "rubberband"
STYLE_CLASS_TRANSPARENT = "transparent"

CM_PER_INCH = 2.54
MM_PER_CM = 10
MM_PER_INCH = CM_PER_INCH * MM_PER_CM
POINTS_PER_INCH = 72
MAX_DPI = 2400
MIN_BASELINE_COEFFICIENTS = 2

# Tesseract's orient_conf is the margin between the best and second-best of
# its four orientation scores. 7.0 is its min_orientation_margin default;
# below that a detected quarter turn is ignored rather than risking an
# upside-down correction.
MIN_ORIENTATION_MARGIN = 7.0

# A grayscale image carrying at most this many distinct intensity levels is
# treated as posterised rather than photographic: page._is_low_colour_depth
# stores and writes it losslessly, because JPEG both loses the levels and
# tends to produce a larger stream for it.
LOW_COLOUR_DEPTH_LEVELS = 16

# A colour page carrying at most this many distinct colours is a candidate for
# an indexed palette. Automatic compression writes it as indexed Flate instead
# of JPEG; the manual Reduce Colours tool uses the same cap.
PALETTE_MAX_COLOURS = 16

# Palette sizes tried in order for a noisy low-colour page. 8 colours is not
# tried because it needs the same 4-bit index as 16 and would add no benefit.
PALETTE_SIZES = (2, 4, 16)

# The detector decimates a page to at most this many pixels on its longest
# side, then rejects a candidate when any tile of a PALETTE_TILE_GRID square
# grid has a high median error (a photo inset) or the 99th-percentile error is
# high (a rare ink that would collapse).
PALETTE_SAMPLE_MAX = 900
PALETTE_TILE_GRID = 16
PALETTE_TILE_MEDIAN_MAX = 12
PALETTE_ERROR_P99_MAX = 48

# Spot-colour detection for palette reduction. A spot is a chromatic cluster
# covering at least a minimum share of the decimated sample, so JPEG chroma
# noise around neutral text does not qualify. Detection quantizes the sample
# to SPOT_ANALYSIS_COLOURS entries, keeps the chromatic ones, and merges the
# near-duplicates.
SPOT_ANALYSIS_COLOURS = 32
SPOT_CHROMA_MIN = 24
SPOT_MIN_SHARE = 0.0005
SPOT_MERGE_TOLERANCE = 24
SPOT_MAX_CLUSTERS = 3

# Neutral clusters at or above PAPER_LUMA_MIN are paper, and at or below
# INK_LUMA_MAX are ink. When both are present the palette reserves an entry
# for each before spending slots on spot colours.
PAPER_LUMA_MIN = 180
INK_LUMA_MAX = 80

# Number of colours the Reduce Colours tool offers initially.
DEFAULT_PALETTE_COLOURS = 16

# Maximum difference, in pixels, between an hOCR page box and the target page
# dimensions. One pixel covers rounding differences between PDF extraction and
# hOCR export without hiding a real crop, rotation, or resample.
HOCR_PAGE_BOX_TOLERANCE = 1

A4_WIDTH_MM = 210
A4_HEIGHT_MM = 297

# Number of fractional digits shown in ranged scan-option (spin button) size
# fields. Values are rounded to this precision for display, and arrow steps
# stay whole units. This constant is the single knob controlling the precision.
FRACTIONAL_DIGITS = 2

DRAGGER_TOOL = "dragger"
SELECTOR_TOOL = "selector"
SELECTORDRAGGER_TOOL = "selectordragger"

_90_DEGREES = 90
_180_DEGREES = 180
_270_DEGREES = 270
_100_PERCENT = 100

_LOCAL_TZ = dt.datetime.now().astimezone().tzinfo

THUMBNAIL = 100  # pixels
VIEWER_MIN_SIZE = 100  # minimum on-screen size of the image view and canvases

# Dialog content padding, in pixels. GTK3 derived the content-area inset from
# the active theme; GTK4 has no equivalent, and Gtk.Box spacing defaults to 0,
# so both are fixed here. DIALOG_CONTENT_MARGIN insets the content area from
# the window edge; DIALOG_ROW_SPACING separates the blocks appended to the
# content area and the widgets within each row.
DIALOG_CONTENT_MARGIN = 12
DIALOG_ROW_SPACING = 6

# GTK3's GtkDialog took the gap between action buttons from the theme; GTK4's
# action area is a plain GtkBox with spacing 0, so restore a consistent gap
# between adjacent action buttons.
DIALOG_BUTTON_SPACING = 6

# Minimum message-column width in the message dialog so localized headers and
# metadata cannot squeeze or hide the message. Message lists fit their content
# height up to this fraction of the monitor's height, falling back to the fixed
# pixel height when no monitor geometry is available.
MESSAGE_MIN_COLUMN_WIDTH = 280
MESSAGE_MAX_CONTENT_HEIGHT_FRACTION = 0.75
MESSAGE_MAX_CONTENT_HEIGHT = 600

# The Preferences notebook pages scroll inside this bounded default height, so
# a long user-defined tool list cannot grow the window past a small screen.
PREFERENCES_DEFAULT_HEIGHT = 600

# Maximum pause, in whole seconds, between automatic flatbed batch pages.
MAX_FLATBED_SCAN_DELAY_SECONDS = 60

APPLICATION_ID = 223562788
USER_VERSION = 3


# Sentinel telling a document operation to insert at the start of the list.
INSERT_AT_START = "<start>"


class Sided(str, Enum):
    """Whether the source document is single- or double-sided."""

    SINGLE = "single"
    DOUBLE = "double"


class SideToScan(str, Enum):
    """Which side of a double-sided document the next pass scans."""

    FACING = "facing"
    REVERSE = "reverse"
