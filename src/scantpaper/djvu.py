"""Helpers for writing payloads into DjVu files with djvused."""

from __future__ import annotations

import tempfile
from typing import TYPE_CHECKING

from scantpaper.helpers import exec_command_run

if TYPE_CHECKING:
    import subprocess
    from typing import TextIO


def embed_payload(
    djvu: str,
    expression: str,
    payload: str,
    *,
    dirname: str | None,
    pidfile: TextIO | None = None,
) -> subprocess.CompletedProcess[str]:
    """Write payload as UTF-8 and apply it to a DjVu with djvused.

    The payload goes to a temporary UTF-8 file in *dirname*, which is appended
    to *expression*, such as ``select 1; set-txt`` for one page or
    ``set-meta`` for the whole file. The command records its pid in *pidfile*
    so a cancel can terminate it, and the result is returned rather than
    raised so the caller can tell a cancel from a failure.
    """
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=dirname, suffix=".txt"
    ) as fhd:
        fhd.write(payload)
        fhd.flush()
        cmd = ["djvused", djvu, "-e", f"{expression} {fhd.name}", "-s"]
        return exec_command_run(cmd, pidfile, capture_output=True)
