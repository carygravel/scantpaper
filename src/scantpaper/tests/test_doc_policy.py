"""Unit tests for pure document transformation and validation helpers."""

from __future__ import annotations

import datetime as dt
import unittest.mock
from pathlib import Path
from typing import cast

import pytest
import tesserocr
from PIL import Image

from scantpaper.const import APPLICATION_ID, HOCR_PAGE_BOX_TOLERANCE
from scantpaper.doc_policy import (
    calculate_crop_tuples,
    engine_mode,
    extract_metadata,
    hocr_page_box_error,
    hocr_tree_text,
    is_placeholder_title,
    loggerise,
    page_segmentation_mode,
    rotated_page_resolution,
    rotated_page_size,
    rotation_swaps_axes,
    validate_snapshot_application_id,
)
from scantpaper.tesseract import (
    ENGINE_MODE_COMBINED,
    ENGINE_MODE_DEFAULT,
    ENGINE_MODE_LEGACY,
    ENGINE_MODE_LSTM,
    page_segmentation_modes,
)


class _FakeHocrTree:
    """Minimal tree surface for hOCR text extraction."""

    def __init__(self, boxes: list[dict[str, object]], serialised: str) -> None:
        """Store boxes and JSON text."""
        self._boxes = boxes
        self._serialised = serialised

    def each_bbox(self) -> list[dict[str, object]]:
        """Return the configured boxes."""
        return self._boxes

    def json(self) -> str:
        """Return the configured JSON."""
        return self._serialised


def test_page_segmentation_mode_accepts_offered_modes_and_falls_back() -> None:
    """Offered numeric modes are kept; malformed or unknown values use auto."""
    offered = next(stored for stored, *_rest in page_segmentation_modes if stored != "")
    assert page_segmentation_mode(offered) == int(cast("str", offered))
    assert page_segmentation_mode("999") == tesserocr.PSM.AUTO
    assert page_segmentation_mode("not-a-number") == tesserocr.PSM.AUTO
    assert page_segmentation_mode(None) == tesserocr.PSM.AUTO


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (ENGINE_MODE_DEFAULT, tesserocr.OEM.DEFAULT),
        (ENGINE_MODE_LSTM, tesserocr.OEM.LSTM_ONLY),
        (ENGINE_MODE_LEGACY, tesserocr.OEM.TESSERACT_ONLY),
        (ENGINE_MODE_COMBINED, tesserocr.OEM.TESSERACT_LSTM_COMBINED),
        ("bogus", tesserocr.OEM.DEFAULT),
        (None, tesserocr.OEM.DEFAULT),
    ],
)
def test_engine_mode_maps_known_and_unknown_values(
    stored: object, expected: tesserocr.OEM
) -> None:
    """Known stored modes map to tesserocr values; unknown modes use default."""
    assert engine_mode(stored) == expected


def test_loggerise_replaces_binary_nested_payloads() -> None:
    """Binary values in tuples and lists become placeholders recursively."""
    assert loggerise(None) is None
    assert loggerise(()) is None
    assert loggerise((b"secret", bytearray(b"other"), (b"nested",), [b"list", 1])) == (
        "binary data",
        "binary data",
        ("binary data",),
        ["binary data", 1],
    )
    assert loggerise([b"x", [bytearray(b"y")]]) == [
        "binary data",
        ["binary data"],
    ]


def test_validate_snapshot_application_id_accepts_and_rejects() -> None:
    """Snapshots may have no id or scantpaper's id, not another app's id."""
    snapshot = Path("/tmp/session.sqlite")
    validate_snapshot_application_id(snapshot, None)
    validate_snapshot_application_id(snapshot, APPLICATION_ID)
    with pytest.raises(TypeError, match="not a scantpaper session file"):
        validate_snapshot_application_id(snapshot, APPLICATION_ID + 1)


def test_calculate_crop_tuples_vertical_and_horizontal() -> None:
    """Vertical and horizontal splits produce matching crop rectangles."""
    image = Image.new("RGB", (100, 200))
    assert calculate_crop_tuples({"direction": "v", "position": "40"}, image) == (
        (0, 0, 40, 200),
        (40, 0, 100, 200),
        (40, 0, 60, 200),
    )
    assert calculate_crop_tuples({"direction": "h", "position": 50}, image) == (
        (0, 0, 100, 50),
        (0, 50, 100, 200),
        (0, 50, 100, 150),
    )


@pytest.mark.parametrize(
    ("angle", "axes"),
    [
        (-360, "same"),
        (-270, "swap"),
        (-180, "same"),
        (-90, "swap"),
        (0, "same"),
        (90, "swap"),
        (180, "same"),
        (270, "swap"),
        (360, "same"),
    ],
)
def test_rotation_swaps_axes(angle: int, axes: str) -> None:
    """Only quarter turns swap page axes."""
    swaps = axes == "swap"
    assert rotation_swaps_axes(angle) is swaps
    assert rotated_page_size(angle, 10, 20) == ((20, 10) if swaps else (10, 20))
    resolution = (300.0, 600.0, "in")
    expected = (600.0, 300.0, "in") if swaps else resolution
    assert rotated_page_resolution(angle, resolution) == expected
    assert rotated_page_resolution(angle, None) is None


def test_hocr_page_box_error_reports_missing_bad_origin_and_size() -> None:
    """Missing, offset, and mismatched page boxes return diagnostics."""
    assert "has no page box" in str(hocr_page_box_error(2, None, 10, 20))
    assert hocr_page_box_error(2, [0, 0, 10, 20], 10, 20) is None
    tolerance = HOCR_PAGE_BOX_TOLERANCE
    assert hocr_page_box_error(2, [0, 0, 10 + tolerance, 20], 10, 20) is None
    assert "is 12x20, but the page is 10x20" in str(
        hocr_page_box_error(2, [0, 0, 12, 20], 10, 20)
    )
    assert "but the page is" in str(hocr_page_box_error(2, [0, 0, 10, 22], 10, 20))
    assert "but the page is" in str(hocr_page_box_error(2, [1, 0, 10, 20], 10, 20))
    assert "but the page is" in str(hocr_page_box_error(2, [0, 1, 10, 20], 10, 20))


def test_hocr_tree_text_requires_non_empty_text() -> None:
    """Trees with text serialise; empty or textless trees return None."""
    with_text = _FakeHocrTree([{"text": ""}, {"text": "word"}], '{"ok": true}')
    without_text = _FakeHocrTree([{"text": ""}], '{"ok": false}')
    assert hocr_tree_text(with_text) == '{"ok": true}'
    assert hocr_tree_text(without_text) is None
    assert hocr_tree_text(_FakeHocrTree([], "{}")) is None


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("Untitled", "placeholder"),
        ("  untitled  ", "placeholder"),
        ("'Untitled'", "placeholder"),
        ("UNTITLED", "placeholder"),
        ("La Voz de Galicia", "real"),
    ],
)
def test_is_placeholder_title(title: str, kind: str) -> None:
    """Placeholder titles ignore case, whitespace, and surrounding quotes."""
    assert is_placeholder_title(title) is (kind == "placeholder")


def test_extract_metadata_fields_escaping_and_datetime() -> None:
    """Metadata keeps known fields, drops placeholders/NONE, and parses dates."""
    info = {
        "author": "F\\303\\274\\303\\237",
        "title": "Untitled",
        "subject": "NONE",
        "keywords": "one, two",
        "unrelated": "ignored",
        "format": "Portable Document Format",
        "datetime": "2023-01-01T12:00:00Z",
    }
    metadata = extract_metadata(info)
    assert metadata == {
        "author": "Füß",
        "keywords": "one, two",
        "datetime": dt.datetime(2023, 1, 1, 12, 0, tzinfo=dt.timezone.utc),
    }

    no_date = extract_metadata(
        {"format": "Portable Document Format", "datetime": "not-a-date"}
    )
    assert "datetime" not in no_date
    other_format = extract_metadata({"format": "Other", "datetime": "not-a-date"})
    assert "datetime" not in other_format


def test_extract_metadata_legacy_datetime_normalisation() -> None:
    """Old Python parsers receive Z and hour-only timezone normalisation."""
    with unittest.mock.patch("sys.version_info", (3, 10)):
        utc = extract_metadata({"format": "DJVU", "datetime": "2023-01-01T12:00:00Z"})
        offset = extract_metadata(
            {
                "format": "Portable Document Format",
                "datetime": "2023-01-01T12:00:00+01",
            }
        )
        already_minutes = extract_metadata(
            {
                "format": "DJVU",
                "datetime": "2023-01-01T12:00:00+01:00",
            }
        )
    assert utc["datetime"] == dt.datetime(2023, 1, 1, 12, 0, tzinfo=dt.timezone.utc)
    assert offset["datetime"] == dt.datetime(
        2023,
        1,
        1,
        12,
        0,
        tzinfo=dt.timezone(dt.timedelta(hours=1)),
    )
    assert already_minutes["datetime"] == offset["datetime"]
