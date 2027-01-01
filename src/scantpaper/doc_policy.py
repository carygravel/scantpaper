"""Pure validation and transformation helpers for documents and DocThread."""

from __future__ import annotations

import contextlib
import datetime as dt
import re
import sys
from typing import TYPE_CHECKING, Protocol, cast

import tesserocr

from scantpaper.bboxtree import unescape_utf8
from scantpaper.const import APPLICATION_ID, HOCR_PAGE_BOX_TOLERANCE
from scantpaper.i18n import _
from scantpaper.tesseract import (
    ENGINE_MODE_COMBINED,
    ENGINE_MODE_DEFAULT,
    ENGINE_MODE_LEGACY,
    ENGINE_MODE_LSTM,
    page_segmentation_modes,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    from PIL import Image

# tesserocr engine mode for each stored OCR engine mode.
_ENGINE_MODE_OEM: dict[str, tesserocr.OEM] = {
    ENGINE_MODE_DEFAULT: tesserocr.OEM.DEFAULT,
    ENGINE_MODE_LSTM: tesserocr.OEM.LSTM_ONLY,
    ENGINE_MODE_LEGACY: tesserocr.OEM.TESSERACT_ONLY,
    ENGINE_MODE_COMBINED: tesserocr.OEM.TESSERACT_LSTM_COMBINED,
}

_PSM_AUTO: tesserocr.PSM = cast("tesserocr.PSM", tesserocr.PSM.AUTO)

# Numeric page segmentation modes that the UI offers.
_OFFERED_PAGE_SEGMENTATION_MODES = {
    int(cast("str", stored))
    for stored, *_rest in page_segmentation_modes
    if cast("str", stored) != ""
}

# Angles that swap a page's width and height (and its x/y resolution).
_SWAP_ANGLES = (-270, -90, 90, 270)


class HocrTreeLike(Protocol):
    """Minimal Bboxtree surface needed to extract hOCR page text."""

    def each_bbox(self) -> Iterable[Mapping[str, object]]:
        """Iterate over the tree's boxes."""

    def json(self) -> str:
        """Serialise the tree to JSON."""


def page_segmentation_mode(value: object) -> tesserocr.PSM:
    """Return the page segmentation mode for a stored value."""
    try:
        numeric = int(cast("str", value))
    except (TypeError, ValueError):
        return _PSM_AUTO
    if numeric not in _OFFERED_PAGE_SEGMENTATION_MODES:
        return _PSM_AUTO
    return cast("tesserocr.PSM", numeric)


def engine_mode(value: object) -> tesserocr.OEM:
    """Return the tesserocr engine mode for a stored value."""
    return _ENGINE_MODE_OEM.get(
        cast("str", value), cast("tesserocr.OEM", tesserocr.OEM.DEFAULT)
    )


def loggerise(variables: object) -> object:
    """Replace binary payloads in log arguments with a safe placeholder."""
    logger_vars = None
    if variables:
        tuple_flag = False
        if isinstance(variables, tuple):
            tuple_flag = True
        logger_vars = list(cast("Iterable[object]", variables))
        for i, item in enumerate(logger_vars):
            if isinstance(item, (bytes, bytearray)):
                logger_vars[i] = "binary data"
            elif isinstance(item, (tuple, list)):
                logger_vars[i] = loggerise(logger_vars[i])
        if tuple_flag:
            logger_vars = tuple(logger_vars)
    return logger_vars


def validate_snapshot_application_id(
    snapshot: Path, application_id: int | None
) -> None:
    """Reject a database that does not belong to scantpaper."""
    if application_id is not None and application_id != APPLICATION_ID:
        msg = (
            f"{snapshot} is not a scantpaper session file "
            f"(application_id={application_id})"
        )
        raise TypeError(msg)


def calculate_crop_tuples(
    options: dict[str, object], image: Image.Image
) -> tuple[
    tuple[int, int, int, int],
    tuple[int, int, int, int],
    tuple[int, int, int, int],
]:
    """Return crop, second-half, and second-size tuples for a split."""
    position = int(cast("int", options["position"]))
    if options["direction"] == "v":
        width = position
        height = image.height
        right = width
        bottom = 0
        width2 = image.width - width
        height2 = height
    else:
        width = image.width
        height = position
        right = 0
        bottom = height
        width2 = width
        height2 = image.height - height

    return cast(
        "tuple[tuple[int, int, int, int], tuple[int, int, int, int], tuple[int, int, int, int]]",
        (
            (0, 0, width, height),
            (right, bottom, right + width2, bottom + height2),
            (right, bottom, width2, height2),
        ),
    )


def rotation_swaps_axes(angle: int) -> bool:
    """Return whether rotating by angle swaps width and height."""
    return angle in _SWAP_ANGLES


def rotated_page_size(
    angle: int, width: int | None, height: int | None
) -> tuple[int | None, int | None]:
    """Return the page dimensions after rotating by angle."""
    if rotation_swaps_axes(angle):
        return height, width
    return width, height


def rotated_page_resolution(
    angle: int, resolution: tuple[float, float, str] | None
) -> tuple[float, float, str] | None:
    """Return the page resolution after rotating by angle."""
    if rotation_swaps_axes(angle) and resolution is not None:
        return resolution[1], resolution[0], resolution[2]
    return resolution


def hocr_page_box_error(
    position: int,
    bbox: Sequence[int] | None,
    width: int,
    height: int,
) -> str | None:
    """Return an error message when an hOCR page box does not match the page."""
    if bbox is None:
        return _("The hOCR page for page %(page)i has no page box.") % {
            "page": position
        }
    found_width, found_height = bbox[2], bbox[3]
    if (
        bbox[0] != 0
        or bbox[1] != 0
        or abs(found_width - width) > HOCR_PAGE_BOX_TOLERANCE
        or abs(found_height - height) > HOCR_PAGE_BOX_TOLERANCE
    ):
        return _(
            "The hOCR page for page %(page)i is "
            "%(found_width)ix%(found_height)i, but the page is "
            "%(width)ix%(height)i."
        ) % {
            "page": position,
            "found_width": found_width,
            "found_height": found_height,
            "width": width,
            "height": height,
        }
    return None


def hocr_tree_text(tree: HocrTreeLike) -> str | None:
    """Return the tree JSON only when it contains at least one text box."""
    if any(box.get("text") for box in tree.each_bbox()):
        return tree.json()
    return None


def is_placeholder_title(value: str) -> bool:
    """Check whether a title is a placeholder such as 'Untitled'."""
    return value.strip().strip("'").strip().lower() == "untitled"


def extract_metadata(info: Mapping[str, object]) -> dict[str, object]:
    """Extract document metadata fields from file information."""
    metadata: dict[str, object] = {}
    for key, value in info.items():
        if (
            re.search(
                r"(author|title|subject|keywords)",
                key,
                re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
            and value != "NONE"
            and not (
                key == "title"
                and is_placeholder_title(unescape_utf8(cast("str", value)))
            )
        ):
            metadata[key] = unescape_utf8(cast("str", value))

    if "datetime" in info and info["format"] in ["Portable Document Format", "DJVU"]:
        # before python 3.11, fromisoformat() did not understand Z==UTC, or TZs without minutes
        if sys.version_info < (3, 11):
            if info["datetime"][-1] == "Z":
                info["datetime"] = info["datetime"][:-1] + "+00:00"
            elif re.search(
                r"^\d\d\d\d-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d$", str(info["datetime"])
            ):
                info["datetime"] = cast("str", info["datetime"]) + ":00"
        with contextlib.suppress(ValueError):
            metadata["datetime"] = dt.datetime.fromisoformat(
                cast("str", info["datetime"])
            )

    return metadata
