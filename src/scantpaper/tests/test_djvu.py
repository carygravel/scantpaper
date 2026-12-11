"""Tests for the DjVu payload helper."""

from __future__ import annotations

import locale
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from scantpaper.djvu import embed_payload

if TYPE_CHECKING:
    import pytest


def _expression_path(cmd: list[str]) -> str:
    """Return the temporary file path from a djvused command."""
    return cmd[3].rsplit(" ", 1)[-1]


def test_embed_payload_writes_utf8_under_ascii_locale(
    mocker: pytest.MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The payload is written as UTF-8 even when the locale encoding is ASCII."""
    contents: list[bytes] = []

    def fake_run(
        cmd: list[str], _pidfile: object, **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        contents.append(Path(_expression_path(cmd)).read_bytes())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(
        locale, "getpreferredencoding", lambda _do_setlocale=True: "ascii"
    )
    mocker.patch("scantpaper.djvu.exec_command_run", side_effect=fake_run)

    result = embed_payload(
        "out.djvu",
        "select 1; set-txt",
        "Příliš žluťoučký",
        dirname=str(tmp_path),
    )

    assert contents == ["Příliš žluťoučký".encode()]
    assert result.returncode == 0


def test_embed_payload_selects_page_and_forwards_pidfile(
    mocker: pytest.MockerFixture, tmp_path: Path
) -> None:
    """A page call selects the page, writes beside the output and forwards."""
    proc = subprocess.CompletedProcess([], 0, "", "")
    run = mocker.patch("scantpaper.djvu.exec_command_run", return_value=proc)
    pidfile = mocker.MagicMock()

    result = embed_payload(
        "out.djvu",
        "select 1; set-ant",
        "(maparea)",
        dirname=str(tmp_path),
        pidfile=pidfile,
    )

    cmd, passed_pidfile = run.call_args.args
    assert cmd[:2] == ["djvused", "out.djvu"]
    assert cmd[2] == "-e"
    assert cmd[3].startswith("select 1; set-ant ")
    assert Path(_expression_path(cmd)).parent == tmp_path
    assert cmd[4] == "-s"
    assert passed_pidfile is pidfile
    assert run.call_args.kwargs == {"capture_output": True}
    assert result is proc


def test_embed_payload_whole_document_omits_select(
    mocker: pytest.MockerFixture, tmp_path: Path
) -> None:
    """A whole-document call applies the service without selecting a page."""
    proc = subprocess.CompletedProcess([], 0, "", "")
    run = mocker.patch("scantpaper.djvu.exec_command_run", return_value=proc)

    embed_payload("out.djvu", "set-meta", "(metadata)", dirname=str(tmp_path))

    cmd, passed_pidfile = run.call_args.args
    assert cmd[3].startswith("set-meta ")
    assert "select" not in cmd[3]
    assert passed_pidfile is None


def test_embed_payload_returns_failure_status(
    mocker: pytest.MockerFixture, tmp_path: Path
) -> None:
    """A failed command is returned, not raised."""
    proc = subprocess.CompletedProcess([], 3, "", "boom")
    mocker.patch("scantpaper.djvu.exec_command_run", return_value=proc)

    result = embed_payload(
        "out.djvu", "select 1; set-txt", "(page)", dirname=str(tmp_path)
    )

    assert result.returncode == 3
    assert result.stderr == "boom"
