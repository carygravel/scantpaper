"""Tests for the main-window UI definition (app.ui)."""

from __future__ import annotations

import pathlib
from typing import TYPE_CHECKING, cast

import gi
import pytest

from scantpaper.app_window import ApplicationWindow
from scantpaper.imageview import ImageView

if TYPE_CHECKING:
    from collections.abc import Callable

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

APP_UI = pathlib.Path(__file__).parent.parent / "app.ui"


pytestmark = pytest.mark.integration


def _pump_gtk(iterations: int = 80) -> None:
    """Iterate the main context until GTK settles."""
    context = GLib.MainContext.default()
    for _ in range(iterations):
        context.iteration(may_block=False)


def _pump_until(predicate: Callable[[], bool], iterations: int = 2000) -> bool:
    """Iterate the main context until predicate() holds (or the cap is hit).

    A fixed iteration budget is unreliable in a long test session, where
    the display can be busy or a window needs many extra passes to become
    properly mapped before its popup surface can appear. Pumps on every
    pass so each iteration always lets GTK make progress.
    """
    context = GLib.MainContext.default()
    result = False
    for _ in range(iterations):
        context.iteration(may_block=False)
        if predicate():
            result = True
            break
    return result


def test_pump_until_gives_up_when_the_predicate_never_holds() -> None:
    """The wait helper pumps to the cap when the predicate stays false.

    The smoke test's own waits succeed on an early check, so without this
    test the loop-continue exit of ``_pump_until`` would only run when a
    slow display makes them wait; pinning it here keeps the helper's
    branches deterministic on every machine.
    """
    calls: list[int] = []

    def never() -> bool:
        calls.append(len(calls))
        return False

    assert not _pump_until(never, iterations=3)
    assert calls == [0, 1, 2]


@pytest.fixture
def ui_builder() -> Gtk.Builder:
    """Return a Gtk.Builder loaded from the real app.ui."""
    builder = Gtk.Builder()
    builder.add_from_file(str(APP_UI))
    return builder


def _top_level_labels(model: Gio.MenuModel) -> list[str]:
    labels: list[str] = []
    for i in range(model.get_n_items()):
        value = model.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_LABEL, None)
        labels.append(cast("str", value.get_string()) if value is not None else "")
    return labels


def _menu_action_names(model: Gio.MenuModel) -> list[str]:
    """Return every action name referenced by the menu model, recursively."""
    names: list[str] = []
    for i in range(model.get_n_items()):
        action = model.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_ACTION, None)
        if action is not None:
            names.append(cast("str", action.get_string()))
        for link in (Gio.MENU_LINK_SECTION, Gio.MENU_LINK_SUBMENU):
            submenu = model.get_item_link(i, link)
            if submenu is not None:
                names.extend(_menu_action_names(submenu))
    return names


def test_menubar_is_an_in_window_popover_menu_bar(ui_builder: Gtk.Builder) -> None:
    """The window presents the menus itself as a Gtk.PopoverMenuBar."""
    bar = ui_builder.get_object("menubar")
    assert isinstance(bar, Gtk.PopoverMenuBar), (
        "menus must be in-window, not exported for the desktop shell"
    )

    main_vbox = ui_builder.get_object("main_vbox")
    assert main_vbox.get_first_child() is bar, "menubar sits above the toolbar"
    assert bar.get_next_sibling() is ui_builder.get_object("toolbar")


def test_menubar_exposes_the_top_level_menus(ui_builder: Gtk.Builder) -> None:
    """The menu model keeps every top-level menu and its actions."""
    bar = cast("Gtk.PopoverMenuBar", ui_builder.get_object("menubar"))
    model = bar.get_menu_model()

    assert _top_level_labels(model) == [
        "_File",
        "_Edit",
        "_View",
        "_Tools",
        "_Help",
    ]

    # A representative item keeps its action: File -> New is win.new.
    file_menu = model.get_item_link(0, Gio.MENU_LINK_SUBMENU)
    assert file_menu is not None
    section = file_menu.get_item_link(0, Gio.MENU_LINK_SECTION)
    assert section is not None
    action = section.get_item_attribute_value(0, Gio.MENU_ATTRIBUTE_ACTION, None)
    assert action is not None
    assert action.get_string() == "win.new"


def test_file_menu_exposes_import_hocr(ui_builder: Gtk.Builder) -> None:
    """The File menu links the hOCR import action."""
    bar = cast("Gtk.PopoverMenuBar", ui_builder.get_object("menubar"))
    file_menu = bar.get_menu_model().get_item_link(0, Gio.MENU_LINK_SUBMENU)
    assert file_menu is not None
    section = file_menu.get_item_link(0, Gio.MENU_LINK_SECTION)
    assert section is not None

    actions = []
    for i in range(section.get_n_items()):
        value = section.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_ACTION, None)
        if value is not None:
            actions.append(value.get_string())

    assert "win.import-hocr" in actions


def test_view_menu_exposes_clear_image_selection(ui_builder: Gtk.Builder) -> None:
    """The View menu links the image-selection clear action."""
    bar = cast("Gtk.PopoverMenuBar", ui_builder.get_object("menubar"))
    view_menu = bar.get_menu_model().get_item_link(2, Gio.MENU_LINK_SUBMENU)
    assert view_menu is not None

    assert "win.clear-image-selection" in _menu_action_names(view_menu)


def _menu_items(model: Gio.MenuModel) -> list[tuple[str, str, str | None]]:
    """Return (label, action, target) for every item, recursively."""
    items: list[tuple[str, str, str | None]] = []
    for i in range(model.get_n_items()):
        label = model.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_LABEL, None)
        action = model.get_item_attribute_value(i, Gio.MENU_ATTRIBUTE_ACTION, None)
        target = model.get_item_attribute_value(i, "target", None)
        if action is not None:
            items.append(
                (
                    cast("str", label.get_string()) if label is not None else "",
                    cast("str", action.get_string()),
                    cast("str", target.get_string()) if target is not None else None,
                )
            )
        for link in (Gio.MENU_LINK_SECTION, Gio.MENU_LINK_SUBMENU):
            submenu = model.get_item_link(i, link)
            if submenu is not None:
                items.extend(_menu_items(submenu))
    return items


def test_context_menus_are_arrowless_popover_menus(
    ui_builder: Gtk.Builder,
) -> None:
    """Both context menus use a model-driven popover menu with no arrow."""
    for name in ("detail_popup", "thumb_popup"):
        popup = ui_builder.get_object(name)
        assert isinstance(popup, Gtk.PopoverMenu)
        assert popup.get_menu_model() is not None
        assert not popup.get_has_arrow()
        assert popup.get_halign() == Gtk.Align.START
        assert popup.get_position() == Gtk.PositionType.BOTTOM


def test_context_menus_expose_the_menu_role(ui_builder: Gtk.Builder) -> None:
    """Both context menus expose the accessible menu role."""
    for name in ("detail_popup", "thumb_popup"):
        popup = ui_builder.get_object(name)
        assert popup.get_accessible_role() == Gtk.AccessibleRole.MENU


def _label_texts(widget: Gtk.Widget) -> list[str]:
    """Return every label text below widget, in tree order."""
    texts = [cast("str", widget.get_text())] if isinstance(widget, Gtk.Label) else []
    child = widget.get_first_child()
    while child is not None:
        texts.extend(_label_texts(child))
        child = child.get_next_sibling()
    return texts


def _menu_button_labels(popover: Gtk.Widget) -> dict[str, Gtk.Widget]:
    """Return the generated menu-item widgets keyed by their label text."""
    buttons: dict[str, Gtk.Widget] = {}

    def visit(widget: Gtk.Widget) -> None:
        if (
            isinstance(widget, Gtk.Accessible)
            and widget.get_accessible_role() == Gtk.AccessibleRole.MENU_ITEM
        ):
            buttons[next(iter(_label_texts(widget)), "")] = widget
        child = widget.get_first_child()
        while child is not None:
            visit(child)
            child = child.get_next_sibling()

    visit(popover)
    return buttons


def test_context_menu_sensitivity_follows_actions(
    ui_builder: Gtk.Builder,
) -> None:
    """A menu item is insensitive while its action is disabled."""
    _require_display(Gdk.Display.get_default())

    group = Gio.SimpleActionGroup()
    tooltype = Gio.SimpleAction.new_stateful(
        "tooltype", GLib.VariantType("s"), GLib.Variant("s", "selector")
    )
    group.add_action(tooltype)
    for name in (
        "zoom-100",
        "zoom-to-fit",
        "zoom-in",
        "zoom-out",
        "rotate-90",
        "rotate-180",
        "rotate-270",
        "crop-selection",
        "cut",
        "copy",
        "delete",
        "properties",
    ):
        group.add_action(Gio.SimpleAction.new(name, None))
    paste = Gio.SimpleAction.new("paste", None)
    paste.set_enabled(False)
    group.add_action(paste)

    window = Gtk.Window(title="context-menu-sensitivity")
    window.insert_action_group("win", group)
    popup = ui_builder.get_object("detail_popup")
    popup.set_parent(window)
    window.present()
    popup.popup()
    assert _pump_until(popup.get_mapped), "menu is shown"

    buttons = _menu_button_labels(popup)
    assert not buttons["Paste"].get_sensitive()
    assert buttons["Paste"].get_visible()
    assert buttons["Copy"].get_sensitive()

    paste.set_enabled(True)
    _pump_gtk()
    assert buttons["Paste"].get_sensitive()

    popup.popdown()
    window.set_visible(False)
    _pump_gtk()


def test_detail_context_menu_actions_and_tool_targets(
    ui_builder: Gtk.Builder,
) -> None:
    """The image-view menu keeps its commands and its tool radio group."""
    popup = cast("Gtk.PopoverMenu", ui_builder.get_object("detail_popup"))
    model = popup.get_menu_model()
    assert model is not None

    assert [(action, target) for _, action, target in _menu_items(model)] == [
        ("win.tooltype", "dragger"),
        ("win.tooltype", "selector"),
        ("win.tooltype", "selectordragger"),
        ("win.zoom-100", None),
        ("win.zoom-to-fit", None),
        ("win.zoom-in", None),
        ("win.zoom-out", None),
        ("win.rotate-90", None),
        ("win.rotate-180", None),
        ("win.rotate-270", None),
        ("win.crop-selection", None),
        ("win.cut", None),
        ("win.copy", None),
        ("win.paste", None),
        ("win.delete", None),
        ("win.properties", None),
    ]


def test_thumb_context_menu_actions(ui_builder: Gtk.Builder) -> None:
    """The thumbnail menu keeps its commands in the existing order."""
    popup = cast("Gtk.PopoverMenu", ui_builder.get_object("thumb_popup"))
    model = popup.get_menu_model()
    assert model is not None

    items = _menu_items(model)
    assert [action for _, action, _ in items] == [
        "win.save",
        "win.email",
        "win.print",
        "win.select-all",
        "win.select-odd",
        "win.select-even",
        "win.select-invert",
        "win.rotate-90",
        "win.rotate-180",
        "win.rotate-270",
        "win.crop-selection",
        "win.cut",
        "win.copy",
        "win.paste",
        "win.delete",
        "win.clear-ocr",
        "win.properties",
    ]
    assert [label for label, _, _ in items][3:7] == [
        "Select _All",
        "Select _Odd",
        "Select E_ven",
        "_Invert selection",
    ]


def test_toolbar_exposes_clear_image_selection(ui_builder: Gtk.Builder) -> None:
    """The clear action sits next to the selection tools on the toolbar."""
    button = cast("Gtk.Button", ui_builder.get_object("toolbutton_clear_selection"))
    assert isinstance(button, Gtk.Button)
    assert button.get_action_name() == "win.clear-image-selection"
    assert button.get_icon_name() == "edit-clear"
    assert button.get_tooltip_text() == "Clear image selection"

    selectordragger = ui_builder.get_object("toolbutton_selectordragger")
    assert button.get_prev_sibling() is selectordragger


class _MenuAnchorStub:
    """Bare handler object exposing the real right-click methods under test.

    The function attributes bind the production method bodies to this
    object so the popover anchoring can be exercised without constructing
    a full application window.
    """

    _handle_clicks = ApplicationWindow._handle_clicks
    _show_popover_at_pointer = ApplicationWindow._show_popover_at_pointer

    def __init__(self) -> None:
        """Initialise with plain containers instead of production state."""
        self.settings: dict[str, object] = {}
        self.detail_popup: Gtk.Popover | None = None
        self._thumb_popup: Gtk.Popover | None = None


def _popover_offset(popover: Gtk.Widget) -> tuple[float, float] | None:
    """Return the popover's position from the window's surface origin.

    A GtkPopover lives on its own popup surface. The X11 surface exposes
    get_position_x/y (the Gdk.Popup interface), which gives the popover's
    top-left relative to the parent surface (the window), so the anchoring
    can be asserted without drawing on non-project X tooling. Returns None
    while the popover is not mapped (e.g. not yet shown).
    """
    surface = popover.get_surface()
    if surface is None or not surface.get_mapped():
        return None
    # float() turns the unknown GDK return into a real float for the
    # checker; the concrete values are already floats at runtime.
    return float(surface.get_position_x()), float(surface.get_position_y())


def test_popover_offset_surface_states() -> None:
    """The offset helper distinguishes absent, unmapped and mapped surfaces.

    The smoke test only ever observes a mapped surface (it pumps until the
    popover appears), so the "surface exists but is not yet mapped" arm of
    the guard would otherwise be timing-dependent. Driving all three states
    with plain stubs pins the branches deterministically.
    """

    class _Surface:
        def __init__(self, *, mapped: bool) -> None:
            self._mapped = mapped

        def get_mapped(self) -> bool:
            return self._mapped

        def get_position_x(self) -> float:
            return 3.0

        def get_position_y(self) -> float:
            return 4.0

    class _Popover:
        def __init__(self, surface: _Surface | None) -> None:
            self._surface = surface

        def get_surface(self) -> _Surface | None:
            return self._surface

    # cast() keeps the duck-typed stubs past the widget-typed parameter.
    widget = cast("Gtk.Widget", _Popover(None))
    assert _popover_offset(widget) is None
    assert _popover_offset(cast("Gtk.Widget", _Popover(_Surface(mapped=False)))) is None
    assert _popover_offset(cast("Gtk.Widget", _Popover(_Surface(mapped=True)))) == (
        3.0,
        4.0,
    )


def _require_display(display: Gdk.Display | None) -> None:
    """Skip the current test when GTK has no display to show popovers on.

    ``display`` is passed in so the no-display branch is reachable under
    pytest-xvfb, where a display always exists; the smoke test below
    supplies ``Gdk.Display.get_default()``, and this guard's own test
    supplies ``None``.
    """
    if display is None:
        pytest.skip("requires a display")


def test_context_menu_skips_without_a_display() -> None:
    """The GUI smoke test skips cleanly when GTK starts without a display."""
    with pytest.raises(pytest.skip.Exception):
        _require_display(None)


def _offset_after_show(
    stub: _MenuAnchorStub,
    view: Gtk.Widget,
    popup: Gtk.Popover,
    x: int,
    y: int,
) -> tuple[float, float]:
    """Show a popover through the real anchor helper and return its offset."""
    assert not popup.get_has_arrow()
    stub._show_popover_at_pointer(  # ty: ignore[invalid-argument-type]
        popup, view, float(x), float(y)
    )
    captured: list[tuple[float, float] | None] = [None]

    def mapped() -> bool:
        captured[0] = _popover_offset(popup)
        return captured[0] is not None

    assert _pump_until(mapped), "context popover is shown and mapped"
    offset = captured[0]
    assert offset is not None
    popup.popdown()
    _pump_gtk()
    return offset


def test_context_menu_anchors_at_the_pointer(ui_builder: Gtk.Builder) -> None:
    """The right-click popover opens at the pointer, not the window corner.

    GTK3's popup_at_pointer() anchored the menu at the cursor; the GTK4
    port showed a popover parented to the whole window with a bare
    popup(), which pinned it to the window's top-left corner. Driving the
    real handler with a real popover from app.ui, two right-clicks must
    land the menu at two different pointer positions, moving toward the
    clicks, instead of staying put at the corner.
    """
    _require_display(Gdk.Display.get_default())

    view = ImageView()
    view.set_size_request(700, 500)
    window = Gtk.Window(title="context-menu-anchor")
    window.set_child(view)
    stub = _MenuAnchorStub()
    stub.detail_popup = ui_builder.get_object("detail_popup")
    stub._thumb_popup = ui_builder.get_object("thumb_popup")
    # Production parents the popovers to the window once at startup
    # (_parent_context_popovers) before any right-click can show them.
    stub.detail_popup.set_parent(window)
    stub._thumb_popup.set_parent(window)
    # Before any right-click the popover is unmapped; this exercises the
    # not-yet-shown branch of the offset helper.
    detail = stub.detail_popup
    assert detail is not None
    assert not detail.get_has_arrow()
    assert _popover_offset(detail) is None
    # The stub is deliberately not an ApplicationWindow (it only needs the
    # two bound methods), so the receiver type does not match.
    ApplicationWindow._add_secondary_click_controller(
        stub,  # ty: ignore[invalid-argument-type]
        view,
    )
    window.present()
    # Give the window a chance to map before right-clicking; a popover can
    # only appear on a realized, mapped parent window.
    assert _pump_until(
        lambda: window.get_surface() is not None and window.get_surface().get_mapped(),
    ), "window is mapped before the first right-click"

    gesture = next(
        controller
        for controller in view.observe_controllers()
        if isinstance(controller, Gtk.GestureClick)
        and controller.props.button == Gdk.BUTTON_SECONDARY
    )

    def offset_after_click(x: int, y: int) -> tuple[float, float]:
        gesture.emit("pressed", 1, float(x), float(y))
        assert stub.detail_popup is not None
        captured: list[tuple[float, float] | None] = [None]

        def mapped() -> bool:
            captured[0] = _popover_offset(stub.detail_popup)
            return captured[0] is not None

        # Capture the position while polling so the value read back is the
        # one that was observed mapped (no re-read can race an unmapping).
        assert _pump_until(mapped), "detail popover is shown and mapped"
        offset = captured[0]
        assert offset is not None
        stub.detail_popup.popdown()
        _pump_gtk()
        return offset

    first = offset_after_click(200, 150)
    second = offset_after_click(420, 280)

    # The menu follows a right-click toward the lower-right instead of
    # staying pinned to the window's top-left corner.
    assert second[0] > first[0] + 50, "menu moves right with the pointer"
    assert second[1] > first[1] + 50, "menu moves down with the pointer"

    thumb = stub._thumb_popup
    assert thumb is not None
    thumb_first = _offset_after_show(stub, view, thumb, 200, 150)
    thumb_second = _offset_after_show(stub, view, thumb, 420, 280)
    assert thumb_second[0] > thumb_first[0] + 50, "thumb menu moves with the click"
    assert thumb_second[1] > thumb_first[1] + 50, "thumb menu moves down with the click"

    # Hiding (rather than destroying) the window avoids a GTK crash that a
    # later window construction in the same process hits when the parent is
    # destroyed after a popover was mapped: the orphaned popup surface's
    # teardown corrupts the CSS/render state. The hidden window is unmapped;
    # no test enumerates toplevels, so it cannot interfere.
    window.set_visible(False)
    _pump_gtk()
