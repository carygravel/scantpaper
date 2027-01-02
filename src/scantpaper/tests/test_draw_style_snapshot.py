"""Snapshot-level regression for draw-time CSS style safety."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]

pytestmark = pytest.mark.integration

_SNAPSHOT_SCRIPT = r"""
import sys

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from scantpaper.canvas import Canvas
from scantpaper.const import IN_PROCESS_WAIT_MS
from scantpaper.imageview import ImageView

CSS = b'''
.imageview {
  color: rgb(10, 20, 30);
  background-color: rgb(250, 240, 230);
  border: 2px solid rgb(1, 2, 3);
  outline: 3px solid rgb(4, 5, 6);
}
.background {
  color: rgb(30, 20, 10);
  background-color: rgb(10, 200, 30);
  border: 5px solid rgb(200, 10, 20);
  outline: 4px solid rgb(99, 88, 77);
  padding: 7px;
}
.imageview.transparent {
  color: rgb(5, 50, 90);
  background-color: rgba(20, 120, 220, 0.5);
  border: 1px solid rgb(220, 120, 20);
  outline: 2px solid rgb(12, 34, 56);
}
.rubberband {
  color: rgb(255, 255, 0);
  background-color: rgba(255, 0, 0, 0.4);
  border: 2px solid rgb(255, 0, 0);
  outline: 2px solid rgb(0, 255, 0);
}
'''


class CountingImageView(ImageView):
    def __init__(self):
        super().__init__()
        self.draws = 0

    def _draw_func(self, area, context, width, height):
        self.draws += 1
        super()._draw_func(area, context, width, height)


class CountingCanvas(Canvas):
    def __init__(self):
        super().__init__()
        self.draws = 0

    def _draw_func(self, area, context, width, height):
        self.draws += 1
        super()._draw_func(area, context, width, height)


view = None
canvas = None


class App(Gtk.Application):
    def do_activate(self):
        global view, canvas
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        window = Gtk.ApplicationWindow(application=self)
        window.set_default_size(400, 240)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        box.set_homogeneous(True)

        view = CountingImageView()
        pixbuf = GdkPixbuf.Pixbuf.new(
            GdkPixbuf.Colorspace.RGB, True, 8, 120, 90
        )
        pixbuf.fill(0x80FF0000)
        view.set_pixbuf(pixbuf, zoom_to_fit=False)
        view_selection = Gdk.Rectangle()
        view_selection.x, view_selection.y = 10, 10
        view_selection.width, view_selection.height = 50, 40
        view.set_selection(view_selection)

        canvas = CountingCanvas()
        canvas.set_page_extent(150, 150)
        canvas_selection = Gdk.Rectangle()
        canvas_selection.x, canvas_selection.y = 20, 20
        canvas_selection.width, canvas_selection.height = 40, 30
        canvas.selection = canvas_selection

        box.append(view)
        box.append(canvas)
        window.set_child(box)
        window.present()

        ticks = 0

        def tick():
            nonlocal ticks
            ticks += 1
            view.queue_draw()
            canvas.queue_draw()
            if ticks >= 20 and view.draws >= 5 and canvas.draws >= 5:
                self.quit()
            return GLib.SOURCE_CONTINUE

        GLib.timeout_add(10, tick)
        GLib.timeout_add(IN_PROCESS_WAIT_MS, self.quit)


app = App()
rc = app.run([])
if (
    rc != 0
    or view is None
    or canvas is None
    or view.draws < 5
    or canvas.draws < 5
):
    view_draws = None if view is None else view.draws
    canvas_draws = None if canvas is None else canvas.draws
    print(
        f"snapshot failed rc={rc} view_draws={view_draws} canvas_draws={canvas_draws}",
        file=sys.stderr,
        flush=True,
    )
    sys.exit(1)
print(f"snapshot ok view_draws={view.draws} canvas_draws={canvas.draws}", flush=True)
sys.exit(0)
"""


def test_repeated_snapshot_without_css_cache() -> None:
    """Real widgets repaint safely with synthetic temporary-class styles."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(REPO_ROOT / "src"), env.get("PYTHONPATH", "")]
    ).rstrip(os.pathsep)
    env["GTK_DEBUG"] = "no-css-cache"
    env["GTK_THEME"] = "Adwaita"
    env["GDK_DISABLE"] = "gl"
    env["GSK_RENDERER"] = "cairo"

    result = subprocess.run(
        [sys.executable, "-c", _SNAPSHOT_SCRIPT],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "snapshot ok" in result.stdout
