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
    from collections.abc import Iterable
    from typing import TextIO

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
            "pidfile": str | None,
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
