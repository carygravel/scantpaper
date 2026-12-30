"""Plain state and action-dispatch helpers for the application window."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, Protocol, TypeVar, cast

from scantpaper.config import reset_document_metadata

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, MutableMapping

IMAGE_PAGE = 0
TEXT_PAGE = 1
ANNOTATION_PAGE = 2
EDIT_LAYERS = ("text", "annotation")

PAGE_ACTIONS = (
    "cut",
    "copy",
    "delete",
    "select-all",
    "select-odd",
    "select-even",
    "select-invert",
    "select-blank",
    "select-dark",
    "select-modified",
    "select-no-ocr",
    "clear-ocr",
    "properties",
    "tooltype",
    "viewtype",
    "editmode",
    "zoom-100",
    "zoom-to-fit",
    "zoom-in",
    "zoom-out",
    "rotate-90",
    "rotate-180",
    "rotate-270",
    "auto-rotate",
    "threshold",
    "reduce-colours",
    "brightness-contrast",
    "negate",
    "unsharp",
    "crop-dialog",
    "crop-selection",
    "unpaper",
    "split",
    "ocr",
    "user-defined",
)

SEND_SAVE_ACTIONS = ("print", "save", "import-hocr")


class ActionLike(Protocol):
    """Minimal action surface used by the window state collaborator."""

    def set_enabled(self, *, enabled: bool) -> None:
        """Enable or disable the action."""

    def get_enabled(self) -> bool:
        """Return whether the action is enabled."""


_ActionT = TypeVar("_ActionT", bound=ActionLike)


class MessageWindowLike(Protocol):
    """Minimal window surface for hiding the email dialog."""

    def set_visible(self, *, visible: bool) -> None:
        """Show or hide the window."""


class MetadataDialogLike(Protocol):
    """Minimal dialog surface for clearing pre-filled metadata."""

    def clear_metadata(self) -> None:
        """Clear the metadata fields."""


@dataclass
class ActionState(Generic[_ActionT]):
    """Apply action-availability decisions to a plain action mapping."""

    actions: MutableMapping[str, _ActionT]
    dependencies: Mapping[str, object]

    def set_page_actions(self, *, selected: bool) -> None:
        """Enable or disable actions that operate on selected pages."""
        for name in PAGE_ACTIONS:
            action = self.actions.get(name)
            if action is not None:
                action.set_enabled(enabled=selected)

    def remove_unavailable(self) -> None:
        """Disable or remove actions whose external dependencies are absent."""
        if not self.dependencies.get("unpaper", True):
            action = self.actions.pop("unpaper", None)
            if action is not None:
                action.set_enabled(enabled=False)
        if not self.dependencies.get("ocr", True):
            action = self.actions.get("ocr")
            if action is not None:
                action.set_enabled(enabled=False)
        if not self.dependencies.get("osd", True):
            action = self.actions.get("auto-rotate")
            if action is not None:
                action.set_enabled(enabled=False)

    def update_send_save(
        self,
        *,
        has_pages: bool,
        email_window: MessageWindowLike | None = None,
    ) -> None:
        """Enable or disable email, print, save, and hOCR import actions."""
        xdg = bool(self.dependencies.get("xdg", True))
        email = self.actions.get("email")
        if has_pages:
            if xdg and email is not None:
                email.set_enabled(enabled=True)
            for name in SEND_SAVE_ACTIONS:
                action = self.actions.get(name)
                if action is not None:
                    action.set_enabled(enabled=True)
            return

        if xdg and email is not None:
            email.set_enabled(enabled=False)
            if email_window is not None:
                email_window.set_visible(visible=False)
        for name in SEND_SAVE_ACTIONS:
            action = self.actions.get(name)
            if action is not None:
                action.set_enabled(enabled=False)

    def update_history(self, *, can_undo: bool, can_redo: bool) -> None:
        """Enable or disable undo and redo from the document history state."""
        undo = self.actions.get("undo")
        if undo is not None:
            undo.set_enabled(enabled=can_undo)
        redo = self.actions.get("redo")
        if redo is not None:
            redo.set_enabled(enabled=can_redo)


def active_layer_setting(settings: Mapping[str, object]) -> str:
    """Return the persisted active layer, defaulting to the text layer."""
    stored = settings.get("editmode")
    if stored in EDIT_LAYERS:
        return cast("str", stored)
    return "text"


def active_layer_for_split(
    active_layer: str | None, settings: Mapping[str, object]
) -> str:
    """Return the layer to show beside the image in a split view."""
    if active_layer in EDIT_LAYERS:
        return cast("str", active_layer)
    return active_layer_setting(settings)


def layer_on_screen(
    viewer_tools: str, page_num: int | None, current_page: int | None = None
) -> bool:
    """Return whether the active layer's canvas is currently shown."""
    if viewer_tools != "tabbed":
        return True
    if page_num is None:
        page_num = current_page
    return page_num != IMAGE_PAGE


def layer_visibility(
    active_layer: str | None,
    viewer_tools: str,
    page_num: int | None,
    current_page: int | None = None,
) -> tuple[bool, bool]:
    """Return whether the text and annotation control bars should be active."""
    layer = (
        active_layer if layer_on_screen(viewer_tools, page_num, current_page) else None
    )
    return layer == "text", layer == "annotation"


def layer_page(mode: str) -> int:
    """Return the notebook page index for a layer mode."""
    return TEXT_PAGE if mode == "text" else ANNOTATION_PAGE


def layer_for_page(
    page_num: int,
    active_layer: str | None,
    settings: Mapping[str, object],
) -> str:
    """Return the layer selected by a tab page number."""
    if page_num == TEXT_PAGE:
        return "text"
    if page_num == ANNOTATION_PAGE:
        return "annotation"
    return active_layer or active_layer_setting(settings)


def clear_metadata_if_enabled(
    settings: MutableMapping[str, object],
    dialogs: Iterable[MetadataDialogLike | None],
) -> None:
    """Clear metadata defaults and refresh open dialogs when enabled."""
    if not settings.get("clear-metadata-on-new-document", False):
        return
    reset_document_metadata(settings)
    for dialog in dialogs:
        if dialog is not None:
            dialog.clear_metadata()


def clear_metadata_if_empty(
    settings: MutableMapping[str, object],
    dialogs: Iterable[MetadataDialogLike | None],
    *,
    has_pages: bool,
) -> None:
    """Clear metadata when a page-removal action left no pages."""
    if has_pages:
        return
    clear_metadata_if_enabled(settings, dialogs)
