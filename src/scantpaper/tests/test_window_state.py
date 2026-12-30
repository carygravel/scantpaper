"""Unit tests for plain application-window state collaborators."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from scantpaper.window_state import (
    ActionState,
    active_layer_for_split,
    active_layer_setting,
    clear_metadata_if_enabled,
    layer_for_page,
    layer_on_screen,
    layer_page,
    layer_visibility,
)

if TYPE_CHECKING:
    from collections.abc import Mapping


class FakeAction:
    """Record action enablement without constructing Gio actions."""

    def __init__(self, *, enabled: bool = False) -> None:
        """Create an action with the given initial state."""
        self.enabled = enabled

    def set_enabled(self, *, enabled: bool) -> None:
        """Set the enabled flag."""
        self.enabled = enabled

    def get_enabled(self) -> bool:
        """Return the enabled flag."""
        return self.enabled


class FakeWindow:
    """Record calls to hide a window."""

    def __init__(self) -> None:
        """Create a visible fake window."""
        self.visible = True

    def set_visible(self, *, visible: bool) -> None:
        """Set the visibility flag."""
        self.visible = visible


def _actions(*names: str) -> dict[str, FakeAction]:
    return {name: FakeAction() for name in names}


def test_set_page_actions_updates_present_and_ignores_absent() -> None:
    """All present page actions follow selection; absent names are ignored."""
    actions = _actions("cut", "copy", "delete")
    del actions["copy"]
    state = ActionState(actions, {})

    state.set_page_actions(selected=True)

    assert actions["cut"].enabled
    assert actions["cut"].get_enabled()
    assert "copy" not in actions
    assert actions["delete"].enabled


def test_remove_unavailable_dependencies() -> None:
    """Missing unpaper, OCR, and OSD disable or remove their actions."""
    actions = _actions("unpaper", "ocr", "auto-rotate")
    actions["unpaper"].enabled = True
    state = ActionState(actions, {"unpaper": False, "ocr": False, "osd": False})

    state.remove_unavailable()
    state.remove_unavailable()

    assert "unpaper" not in actions
    assert not actions["ocr"].enabled
    assert not actions["auto-rotate"].enabled

    missing = ActionState({}, {"unpaper": False, "ocr": False, "osd": False})
    missing.remove_unavailable()


def test_remove_unavailable_keeps_present_dependencies() -> None:
    """Available dependencies leave their actions untouched."""
    actions = _actions("unpaper", "ocr", "auto-rotate")
    for action in actions.values():
        action.enabled = True
    state = ActionState(actions, {})

    state.remove_unavailable()

    assert all(action.enabled for action in actions.values())


def test_update_send_save_with_pages() -> None:
    """Pages enable email, print, save, and hOCR import when available."""
    actions = _actions("email", "print", "save")
    state = ActionState(actions, {"xdg": True})

    state.update_send_save(has_pages=True)

    assert all(action.enabled for action in actions.values())
    assert "import-hocr" not in actions


def test_update_send_save_without_pages_hides_email_window() -> None:
    """No pages disable document actions and hide the email dialog."""
    actions = _actions("email", "print", "save", "import-hocr")
    for action in actions.values():
        action.enabled = True
    window = FakeWindow()
    state = ActionState(actions, {"xdg": True})

    state.update_send_save(has_pages=False, email_window=window)

    assert not any(action.enabled for action in actions.values())
    assert not window.visible


def test_update_send_save_without_xdg_skips_email() -> None:
    """Without xdg, email stays untouched in both page states."""
    actions = _actions("email", "print", "save", "import-hocr")
    actions["email"].enabled = True
    window = FakeWindow()
    state = ActionState(actions, {"xdg": False})

    state.update_send_save(has_pages=True, email_window=window)
    assert actions["email"].enabled
    assert window.visible

    state.update_send_save(has_pages=False, email_window=window)
    assert actions["email"].enabled
    assert window.visible
    assert not actions["save"].enabled


def test_update_send_save_tolerates_missing_email() -> None:
    """A missing email action and window are ignored."""
    state = ActionState(_actions("save"), {"xdg": True})
    state.update_send_save(has_pages=True)
    state.update_send_save(has_pages=False, email_window=FakeWindow())
    with_email = ActionState(_actions("email", "save"), {"xdg": True})
    with_email.update_send_save(has_pages=False)
    assert not with_email.actions["email"].enabled


def test_update_history_updates_present_actions() -> None:
    """Undo and redo follow the supplied history flags."""
    actions = _actions("undo", "redo")
    state = ActionState(actions, {})

    state.update_history(can_undo=True, can_redo=False)

    assert actions["undo"].enabled
    assert not actions["redo"].enabled


def test_update_history_tolerates_missing_actions() -> None:
    """Missing undo and redo actions are ignored."""
    state = ActionState({}, {})
    state.update_history(can_undo=True, can_redo=True)


@pytest.mark.parametrize(
    ("settings", "expected"),
    [
        ({"editmode": "text"}, "text"),
        ({"editmode": "annotation"}, "annotation"),
        ({"editmode": "image"}, "text"),
        ({}, "text"),
    ],
)
def test_active_layer_setting(settings: Mapping[str, object], expected: str) -> None:
    """Persisted valid layers win; missing or invalid values default to text."""
    assert active_layer_setting(settings) == expected


@pytest.mark.parametrize(
    ("active_layer", "settings", "expected"),
    [
        ("annotation", {}, "annotation"),
        ("text", {"editmode": "annotation"}, "text"),
        (None, {"editmode": "annotation"}, "annotation"),
        ("image", {"editmode": "annotation"}, "annotation"),
        ("image", {}, "text"),
    ],
)
def test_active_layer_for_split(
    active_layer: str | None,
    settings: Mapping[str, object],
    expected: str,
) -> None:
    """Split views prefer the last layer, then the persisted setting."""
    assert active_layer_for_split(active_layer, settings) == expected


@pytest.mark.parametrize(
    ("viewer_tools", "page_num", "current_page", "visible"),
    [
        ("vertical", 0, 0, "yes"),
        ("tabbed", 1, 0, "yes"),
        ("tabbed", 0, 1, "no"),
        ("tabbed", None, 2, "yes"),
        ("tabbed", None, 0, "no"),
    ],
)
def test_layer_on_screen(
    viewer_tools: str,
    page_num: int | None,
    current_page: int | None,
    visible: str,
) -> None:
    """Only the tabbed image page hides the active layer's canvas."""
    assert layer_on_screen(viewer_tools, page_num, current_page) is (visible == "yes")


@pytest.mark.parametrize(
    ("active_layer", "viewer_tools", "page_num", "expected"),
    [
        ("text", "vertical", 0, (True, False)),
        ("annotation", "vertical", 0, (False, True)),
        ("text", "tabbed", 1, (True, False)),
        ("annotation", "tabbed", 0, (False, False)),
        ("text", "tabbed", None, (True, False)),
    ],
)
def test_layer_visibility(
    active_layer: str,
    viewer_tools: str,
    page_num: int | None,
    expected: tuple[bool, bool],
) -> None:
    """Control bars follow both the active layer and the visible tab."""
    assert layer_visibility(active_layer, viewer_tools, page_num, 1) == expected


def test_layer_page_and_page_selection() -> None:
    """Layer modes map to notebook pages and back, preserving image-tab state."""
    assert layer_page("text") == 1
    assert layer_page("annotation") == 2
    assert layer_for_page(1, None, {}) == "text"
    assert layer_for_page(2, None, {}) == "annotation"
    assert layer_for_page(0, "annotation", {}) == "annotation"
    assert layer_for_page(0, None, {"editmode": "annotation"}) == "annotation"
    assert layer_for_page(0, None, {}) == "text"


def _metadata_settings(*, enabled: bool) -> dict[str, object]:
    return {
        "clear-metadata-on-new-document": enabled,
        "title": "Old title",
        "author": "Old author",
        "subject": "Old subject",
        "keywords": "old, keywords",
        "datetime offset": timedelta(days=2),
        "title-suggestions": ["Old title"],
        "author-suggestions": ["Old author"],
        "subject-suggestions": ["Old subject"],
        "keywords-suggestions": ["old, keywords"],
    }


def test_clear_metadata_if_enabled_resets_defaults_and_dialogs() -> None:
    """An enabled preference clears defaults and refreshes existing dialogs."""
    settings = _metadata_settings(enabled=True)
    save_dialog = MagicMock()
    email_dialog = MagicMock()
    email_dialog.get_visible.return_value = False

    clear_metadata_if_enabled(settings, [save_dialog, email_dialog, None])

    assert settings["title"] is None
    assert settings["author"] is None
    assert settings["subject"] is None
    assert settings["keywords"] is None
    assert settings["datetime offset"] == timedelta(seconds=0)
    assert settings["title-suggestions"] == ["Old title"]
    assert settings["author-suggestions"] == ["Old author"]
    assert settings["subject-suggestions"] == ["Old subject"]
    assert settings["keywords-suggestions"] == ["old, keywords"]
    save_dialog.clear_metadata.assert_called_once_with()
    email_dialog.clear_metadata.assert_called_once_with()


@pytest.mark.parametrize("settings", [{}, _metadata_settings(enabled=False)])
def test_clear_metadata_if_enabled_noop_when_disabled(
    settings: dict[str, object],
) -> None:
    """A disabled or missing preference leaves metadata and dialogs alone."""
    before = settings.copy()
    dialog = MagicMock()

    clear_metadata_if_enabled(settings, [dialog])

    assert settings == before
    dialog.clear_metadata.assert_not_called()
