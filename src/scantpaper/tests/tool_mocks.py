"""In-memory external-tool boundaries for synchronous orchestration tests."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING, Any

from typing_extensions import override

from scantpaper.helpers import Proc
from scantpaper.importthread import ToolBoundary
from scantpaper.savethread import SaveToolBoundary

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable
    from typing import TextIO


class FakeToolBoundary(ToolBoundary):
    """Record external commands and return configured in-memory results."""

    def __init__(self) -> None:
        """Create an empty recording boundary."""
        self.run_calls: list[tuple[list[str], TextIO | None]] = []
        self.checked_calls: list[
            tuple[str | list[str], TextIO | None, dict[str, object]]
        ] = []
        self.run_results: list[Proc | Exception] = []
        self.checked_results: list[subprocess.CompletedProcess[str] | Exception] = []
        self.run_side_effect: Callable[..., Proc] | None = None
        self.checked_side_effect: (
            Callable[..., subprocess.CompletedProcess[str]] | None
        ) = None

    @override
    def run(self, cmd: list[str], pidfile: TextIO | None = None) -> Proc:
        """Record a command and return the next configured result."""
        self.run_calls.append((cmd, pidfile))
        if self.run_side_effect is not None:
            return self.run_side_effect(cmd, pidfile)
        if self.run_results:
            result = self.run_results.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return Proc(0, "", "")

    @override
    def run_checked(
        self,
        cmd: str | list[str],
        pidfile: TextIO | None = None,
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        """Record a checked command and return the next configured result."""
        self.checked_calls.append((cmd, pidfile, kwargs))
        if self.checked_side_effect is not None:
            return self.checked_side_effect(cmd, pidfile, **kwargs)
        if self.checked_results:
            result = self.checked_results.pop(0)
            if isinstance(result, Exception):
                raise result
            return result
        return subprocess.CompletedProcess(cmd, 0, "", "")


class FakeSaveToolBoundary(FakeToolBoundary, SaveToolBoundary):
    """In-memory boundary covering the save-only conversion and embedding hooks."""

    def __init__(self) -> None:
        """Create a recording save boundary with inert default results."""
        FakeToolBoundary.__init__(self)
        self.pdf_calls: list[tuple[list[str], dict[str, object]]] = []
        self.pdf_result = b"pdf_data"
        self.pdf_side_effect: Callable[..., bytes] | None = None
        self.ocr_calls: list[tuple[pathlib.Path, pathlib.Path, dict[str, object]]] = []
        self.ocr_side_effect: Callable[[], None] | None = None
        self.djvu_calls: list[tuple[str, str, str, str | None, TextIO | None]] = []
        self.djvu_result = subprocess.CompletedProcess([], 0, "", "")
        self.jbig2_calls: list[tuple[pathlib.Path, pathlib.Path]] = []
        self.jbig2_side_effect: Callable[[], None] | None = None

    @override
    def convert_pdf(self, filenames: list[str], **metadata: object) -> bytes:
        """Record PDF assembly and return the configured bytes."""
        self.pdf_calls.append((filenames, metadata))
        if self.pdf_side_effect is not None:
            return self.pdf_side_effect(filenames, **metadata)
        return self.pdf_result

    @override
    def embed_text_layer(
        self,
        outdir: pathlib.Path,
        filename: pathlib.Path,
        *,
        call_kwargs: dict[str, Any],
    ) -> None:
        """Record OCR text embedding without running OCRmyPDF."""
        self.ocr_calls.append((outdir, filename, call_kwargs))
        if self.ocr_side_effect is not None:
            self.ocr_side_effect()
        shutil.copyfile(outdir / "origin.pdf", filename)

    @override
    def embed_djvu_payload(
        self,
        djvu_path: str,
        expression: str,
        payload: str,
        *,
        dirname: str | None,
        pidfile: TextIO | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Record a DjVu payload write and return the configured result."""
        self.djvu_calls.append((djvu_path, expression, payload, dirname, pidfile))
        return self.djvu_result

    @override
    def convert_bilevel_to_jbig2(self, path: pathlib.Path, root: pathlib.Path) -> None:
        """Record a JBIG2 conversion without running the encoder."""
        self.jbig2_calls.append((path, root))
        if self.jbig2_side_effect is not None:
            self.jbig2_side_effect()
