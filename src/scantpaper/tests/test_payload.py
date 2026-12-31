"""Tests for the typed thread payload declarations."""

from __future__ import annotations

import scantpaper.payload


def test_payload_module_is_importable() -> None:
    """Importing the payload module executes its typing-only declarations."""
    assert scantpaper.payload.__name__ == "scantpaper.payload"
