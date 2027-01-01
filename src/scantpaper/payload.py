"""Typed request and response payloads for the thread boundary.

``Request.args`` carries ``tuple[object, ...]`` and ``Response.info`` is an
``object``, so handlers cast at the boundary. These ``total=False``
TypedDicts name the keys and value shapes that handlers actually read;
the payloads remain ordinary dictionaries at runtime. Field types come
from the consumers, so only genuinely heterogeneous values need a
narrow cast at the use site. The declarations live in ``TYPE_CHECKING``
because they are typing-only and every consumer imports them lazily.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from typing import TextIO

    from scantpaper.basethread import Response
    from scantpaper.unpaper import Unpaper

    class ResponseInfo(TypedDict, total=False):
        """Fields of a DocThread ``Response.info`` payload."""

        row: tuple[int, object, int]
        selection: int | Iterable[int | None]
        snapshot: list[list[object]] | None
        info: str
        pages: object

    SaveOptions = TypedDict(
        "SaveOptions",
        {
            "path": str,
            "dir": str | None,
            "pidfile": TextIO | None,
            "list_of_pages": list[str],
            "options": dict[str, object],
            "metadata": dict[str, object],
            "command": str,
            "page": int,
            "pages": object,
            "post_save_hook": str,
            "user-password": str,
        },
        total=False,
    )

    class DocumentOptions(TypedDict, total=False):
        """Options carried through Document import and post-processing chains."""

        paths: list[str]
        passwords: list[object]
        pidfile: object | None
        password_callback: Callable[[str], object]
        queued_callback: Callable[..., object] | None
        started_callback: Callable[..., object] | None
        running_callback: Callable[..., object] | None
        error_callback: Callable[..., object] | None
        finished_callback: Callable[..., object] | None
        metadata_callback: Callable[[dict[str, object]], object]
        pagerange_callback: Callable[[dict[str, object]], tuple[object, object]]
        display_callback: Callable[..., object] | None
        rotate: int
        unpaper: Unpaper
        udt: str
        ocr: bool
        engine: str
        language: str | None
        psm: str | None
        engine_mode: str | None
        variables: str | None
        threshold: object | None
        angle: int
        page: int
        updated_page_callback: Callable[[Response], object]
        options: dict[str, object]
        command: str

    class ImportInfo(TypedDict, total=False):
        """File information nested in an import ``Request`` payload."""

        format: str
        path: str
        width: list[int]
        height: list[int]
        ppi: list[int]

    class ImportOptions(TypedDict, total=False):
        """Options of an import ``Request``."""

        info: ImportInfo
        dir: str | None
        first: int
        last: int
        password: str | None
        pidfile: TextIO | None

    SubOptions = TypedDict(
        "SubOptions",
        {
            "compression": str | None,
            "quality": int | None,
            "downsample": bool,
            "downsample dpi": float,
        },
        total=False,
    )
