"""Shared contract for the ApplicationWindow mixins.

The mixins split window behaviour into manageable modules, but they cooperate
through attributes and helpers owned by the composed window. Declaring that
surface here keeps the coupling explicit for type checkers and test fixtures
without moving any method bodies.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from gi.repository import Gtk

    from scantpaper.basethread import Response
    from scantpaper.dialog.sane import SaneScanDialog
    from scantpaper.dropdown import DropDown


class WindowContract:
    """State and shared helpers available to every window mixin."""

    settings: dict[str, Any]
    slist: Any = None
    view: Any = None
    t_canvas: Any = None
    a_canvas: Any = None
    builder: Any = None
    session: Any = None
    post_process_progress: Any = None
    print_settings: Any = None
    clipboard: Any = None

    _configfile: Any = None
    _lockfd: Any = None
    _current_page: Any = None
    _text_editor: Any = None
    _ann_editor: Any = None
    _rotate_controls: Any = None
    _args: Any = None
    _actions: dict[str, Any]
    _dependencies: dict[str, Any]
    _ocr_engine: list[list[str] | str]
    _hpaned: Any = None
    _hpanei: Any = None
    _vpanei: Any = None
    _windowc: Any = None
    _windowo: Any = None
    _windowu: Any = None
    _windowi: Any = None
    _windowe: Any = None
    _windowr: Any = None
    _windowp: Any = None
    _windows: Any = None
    _scan_progress: Any = None
    _unpaper: Any = None
    _pref_udt_cmbx: Any = None
    _scan_udt_cmbx: Any = None
    _scan_udt_hbox: Any = None
    _scan_udt_button: Any = None
    _pdf_email: Any = None
    _crashed_session_locks: list[object]
    _alternate_flatbed_count: int = 0
    _alternate_rotation_button: Any = None
    _suppress_full_display: bool = False
    _skip_ocr_batch: bool = False
    _scan_progress_cancel_signal: int | None = None
    _device_list_from_cache: bool = False

    if TYPE_CHECKING:
        # Helpers provided by other mixins or the composed ApplicationWindow.
        def _ask_question(self, **kwargs: object) -> object: ...
        def _display_callback(self, response: Response) -> None: ...
        def _display_image(self, pageid: str) -> None: ...
        def _error_callback(self, response: Response) -> None: ...
        def _finished_process_callback(
            self, widget: SaneScanDialog, process: str
        ) -> None: ...
        def _pack_viewer_tools(self) -> None: ...
        def _pages_saved(self, message: str) -> bool: ...
        def _process_error_callback(
            self, widget: Gtk.Widget, process: str, msg: str, signal: int | None
        ) -> None: ...
        def _set_active_layer(self, mode: str) -> None: ...
        def _show_crashed_sessions(self, *, report_empty: bool = False) -> None: ...
        def _show_message_dialog(self, **kwargs: object) -> None: ...
        def _update_uimanager(self) -> None: ...
        def _restart(self) -> None: ...
        def _update_post_save_hooks(self) -> None: ...
        def _add_udt_combobox(self, hbox: Gtk.Box) -> DropDown: ...
        def _list_of_page_uuids(self) -> list[str]: ...

        # Helpers inherited from Gtk.ApplicationWindow/Gtk.Window.
        def get_application(self, *_args: object, **_kwargs: object) -> object:
            """Return the owning Gtk.Application."""
            ...

        def activate_action(self, *_args: object, **_kwargs: object) -> object:
            """Activate a window action."""
            ...

        def get_width(self) -> int:
            """Return the window width."""
            ...

        def get_height(self) -> int:
            """Return the window height."""
            ...
