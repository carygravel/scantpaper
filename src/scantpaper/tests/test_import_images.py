"""Test importing PPM."""

from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from scantpaper import config
from scantpaper.const import IN_PROCESS_WAIT_MS
from scantpaper.document import Document
from scantpaper.loop_helpers import safe_mainloop

if TYPE_CHECKING:
    from collections.abc import Callable


pytestmark = pytest.mark.integration


def test_import_ppm(
    temp_db: object, temp_ppm: object, get_page_sync: Callable[..., object]
) -> None:
    """Test importing PPM."""
    subprocess.run([config.CONVERT_COMMAND, "rose:", temp_ppm.name], check=True)

    slist = Document(db=temp_db.name)

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    slist.import_files(
        paths=[temp_ppm.name],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.mode == "RGB", "PPM imported correctly"


def test_import_truncated_ppm(
    temp_db: object, temp_pnm: object, get_page_sync: Callable[..., object]
) -> None:
    """Test importing a truncated PPM still gives a full-size page."""
    # build a cropped (i.e. too little data compared with header) pnm
    # to test padding code
    with subprocess.Popen(
        (config.CONVERT_COMMAND, "rose:", "-"), stdout=subprocess.PIPE
    ) as rose:
        output = rose.stdout.read()
        rose.wait()
        temp_pnm.write(output)
        temp_pnm.flush()
        os.fsync(temp_pnm.fileno())
        temp_pnm.seek(0)
        temp_pnm.truncate(1000)

    slist = Document(db=temp_db.name)

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    slist.import_files(
        paths=[temp_pnm.name],
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_object.size == (70, 46), "padded pnm imported at full size"
    assert page.image_object.mode == "RGB", "padded pnm imported as RGB"


def test_import_corrupt_png(temp_png: object, temp_db: object) -> None:
    """Test importing PNG."""
    slist = Document(db=temp_db.name)

    mlp = safe_mainloop(IN_PROCESS_WAIT_MS)

    asserts = 0

    def error_cb(response: object) -> None:
        nonlocal asserts
        assert (
            response.status == f"Error importing zero-length file {temp_png.name}."
        ), "caught errors importing file"
        asserts += 1
        mlp.quit()

    finished_cb = MagicMock()

    slist.import_files(
        paths=[temp_png.name],
        error_callback=error_cb,
        finished_callback=finished_cb,
    )
    mlp.run()

    assert asserts == 1, "all callbacks run"
    assert not finished_cb.called, "no finished callback called"
