"""Test importing TIFF."""

from __future__ import annotations

import pathlib
import subprocess
import tempfile
import threading
import time
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from PIL import Image

from scantpaper import config
from scantpaper.const import REAL_TOOL_WAIT_MS
from scantpaper.document import Document
from scantpaper.helpers import exec_command_run
from scantpaper.loop_helpers import safe_mainloop

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import SimpleNamespace
    from typing import TextIO


pytestmark = pytest.mark.integration


def test_import_tiff(
    rose_tif: str, temp_db: object, get_page_sync: Callable[..., object]
) -> None:
    """Test importing basic TIFF."""
    slist = Document(db=temp_db.name)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

    slist.import_files(
        paths=[rose_tif],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", "TIFF imported correctly"


def test_import_tiff_with_units(
    temp_tif: object, temp_db: object, get_page_sync: Callable[..., object]
) -> None:
    """Test importing TIFF with units."""
    subprocess.run(
        [
            config.CONVERT_COMMAND,
            "rose:",
            "-units",
            "PixelsPerInch",
            "-density",
            "72x72",
            temp_tif.name,
        ],
        check=True,
    )

    slist = Document(db=temp_db.name)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

    slist.import_files(
        paths=[temp_tif.name],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", "TIFF imported correctly"


def test_import_tiff_with_error(
    rose_tif: str, read_only_session: SimpleNamespace
) -> None:
    """Test importing TIFF."""
    with tempfile.TemporaryDirectory() as dirname:
        slist = Document(dir=dirname)

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

        asserts = 0

        read_only_session.read_only = True

        def error_cb(*args: object) -> None:
            nonlocal asserts
            message = args[-1] if len(args) > 1 else args[0].status
            assert message, "error_cb"
            asserts += 1
            read_only_session.read_only = False

        slist.import_files(
            paths=[rose_tif],
            error_callback=error_cb,
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        def queued_cb(_response: object) -> None:
            nonlocal asserts
            if asserts == 1:
                asserts += 1
                read_only_session.read_only = True

        slist.import_files(
            paths=[rose_tif],
            queued_callback=queued_cb,
            error_callback=error_cb,
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        assert asserts == 3, "all callbacks run"


def test_import_multipage_tiff(rose_tif: str, temp_db: object) -> None:
    """Test importing TIFF."""
    with tempfile.NamedTemporaryFile(suffix=".tif") as temp_tif2:
        subprocess.run(["tiffcp", rose_tif, rose_tif, temp_tif2.name], check=True)

        slist = Document(db=temp_db.name)

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

        slist.import_files(
            paths=[temp_tif2.name],
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        assert len(slist.data) == 2, "imported 2 pages"


def test_import_linked_tiff(
    rose_tif: str, temp_db: object, get_page_sync: Callable[..., object]
) -> None:
    """Test importing TIFF."""
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_tif = pathlib.Path(temp_dir) / "test.tif"
        subprocess.run(["ln", "-s", rose_tif, temp_tif], check=True)
        img = Image.open(rose_tif)
        img.load()  # verify file is readable

        slist = Document(db=temp_db.name)

        mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

        slist.import_files(
            paths=[str(temp_tif)],
            finished_callback=lambda _response: mlp.quit(),
        )
        mlp.run()

        page = get_page_sync(slist.thread, id=1)
        assert page.image_object.mode == "RGB", "TIFF imported correctly"


def test_import_multiple_tiffs_with_corrupt(
    temp_db: object, rose_tif: str, clean_up_files: Callable[[list[str]], None]
) -> None:
    """Test importing TIFF."""
    slist = Document(db=temp_db.name)
    paths = [rose_tif for _ in range(9)]

    # insert a zero-length file
    subprocess.run(["touch", "5.tif"], check=True)
    paths.insert(4, "5.tif")

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

    asserts = 0

    def error_cb(response: object) -> None:
        nonlocal asserts
        assert response.status == "Error importing zero-length file 5.tif.", (
            "caught error importing corrupt file"
        )
        asserts += 1

    slist.import_files(
        paths=paths,
        error_callback=error_cb,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    assert len(slist.data) == 9, "imported 9 pages"
    assert asserts == 1, "all callbacks run"

    #########################

    clean_up_files(["5.tif"])


def test_cancel_import_tiff(
    rose_tif: str,
    temp_db: object,
    import_in_mainloop: Callable[..., None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test importing TIFF."""
    img = Image.open(rose_tif)
    img.load()  # verify file is readable

    slist = Document(db=temp_db.name)

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)

    asserts = 0
    finished_cb = MagicMock()

    def cancelled_cb(_response: object) -> None:
        nonlocal asserts
        assert len(slist.data) == 0, "TIFF not imported"
        asserts += 1
        mlp.quit()

    slist.import_files(
        paths=[rose_tif],
        finished_callback=finished_cb,
    )
    slist.cancel(cancelled_cb)

    mlp.run()

    assert asserts == 1, "all callbacks run"
    assert not finished_cb.called, "no error callback called"

    import_in_mainloop(slist, [rose_tif], timeout=REAL_TOOL_WAIT_MS)
    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", (
        "TIFF imported correctly after cancelling previous import"
    )


def test_cancel_kills_registered_pidfile_process(temp_db: object) -> None:
    """Test cancel() kills a process spawned through a registered pidfile."""
    slist = Document(db=temp_db.name)
    pidfile = slist.create_pidfile({})
    assert pidfile is not None

    result = {}

    def run_sleep() -> None:
        result["proc"] = exec_command_run(
            ["sleep", "30"], cast("TextIO | None", pidfile), check=False
        )

    worker = threading.Thread(target=run_sleep)
    worker.start()

    # Wait until the spawn pid has been written to the pidfile
    pid = ""
    for _ in range(200):
        pidfile.seek(0)
        pid = pidfile.read().strip()
        if pid:
            break
        time.sleep(0.01)
    assert pid, "spawn pid written to pidfile"
    assert pidfile in slist.thread.running_pids, "pidfile registered while running"

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    cancelled = []

    def cancelled_callback(_response: object) -> None:
        cancelled.append(True)
        mlp.quit()

    slist.cancel(cancelled_callback)
    mlp.run()

    assert cancelled, "cancel callback ran"
    worker.join(timeout=5)
    assert not worker.is_alive(), "sleep process was killed"
    assert pidfile not in slist.thread.running_pids, "pidfile deregistered after cancel"
