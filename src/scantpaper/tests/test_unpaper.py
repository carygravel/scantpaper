"""Test unpaper."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, cast

import gi
import pytest
from PIL import Image, ImageDraw

from scantpaper import config
from scantpaper.const import (
    A4_HEIGHT_MM,
    A4_WIDTH_MM,
    DIALOG_ROW_SPACING,
    POINTS_PER_INCH,
    REAL_TOOL_WAIT_MS,
)
from scantpaper.dialog import Dialog
from scantpaper.document import Document
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.tests.environment import requires_tool
from scantpaper.tests.widget_helpers import emit_spinbutton_enter
from scantpaper.unpaper import Unpaper, count_active_children

if TYPE_CHECKING:
    from collections.abc import Callable

    from scantpaper.basethread import Response

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

pytestmark = pytest.mark.integration


def test_unpaper_program_version(mocker: pytest.MockerFixture) -> None:
    """Test Unpaper.program_version caching and retrieval."""
    unpaper = Unpaper()
    assert unpaper._version is None
    mocker.patch("scantpaper.dependencies.program_version", return_value="6.2")
    assert unpaper.program_version() == "6.2"
    assert unpaper._version == "6.2"
    # Subsequent call should use cached version
    assert unpaper.program_version() == "6.2"


@requires_tool("unpaper")
def test_version() -> None:
    """Test unpaper version."""
    unpaper = Unpaper()
    assert unpaper.program_version() is not None, "version"


def test_unpaper_defaults_and_cmdline() -> None:
    """Test unpaper dialog."""
    unpaper = Unpaper()

    assert unpaper.get_option("direction") == "ltr", "default direction"

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    spaced_rows = [
        child
        for child in vbox.observe_children()
        if isinstance(child, Gtk.Box) and child.get_spacing() == DIALOG_ROW_SPACING
    ]
    assert spaced_rows, "unpaper option rows are spaced"

    assert unpaper.get_cmdline() == [
        "unpaper",
        "--black-threshold",
        "0.33",
        "--border-margin",
        "0.0,0.0",
        "--deskew-scan-direction",
        "left,right",
        "--layout",
        "single",
        "--output-pages",
        "1",
        "--white-threshold",
        "0.9",
        "--overwrite",
        "%s",
        "%s",
        "%s",
    ], "Basic functionality > 0.3"

    unpaper = Unpaper({"layout": "double"})
    unpaper.add_options(vbox)
    assert unpaper.get_cmdline() == [
        "unpaper",
        "--black-threshold",
        "0.33",
        "--border-margin",
        "0.0,0.0",
        "--deskew-scan-direction",
        "left,right",
        "--layout",
        "double",
        "--output-pages",
        "1",
        "--white-threshold",
        "0.9",
        "--overwrite",
        "%s",
        "%s",
        "%s",
    ], "Defaults"

    assert unpaper.get_option("direction") == "ltr", "get_option"

    assert unpaper.get_options() == {
        "no-blackfilter": False,
        "output-pages": 1,
        "no-deskew": False,
        "no-border-scan": False,
        "no-noisefilter": False,
        "no-blurfilter": False,
        "white-threshold": 0.9,
        "layout": "double",
        "no-mask-scan": False,
        "no-mask-center": False,
        "no-grayfilter": False,
        "no-border-align": False,
        "black-threshold": 0.33,
        "deskew-scan-direction": "left,right",
        "border-margin": "0.0,0.0",
        "direction": "ltr",
    }, "get_options"

    #########################

    unpaper = Unpaper(
        {
            "white-threshold": "0.8",
            "black-threshold": "0.35",
        },
    )

    assert unpaper.get_cmdline() == [
        "unpaper",
        "--black-threshold",
        "0.35",
        "--deskew-scan-direction",
        "left,right",
        "--layout",
        "single",
        "--output-pages",
        "1",
        "--white-threshold",
        "0.8",
        "--overwrite",
        "%s",
        "%s",
        "%s",
    ], "no GUI"

    #########################

    unpaper = Unpaper({"layout": "double"})
    unpaper.add_options(vbox)
    unpaper.set_options({"output-pages": 2})

    assert unpaper.get_cmdline() == [
        "unpaper",
        "--black-threshold",
        "0.33",
        "--border-margin",
        "0.0,0.0",
        "--deskew-scan-direction",
        "left,right",
        "--layout",
        "double",
        "--output-pages",
        "2",
        "--white-threshold",
        "0.9",
        "--overwrite",
        "%s",
        "%s",
        "%s",
    ], "output-pages = 2"


@requires_tool("unpaper")
def test_unpaper(
    temp_pbm: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    temp_db: object,
    get_page_sync: Callable[..., object],
) -> None:
    """Test unpaper."""
    unpaper = Unpaper()
    paper_sizes: dict[str, object] = {
        "A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0},
        "US Letter": {"x": 216, "y": 279, "l": 0, "t": 0},
        "US Legal": {"x": 216, "y": 356, "l": 0, "t": 0},
    }
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "-size",
            "210x297",
            "-depth",
            "1",
            "label:The quick brown fox",
            "-border",
            "2x2",
            "-bordercolor",
            "black",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            "-density",
            "300",
            temp_pbm.name,
        ],
        check=True,
    )
    slist = Document(db=temp_db.name)
    slist.set_paper_sizes(paper_sizes)

    import_in_mainloop(slist, [temp_pbm.name])

    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == 25.74208754208754, "Resolution of imported image"

    asserts = 0

    def display_cb(response: Response) -> None:
        nonlocal asserts
        if isinstance(response.info, dict) and "row" in response.info:
            assert True, "Triggered display callback"
            asserts += 1

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.unpaper(
        page=slist.data[0][2],
        options={"command": unpaper.get_cmdline()},
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == 25.74208754208754, "Resolution of processed image"


@requires_tool("unpaper")
def test_unpaper2(
    temp_pnm: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    set_resolution_in_mainloop: Callable[[object, str, float, float], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test unpaper."""
    unpaper = Unpaper()
    paper_sizes: dict[str, object] = {
        "A4": {"x": A4_WIDTH_MM, "y": A4_HEIGHT_MM, "l": 0, "t": 0},
        "US Letter": {"x": 216, "y": 279, "l": 0, "t": 0},
        "US Legal": {"x": 216, "y": 356, "l": 0, "t": 0},
    }
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "label:The quick brown fox",
            "-size",
            "255x350",
            "-depth",
            "1",
            "-border",
            "2x2",
            "-bordercolor",
            "black",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            "-density",
            "300",
            temp_pnm.name,
        ],
        check=True,
    )
    slist = Document(db=temp_db.name)
    slist.set_paper_sizes(paper_sizes)

    import_in_mainloop(slist, [temp_pnm.name])

    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == POINTS_PER_INCH, (
        "non-standard size pnm imports with 72 PPI"
    )

    set_resolution_in_mainloop(slist, cast("str", cast("object", 1)), 300, 300)
    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == 300, (
        "simulated having imported non-standard pnm with 300 PPI"
    )

    asserts = 0

    def display_cb(response: Response) -> None:
        nonlocal asserts
        if isinstance(response.info, dict) and "row" in response.info:
            assert True, "Triggered display callback"
            asserts += 1

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.unpaper(
        page=slist.data[0][2],
        options={"command": unpaper.get_cmdline()},
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == 300, "Resolution of processed image"


@requires_tool("unpaper")
def test_unpaper3(
    temp_pnm: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    clean_up_files: Callable[[list[str]], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test unpaper."""
    unpaper = Unpaper({"output-pages": 2, "layout": "double"})
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "label:The quick brown fox",
            "-depth",
            "1",
            "-border",
            "2x2",
            "-bordercolor",
            "black",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            "-density",
            "300",
            "1.pnm",
        ],
        check=True,
    )
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "label:The slower lazy dog",
            "-depth",
            "1",
            "-border",
            "2x2",
            "-bordercolor",
            "black",
            "-family",
            "DejaVu Sans",
            "-pointsize",
            "12",
            "-density",
            "300",
            "2.pnm",
        ],
        check=True,
    )
    subprocess.run(
        [config.CONVERT_COMMAND, "xc:black", "-size", "100x100", "black.pnm"],
        check=True,
    )
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "1.pnm",
            "black.pnm",
            "2.pnm",
            "+append",
            temp_pnm.name,
        ],
        check=True,
    )
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_pnm.name])

    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == POINTS_PER_INCH, "Resolution of imported image"

    asserts = 0

    def display_cb(response: Response) -> None:
        nonlocal asserts
        if isinstance(response.info, dict) and "row" in response.info:
            assert True, "Triggered display callback"
            asserts += 1

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.unpaper(
        page=slist.data[0][2],
        options={"command": unpaper.get_cmdline()},
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 2, "all callbacks run"
    page = get_page_sync(slist.thread, id=1)
    assert page.resolution[0] == POINTS_PER_INCH, "Resolution of 1st page"
    page = get_page_sync(slist.thread, id=2)
    assert page.resolution[0] == POINTS_PER_INCH, "Resolution of 2nd page"

    #########################

    clean_up_files(["1.pnm", "black.pnm", "2.pnm"])


@requires_tool("unpaper")
def test_unpaper_rtl(
    temp_pnm: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test unpaper."""
    unpaper = Unpaper({"output-pages": 2, "layout": "double", "direction": "rtl"})

    # Image dimensions
    height = 200
    strip_width = 5
    width = 200 * 2 + strip_width
    x1 = [0, height + strip_width]
    x2 = [height, width]
    in_level = [(0, 255, 0), (255, 0, 0)]

    # Create image
    img = Image.new("RGB", (width, height), "black")
    draw = ImageDraw.Draw(img)

    # Draw left (green) & right (red) strips
    for i in [0, 1]:
        draw.rectangle(
            [x1[i], 0, x2[i], height],
            fill=in_level[i],
        )

    img.save(temp_pnm.name)
    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_pnm.name])

    asserts = 0

    def display_cb(response: Response) -> None:
        nonlocal asserts
        if isinstance(response.info, dict) and "row" in response.info:
            assert True, "Triggered display callback"
            asserts += 1

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.unpaper(
        page=slist.data[0][2],
        options={
            "command": unpaper.get_cmdline(),
            "direction": unpaper.get_option("direction"),
        },
        display_callback=display_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert asserts == 2, "all callbacks run"

    out_level = []
    for i in [0, 1]:
        page = get_page_sync(slist.thread, id=i + 1)
        out_level.append(page.image_object.getpixel((100, 100)))

    def close(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
        """Return whether two RGB pixels differ by no more than 8 in any channel."""
        return all(abs(c1 - c2) <= 8 for c1, c2 in zip(a, b, strict=False))

    assert len(in_level) == 2, "rtl"
    assert len(out_level) == 2, "rtl"
    assert close(in_level[0], out_level[1]), "rtl"
    assert close(in_level[1], out_level[0]), "rtl"


def test_unpaper_ui_fractional_thresholds() -> None:
    """White/black threshold spins show locale fractions and reject bad input."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    white = unpaper.options["white-threshold"]["widget"]
    black = unpaper.options["black-threshold"]["widget"]

    assert isinstance(white, Gtk.SpinButton)
    assert isinstance(black, Gtk.SpinButton)
    assert white.get_numeric() is False
    assert black.get_numeric() is False
    assert white.get_value() == 0.9
    assert white.get_text() == "0.9"
    assert black.get_value() == 0.33
    assert black.get_text() == "0.33"

    white.set_text("0.8")
    emit_spinbutton_enter(white)
    assert white.get_value() == 0.8
    assert white.get_text() == "0.8"

    white.set_text("0,8")
    emit_spinbutton_enter(white)
    assert white.get_value() == 0.8
    assert white.get_text() == "0.8"

    white.set_text("abc")
    emit_spinbutton_enter(white)
    assert white.get_value() == 0.8
    assert white.get_text() == "0.8"


def test_unpaper_ui_toggles() -> None:
    """Test UI interaction and toggles in Unpaper."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    options = unpaper.options

    # test dsbutton toggled (no-deskew)
    dsbutton = options["no-deskew"]["widget"]
    dframe = options["deskew-scan-direction"]["widget"]

    dsbutton.set_active(True)
    assert not dframe.get_sensitive()
    dsbutton.set_active(False)
    assert dframe.get_sensitive()

    # test deskew_scan_direction_button_cb (at least one active)
    checkbuttons = []

    def find_checkbuttons(widget: Gtk.Widget) -> None:
        if isinstance(widget, Gtk.CheckButton):
            checkbuttons.append(widget)
        else:
            for child in list(widget.observe_children()):
                find_checkbuttons(child)

    find_checkbuttons(dframe)

    for b in checkbuttons:
        b.set_active(False)
    # The last one should have been forced back to active
    assert any(b.get_active() for b in checkbuttons)

    # test no-border-scan toggle
    bsbutton = options["no-border-scan"]["widget"]
    babutton = options["no-border-align"]["widget"]
    bframe = options["border-align"]["widget"]

    bsbutton.set_active(True)
    assert not bframe.get_sensitive()
    assert not babutton.get_sensitive()
    bsbutton.set_active(False)
    assert babutton.get_sensitive()

    # test no-border-align toggle
    babutton.set_active(True)
    assert not bframe.get_sensitive()
    babutton.set_active(False)
    assert bframe.get_sensitive()


def test_unpaper_ui_border_margins() -> None:
    """Test border margin sensitivity based on alignment."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    options = unpaper.options
    bframe = options["border-align"]["widget"]
    bmframe = options["border-margin"]["widget"]

    checkbuttons = []

    def find_checkbuttons(widget: Gtk.Widget) -> None:
        if isinstance(widget, Gtk.CheckButton):
            checkbuttons.append(widget)
        else:
            for child in list(widget.observe_children()):
                find_checkbuttons(child)

    find_checkbuttons(bframe)

    # Deactivate all border align buttons
    for b in checkbuttons:
        b.set_active(False)

    assert not bmframe.get_sensitive()

    # Activate one
    checkbuttons[0].set_active(True)
    assert bmframe.get_sensitive()


def test_unpaper_mask_scan_sync() -> None:
    """Test no-mask-scan affecting no-mask-center sensitivity."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    options = unpaper.options
    msbutton = options["no-mask-scan"]["widget"]
    mcbutton = options["no-mask-center"]["widget"]

    msbutton.set_active(True)
    assert not mcbutton.get_sensitive()
    msbutton.set_active(False)
    assert mcbutton.get_sensitive()


def test_combobox_tooltip() -> None:
    """Test ComboBox tooltip change on selection."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    combobl = unpaper.options["layout"]["widget"]
    # Select 'double' (index 1)
    combobl.set_active(1)
    combobl.emit("changed")

    # test combobox_get_option returning None
    combobl.set_active(-1)
    assert unpaper._combobox_get_option("layout") is None


def test_combobox_tooltip_explicit() -> None:
    """Test ComboBox tooltip change on selection with explicit assertions."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    combobl = unpaper.options["layout"]["widget"]

    # Initially it might be 'single' or empty depending on how it's initialized
    # Select 'double' (index 1)
    combobl.set_active(1)
    combobl.emit("changed")
    assert combobl.get_tooltip_text()[:10] == "Two pages "

    # Select 'single' (index 0)
    combobl.set_active(0)
    combobl.emit("changed")
    assert combobl.get_tooltip_text()[:10] == "One page p"


def test_set_options_mixed_types() -> None:
    """Test set_options with various types including group ones."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)
    unpaper.set_options(
        {
            "layout": "double",
            "deskew-scan-direction": "top,bottom",
            "border-margin": "5,10",
        }
    )
    assert unpaper.get_option("layout") == "double"
    assert unpaper.get_option("deskew-scan-direction") == "bottom,top"  # sorted
    assert unpaper.get_option("border-margin") == "10.0,5.0"


def test_get_cmdline_branches() -> None:
    """Test get_cmdline branches."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)
    unpaper.set_options(
        {
            "no-deskew": True,
            "black-threshold": 0.5,
            "white-threshold": 0.8,
            "layout": "double",
            "output-pages": 2,
        }
    )
    cmd = unpaper.get_cmdline()
    assert "--no-deskew" in cmd
    assert "--black-threshold" in cmd
    assert "0.5" in cmd
    assert "--white-threshold" in cmd
    assert "0.8" in cmd
    assert "--output-pages" in cmd
    assert "2" in cmd


def test_count_active_children_empty_frame() -> None:
    """A frame without a child has no active children."""
    assert count_active_children(Gtk.Frame()) == 0


def _clean_up_notebook(vbox: Gtk.Box) -> Gtk.Notebook:
    """Return the options notebook appended to a Clean up content box."""
    return next(
        child for child in vbox.observe_children() if isinstance(child, Gtk.Notebook)
    )


def test_unpaper_rows_keep_their_natural_height() -> None:
    """Rows on the first Clean up page do not request vertical expansion."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)
    notebook = _clean_up_notebook(vbox)
    page = notebook.get_nth_page(0)

    assert not page.compute_expand(Gtk.Orientation.VERTICAL), (
        "the Deskew page claims surplus height"
    )
    for row in list(page.observe_children()):
        assert not row.compute_expand(Gtk.Orientation.VERTICAL), (
            f"{type(row).__name__} claims surplus height"
        )


def test_clean_up_rows_keep_natural_height_in_tall_dialog(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A tall Clean up dialog does not stretch the Deskew page rows."""
    unpaper = Unpaper()
    dialog = Dialog(title="unpaper options")
    vbox = dialog.get_content_area()
    unpaper.add_options(vbox)
    notebook = _clean_up_notebook(vbox)
    page = notebook.get_nth_page(0)
    rows = list(page.observe_children())
    natural_heights = [row.measure(Gtk.Orientation.VERTICAL, -1)[1] for row in rows]
    dialog.set_default_size(500, 1000)
    dialog.present()

    wait_until(lambda: dialog.get_mapped() and rows[0].get_height() > 0)

    for row, natural_height in zip(rows, natural_heights, strict=True):
        assert row.get_height() <= natural_height + 2, (
            f"{type(row).__name__} absorbed the surplus dialog height"
        )
    dialog.destroy()


def test_unpaper_border_scan_toggle_restores_align_frame() -> None:
    """Turning border scanning off restores the align frame when unused."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    options = unpaper.options
    bsbutton = options["no-border-scan"]["widget"]
    bframe = options["border-align"]["widget"]

    bsbutton.set_active(True)
    assert not bframe.get_sensitive()
    bsbutton.set_active(False)
    assert bframe.get_sensitive()


def test_unpaper_border_align_toggle_updates_margins_at_boundaries() -> None:
    """The border margin follows the number of active align choices."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    bframe = unpaper.options["border-align"]["widget"]
    bmframe = unpaper.options["border-margin"]["widget"]
    checkbuttons = []

    def find_checkbuttons(widget: Gtk.Widget) -> None:
        if isinstance(widget, Gtk.CheckButton):
            checkbuttons.append(widget)
        else:
            for child in list(widget.observe_children()):
                find_checkbuttons(child)

    find_checkbuttons(bframe)

    checkbuttons[0].set_active(True)
    assert bmframe.get_sensitive()
    checkbuttons[0].set_active(False)
    assert not bmframe.get_sensitive()


def test_unpaper_border_margin_sensitive_for_one_active_choice() -> None:
    """A single pre-selected align choice enables the border margin."""
    unpaper = Unpaper({"border-align": "left"})
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    assert unpaper.options["border-margin"]["widget"].get_sensitive()


def test_unpaper_output_pages_controls_direction_sensitivity() -> None:
    """The direction option is only meaningful for duplex output."""
    unpaper = Unpaper({"layout": "double"})
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    outpages = unpaper.options["output-pages"]["widget"]
    direction_row = unpaper.options["direction"]["widget"].get_parent()

    outpages.set_value(2)
    assert direction_row.get_sensitive()
    outpages.set_value(1)
    assert not direction_row.get_sensitive()


def test_unpaper_direction_starts_insensitive() -> None:
    """A single output page leaves the direction insensitive initially."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    direction_row = unpaper.options["direction"]["widget"].get_parent()

    assert not direction_row.get_sensitive()


def test_unpaper_options_notebook_expands() -> None:
    """The options notebook takes the available vertical space."""
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    notebook = _clean_up_notebook(vbox)

    assert notebook.get_vexpand() is True


def test_combobox_tooltip_ignores_out_of_range_selection(
    mocker: pytest.MockerFixture,
) -> None:
    """Out-of-range active indexes never index the tooltip list."""
    captured: dict[Gtk.Widget, list[Callable[..., None]]] = {}
    original_connect = Gtk.Widget.connect

    def capture_connect(
        widget: Gtk.Widget,
        signal: str,
        callback: Callable[..., None],
        *args: object,
        **kwargs: object,
    ) -> object:
        if signal == "changed":
            captured.setdefault(widget, []).append(callback)
        return original_connect(widget, signal, callback, *args, **kwargs)

    mocker.patch.object(Gtk.Widget, "connect", capture_connect)
    unpaper = Unpaper()
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    unpaper.add_options(vbox)

    combobl = unpaper.options["layout"]["widget"]
    callbacks = captured[combobl]
    option_count = len(unpaper.options["layout"]["options"])
    combobl.set_tooltip_text("sentinel")

    mocker.patch.object(combobl, "get_active", return_value=option_count)
    for callback in callbacks:
        callback(combobl)
    assert combobl.get_tooltip_text() == "sentinel"

    mocker.patch.object(combobl, "get_active", return_value=-1)
    for callback in callbacks:
        callback(combobl)
    assert combobl.get_tooltip_text() == "sentinel"


def test_set_options_before_building_widgets_is_ignored() -> None:
    """Options cannot be applied before their widgets exist."""
    unpaper = Unpaper()

    unpaper.set_options({"layout": "double"})

    assert unpaper.get_option("layout") == "single"
