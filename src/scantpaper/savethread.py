"""Threading model for the Document class."""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import importlib
import io
import json
import logging
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING, TextIO, cast

import img2pdf
import ocrmypdf
import pikepdf
from ocrmypdf import hookimpl, optimize
from ocrmypdf._concurrent import SerialExecutor
from ocrmypdf.pluginspec import ProgressBar
from PIL import Image
from typing_extensions import override

from scantpaper import djvu
from scantpaper.basethread import Request
from scantpaper.bboxtree import Bboxtree
from scantpaper.const import ANNOTATION_COLOR, POINTS_PER_INCH, VERSION
from scantpaper.dependencies import jbig2_available
from scantpaper.helpers import Proc, exec_command, exec_command_run
from scantpaper.i18n import _
from scantpaper.importthread import Importhread, ToolBoundary, _note_callbacks
from scantpaper.page import (
    PDF_CODEC_FLATE,
    PDF_CODEC_G4,
    PDF_CODEC_JBIG2,
    PDF_CODEC_JP2,
    PDF_CODEC_JPEG,
    PDF_CODEC_PALETTE,
    Page,
    resolve_pdf_encoding,
)

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable, Generator, Mapping, Sequence
    from typing import Self, TypedDict

    class _OcrEmbedKwargs(TypedDict, total=False):
        pdfa_image_compression: str

    from pikepdf._core import _ObjectMapping

    from scantpaper.payload import SaveOptions

logger = logging.getLogger(__name__)

img2pdf.default_dpi = 72.0

# PDFs larger than 2 GiB hit 32-bit file-offset limits in img2pdf's
# linearizing engine, Ghostscript's PDF/A conversion, and pikepdf's
# xref-stream linearization, producing truncated or corrupt output.
_2GIB = 2 * 1024 * 1024 * 1024

# OCRmyPDF 17.6 changed the ``pdfa_image_compression=auto`` default at -O0 to
# keep lossless images, so Ghostscript no longer transcodes them to JPEG during
# PDF/A generation. Before that release the same call let Ghostscript transcode
# a lossless grayscale or colour image to JPEG, silently defeating a lossless
# save. Requesting ``lossless`` explicitly fixes that, but on those older
# releases it also re-encodes an existing JPEG losslessly.
_PDFA_LOSSLESS_VERSION = (17, 6)

# Concrete PDF codecs whose image stream is lossless.
_LOSSLESS_PDF_CODECS = frozenset(
    {PDF_CODEC_FLATE, PDF_CODEC_G4, PDF_CODEC_JBIG2, PDF_CODEC_PALETTE}
)


def _parse_ocrmypdf_version(version: str) -> tuple[int, int]:
    """Return the leading (major, minor) of an OCRmyPDF version string.

    An unparseable string yields ``(0, 0)``, which sorts below every real
    release and so selects the conservative pre-17.6 behaviour.
    """
    match = re.match(r"(\d+)\.(\d+)", version)
    if match is None:
        return (0, 0)
    return (int(match.group(1)), int(match.group(2)))


def _lossless_pdfa_always() -> bool:
    """Return True when this OCRmyPDF keeps lossless images by default."""
    return _parse_ocrmypdf_version(ocrmypdf.__version__) >= _PDFA_LOSSLESS_VERSION


def _pdfa_image_compression(*, has_lossless: bool) -> str | None:
    """Return the OCRmyPDF PDF/A image compression to request, or None.

    On OCRmyPDF >= 17.6 ``lossless`` keeps lossless images and passes JPEG and
    JPEG 2000 through, so it is always requested. Before that release it would
    re-encode an existing JPEG losslessly, so it is requested only when the
    save actually wrote a lossless image; an all-JPEG save is left to
    OCRmyPDF's default, which keeps the JPEGs.
    """
    if _lossless_pdfa_always() or has_lossless:
        return "lossless"
    return None


def _load_fpdf() -> ModuleType | None:
    """Return the fpdf2 module OCRmyPDF renders with, or None if absent.

    Imported eagerly at module load so fpdf2 computes its font directory
    before any test replaces ``pathlib.Path``. A later first import would
    derive that path from the patched class and leave it unusable.
    """
    try:
        return importlib.import_module("fpdf")
    except ImportError:
        return None


_fpdf = _load_fpdf()


@contextlib.contextmanager
def _without_ligature_shaping() -> Generator[None, None, None]:
    """Render the OCR text layer without ligatures while OCRmyPDF grafts it.

    Ghostscript 10.06, shipped by Ubuntu 26.04, drops multi-character
    ToUnicode entries when it produces PDF/A. A shaped ligature such as ``ff``
    then has no mapping, so text extraction loses the word and the saved PDF
    is not searchable for it. The text layer is invisible, so drawing the
    individual letters instead of a ligature has no visual effect and keeps
    every character searchable.

    The fpdf2 renderer is only present on newer OCRmyPDF releases; when it is
    absent this is a no-op.
    """
    if _fpdf is None:
        yield
        return

    original = _fpdf.FPDF.set_text_shaping
    original_call = cast("Callable[..., None]", original)

    def set_text_shaping(self: object, *args: object, **kwargs: object) -> None:
        enabled = args[0] if args else True
        if enabled and not (args[1:] or "features" in kwargs):
            kwargs["features"] = {"liga": False}
        original_call(self, *args, **kwargs)

    _fpdf.FPDF.set_text_shaping = set_text_shaping
    try:
        yield
    finally:
        _fpdf.FPDF.set_text_shaping = original


# Options for OCRmyPDF's JBIG2 helpers: lossless single-image encoding with
# no progress bar. The threshold only affects grayscale input, which never
# reaches this path (only pure 1-bit images are converted).
# Options OCRmyPDF's optimize pass reads. OCRmyPDF 16.x groups bitonal pages
# into a shared symbol dictionary when ``jbig2_page_group_size > 1``, but that
# must be lossy; the lossless path we want requires exactly 1 (0 would make its
# ``pageno // jbig2_page_group_size`` divide by zero, and we drive
# ``extract_images_jbig2``/``convert_to_jbig2`` directly, bypassing the
# normalization that ``optimize()`` would apply). Newer OCRmyPDF ignores these
# two fields, so this value is safe across versions.
_JBIG2_OPTIONS = SimpleNamespace(
    jbig2_threshold=0.85,
    jobs=1,
    progress_bar=False,
    jbig2_lossy=False,
    jbig2_page_group_size=1,
)

# Bytes per pixel used to estimate PDF size from the source image mode.
_PIXEL_BPP = {
    "1": 0.125,
    "L": 1,
    "LA": 2,
    "P": 3,
    "RGB": 3,
    "RGBA": 4,
    "CMYK": 4,
    "I": 4,
}

LEFT = 0
TOP = 1
RIGHT = 2
BOTTOM = 3

# Global variable to hold the current thread instance for progress reporting
# This is a list to make it mutable from within nested functions
_current_request_for_progress: list[Request | None] = [None]


class SaveThreadProgressBar(ProgressBar):
    """Custom progress bar for ocrmypdf that updates SaveThread progress."""

    def __init__(
        self,
        request: Request,
        total: int | None,
        desc: str | None,
        unit: str | None,
        *,
        disable: bool = False,
    ) -> None:
        """Initialise the progress bar with request, total, and description."""
        self.request = request
        self.total = total or 1
        self.desc = desc or _("Processing PDF")
        self.unit = unit
        self.current = 0
        self.disable = disable

    @override
    def update(self, n: float = 1, *, completed: float | None = None) -> None:
        """Update progress."""
        if self.disable:
            return

        if completed is not None:
            self.current = completed
        else:
            self.current += n

        if self.request:
            self.request.data(min(1.0, self.current / self.total))
            self.request.data(self.desc)

    @override
    def __enter__(self) -> Self:
        """Enter the context manager."""
        return self

    @override
    def __exit__(self, *args: object) -> bool:
        """Exit the context manager."""
        return False


@hookimpl
def get_progressbar_class() -> Callable[..., SaveThreadProgressBar]:
    """Ocrmypdf plugin hook to provide custom progress bar class."""

    def create_progress_bar(
        total: int | None,
        desc: str | None,
        unit: str | None,
        *,
        disable: bool = False,
        **kwargs: object,
    ) -> SaveThreadProgressBar:
        """Accept all ocrmypdf progress bar parameters and return a progress bar."""
        del kwargs
        request_instance = cast("Request", _current_request_for_progress[0])
        return SaveThreadProgressBar(
            request_instance, total, desc, unit, disable=disable
        )

    return create_progress_bar


class SaveToolBoundary(ToolBoundary):
    """External-tool boundary for the PDF, TIFF, and DjVu save paths."""

    @override
    def run(self, cmd: list[str], pidfile: TextIO | None = None) -> Proc:
        """Run a command through the save module's command seam."""
        return exec_command(cmd, pidfile)

    @override
    def run_checked(
        self,
        cmd: str | list[str],
        pidfile: TextIO | None = None,
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        """Run a command through the save module's checked-command seam."""
        return cast(
            "Callable[..., subprocess.CompletedProcess[str]]", exec_command_run
        )(cmd, pidfile, **kwargs)

    def convert_pdf(self, filenames: list[str], **metadata: object) -> bytes:
        """Assemble page images into a PDF with img2pdf."""
        return cast("bytes", img2pdf.convert(filenames, **metadata))

    def embed_text_layer(
        self,
        outdir: pathlib.Path,
        filename: pathlib.Path,
        *,
        call_kwargs: dict[str, object],
    ) -> None:
        """Embed the OCR text layer with OCRmyPDF."""
        ocrmypdf.api._hocr_to_ocr_pdf(  # noqa: SLF001 - no public API for the hOCR->PDF step alone
            outdir,
            filename,
            optimize=0,
            plugins=["scantpaper.savethread"],
            **cast("_OcrEmbedKwargs", call_kwargs),
        )

    def embed_djvu_payload(
        self,
        djvu_path: str,
        expression: str,
        payload: str,
        *,
        dirname: str | None,
        pidfile: TextIO | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Write a text, annotation, or metadata payload into a DjVu file."""
        return djvu.embed_payload(
            djvu_path,
            expression,
            payload,
            dirname=dirname,
            pidfile=pidfile,
        )

    def convert_bilevel_to_jbig2(self, path: pathlib.Path, root: pathlib.Path) -> None:
        """Convert bilevel image streams to JBIG2."""
        _convert_bilevel_images_to_jbig2(path, root)


class SaveThread(Importhread):
    """subclass basethread for document."""

    # Set by ``_assemble_pdf`` for the page images in the current save.
    _saw_lossless_image = False
    tools: SaveToolBoundary

    def __init__(self, tools: SaveToolBoundary | None = None) -> None:
        """Initialise the save worker with its external-tool boundary."""
        super().__init__(SaveToolBoundary() if tools is None else tools)

    def save_pdf(self, **kwargs: object) -> uuid.UUID:
        """Save pdf."""
        callbacks = _note_callbacks(kwargs)
        return self.send("save_pdf", kwargs, **callbacks)

    def _embed_text_layer(
        self,
        outdir: pathlib.Path,
        filename: str,
        request: Request,
        *,
        has_lossless: bool,
    ) -> bool:
        """Embed the text layer into the PDF using ocrmypdf."""
        request.data(_("Embedding text layer"))

        # Set up progress tracking via plugin
        _current_request_for_progress[0] = request

        # Request lossless PDF/A image handling so the conversion does not
        # transcode a losslessly written page image to JPEG. Newer OCRmyPDF
        # keeps lossless images by default, but passing the value explicitly
        # keeps the behaviour independent of the installed version.
        call_kwargs: dict[str, object] = {}
        pdfa_compression = _pdfa_image_compression(has_lossless=has_lossless)
        if pdfa_compression is not None:
            call_kwargs["pdfa_image_compression"] = pdfa_compression

        # Call ocrmypdf with our custom progress plugin
        # The savethread module provides get_progressbar_class hook
        try:
            with _without_ligature_shaping():
                self.tools.embed_text_layer(
                    outdir,
                    pathlib.Path(filename),
                    call_kwargs=call_kwargs,
                )
        except Exception as err:  # noqa: BLE001
            # BLE001 — ocrmypdf may fail for many reasons beyond "pikepdf
            # cannot parse the PDF produced by img2pdf" (bare exceptions with
            # an empty str() observed in practice).  Any failure here falls
            # back to copying the still-valid origin.pdf rather than failing
            # the entire save; no narrower set can be caught without losing
            # the graceful fallback, so we catch broadly and wrap.
            # ocrmypdf may fail if pikepdf cannot parse the PDF produced by
            # img2pdf (InputFileError wraps PdfError).  The raw origin.pdf is
            # still valid, so fall back to copying it rather than failing the
            # entire save.  The text layer and PDF/A title metadata will be
            # absent but the PDF remains usable.  Return False so the caller
            # can skip subsequent pikepdf operations that would also fail on
            # the malformed PDF.
            msg = str(err) or err.__class__.__name__
            logger.warning(
                "Could not embed text layer (%s): %s - "
                "saving without embedded text layer",
                err.__class__.__name__,
                msg,
            )
            shutil.copyfile(outdir / "origin.pdf", filename)
            return False
        finally:
            request.data(1.0)
            _current_request_for_progress[0] = None

        return True

    def do_save_pdf(self, request: Request) -> None:
        """Save PDF in thread."""
        options = _options_from_request(request)

        request.data(_("Setting up PDF"))
        with tempfile.TemporaryDirectory(
            dir=cast("str | None", options.get("dir"))
        ) as tempdir:
            outdir = pathlib.Path(tempdir)
            filename = cast("str", options["path"])
            if _need_temp_pdf(
                cast("Mapping[str, object] | None", options.get("options"))
            ):
                # SIM115 — cross-scope file handle used intentionally
                temp_pdf = tempfile.NamedTemporaryFile(  # noqa: SIM115
                    dir=cast("str | None", options.get("dir")), suffix=".pdf"
                )
                filename = temp_pdf.name

            metadata = {}
            if "metadata" in options and "ps" not in options:
                metadata = prepare_output_metadata(
                    "PDF", cast("Mapping[str, object]", options["metadata"])
                )

            self._assemble_pdf(outdir, options, request, metadata)

            # A cancel landing after page assembly is honoured at each phase
            # boundary below; the in-process ocrmypdf embed and the JBIG2 pass
            # run without sampling the flag, so stop before and after them.
            self.check_cancelled()

            # Embed text layer using ocrmypdf (also applies PDF/A metadata such
            # as the title), so it runs even when no page has a text layer.
            embed_ok = self._embed_text_layer(
                outdir, filename, request, has_lossless=self._saw_lossless_image
            )

            if embed_ok:
                # The pass is best-effort: Ghostscript 10.06 may have rewritten
                # bilevel images as Flate, but a failure to restore Group 4
                # must not fail the whole save.
                try:
                    _restore_bilevel_g4(filename, outdir)
                except Exception as err:  # noqa: BLE001
                    logger.warning(
                        "Could not restore bilevel Group 4 encoding: %s", err
                    )

            self.check_cancelled()

            self._maybe_convert_to_jbig2(options, outdir, filename, request)

            self.check_cancelled()

            self._finalize_pdf(
                filename, options, request, embed_ok=embed_ok, metadata=metadata
            )

            # Do not mark the pages as saved once the user cancelled.
            self.check_cancelled()

            self.do_set_saved(
                Request("set_saved", (options["list_of_pages"], True), self.responses)
            )

    def _maybe_convert_to_jbig2(
        self,
        options: dict[str, object],
        outdir: pathlib.Path,
        filename: str,
        request: Request,
    ) -> None:
        """Best-effort JBIG2 pass on the OCR'd PDF when a ``jb2`` save asked for it."""
        if not (_jbig2_requested(options) and jbig2_available()):
            return
        request.data(_("Converting to JBIG2"))
        try:
            self.tools.convert_bilevel_to_jbig2(pathlib.Path(filename), outdir)
        except Exception as err:  # noqa: BLE001
            # BLE001 — the pass is best-effort: a failure leaves the valid
            # Group 4 image in place, so degrade gracefully rather than
            # failing the whole save.
            logger.warning("Could not convert bilevel images to JBIG2: %s", err)

    def _assemble_pdf(
        self,
        outdir: pathlib.Path,
        options: Mapping[str, object],
        request: Request,
        metadata: dict[str, object],
    ) -> list[tuple[float, float]]:
        """Convert each page to an image, write origin.pdf, and return the resolutions.

        Pages are handled one at a time: each page's temporary image and, when
        it has a text layer, its hOCR sidecar files are written, and the page
        is then released so its image data does not accumulate in memory over
        a large document. Only the per-page resolutions are returned, which
        ``img2pdf``'s ``layout_fun`` needs to size the pages.
        """
        with pathlib.Path(outdir / "origin.pdf").open(
            "wb", buffering=0
        ) as fhd:  # turn off buffering
            filenames = []
            resolutions: list[tuple[float, float]] = []
            opts: Mapping[str, object] = {}
            if options.get("options"):
                opts = cast("Mapping[str, object]", options["options"])
            page_ids = cast("list[int]", options["list_of_pages"])
            estimated_size = 0
            saw_lossless = False
            for i, page_id in enumerate(page_ids, start=1):
                page = self.get_page(id=page_id)
                request.data(i / (len(page_ids) + 1))
                request.data(
                    _("Writing page %(current)i of %(total)i")
                    % {
                        "current": i,
                        "total": len(page_ids),
                    }
                )

                codec, palette_size = resolve_pdf_encoding(
                    page.image_object,
                    cast("str | None", opts.get("compression")),
                    cast("float | None", opts.get("quality")),
                )

                # store the filename and not the tempfile object to avoid potentially
                # holding many open filehandles
                with tempfile.NamedTemporaryFile(
                    dir=cast("str | None", options.get("dir")),
                    suffix=".png",
                    delete=False,
                ) as tmp:
                    actual_codec = page.write_image_for_pdf(
                        tmp.name,
                        options,
                        codec=codec,
                        palette_size=palette_size,
                    )
                    if actual_codec in _LOSSLESS_PDF_CODECS:
                        saw_lossless = True
                    filenames.append(tmp.name)
                    estimated_size += _estimate_page_pdf_size(
                        page.image_object, tmp.name, opts, codec=actual_codec
                    )

                # Write this page's hOCR sidecar while the page is in hand so
                # the save does not keep every page loaded for a later pass.
                if page.text_layer is not None and page.text_layer != "[]":
                    with (
                        pathlib.Path(outdir / f"{i:-06}_ocr_hocr.hocr").open(
                            "w", encoding="utf-8"
                        ) as hocr_fh,
                        pathlib.Path(outdir / f"{i:-06}_hocr.json").open(
                            "w", encoding="utf-8"
                        ) as json_fh,
                    ):
                        hocr_fh.write(page.export_hocr())
                        json_fh.write(
                            json.dumps({"pageno": i - 1, "orientation_correction": 0})
                        )
                xres, yres, _units = page.get_resolution(self.paper_sizes)
                resolutions.append((xres, yres))
                # Release the page and its image data before the next page so
                # page images do not accumulate for the whole save.
                del page
                self.check_cancelled()

            if estimated_size >= _2GIB:
                for fname in filenames:
                    pathlib.Path(fname).unlink()
                raise RuntimeError(
                    _(
                        "The estimated PDF size (%.1f GiB) exceeds 2 GiB."
                        " Please save fewer pages."
                    )
                    % (estimated_size / (1024 * 1024 * 1024),)
                )
            index = 0

            def layout_fun(
                imgwidthpx: float,
                imgheightpx: float,
                _ndpi: float,
            ) -> tuple[float, float, float, float]:
                nonlocal index
                xres, yres = resolutions[index]
                index += 1
                pagewidth = imgwidthpdf = img2pdf.px_to_pt(imgwidthpx, xres)
                pageheight = imgheightpdf = img2pdf.px_to_pt(imgheightpx, yres)
                return cast(
                    "tuple[float, float, float, float]",
                    (pagewidth, pageheight, imgwidthpdf, imgheightpdf),
                )

            metadata["layout_fun"] = layout_fun
            request.data(_("Writing PDF"))
            fhd.write(self.tools.convert_pdf(filenames, **metadata))
            for fname in filenames:
                pathlib.Path(fname).unlink()
        self._saw_lossless_image = saw_lossless
        return resolutions

    def _finalize_pdf(
        self,
        filename: str,
        options: Mapping[str, object],
        request: Request,
        *,
        embed_ok: bool,
        metadata: dict[str, object],
    ) -> None:
        """Apply metadata, encryption, PS conversion, and post-save hooks."""
        # When embed fell back (embed_ok is False) the output PDF may be
        # malformed - pikepdf-dependent operations would fail too, so skip
        # them and hand the user a usable (but textless) PDF.
        if embed_ok:
            # Metadata fixup is cosmetic - if it fails, deliver an
            # unbranded but otherwise usable PDF rather than failing
            # the save.
            try:
                _fix_pdf_metadata(filename, remove_title="title" not in metadata)
            except Exception as err:  # noqa: BLE001
                # BLE001 — metadata fixup can fail for arbitrary reasons
                # (e.g. RuntimeError during PDF metadata access); it is
                # cosmetic, so any failure degrades gracefully to an
                # unbranded but usable PDF, and no narrower set is
                # catchable without changing that behavior.
                logger.warning(
                    "Could not fix PDF metadata (%s): %s - "
                    "saving without creator branding",
                    err.__class__.__name__,
                    err,
                )

            _append_pdf(filename, options, request, tools=self.tools)

            suboptions = cast("Mapping[str, object]", options.get("options") or {})
            if suboptions.get("user-password") and _encrypt_pdf(
                filename, options, request, tools=self.tools
            ):
                return

            _set_timestamp(options)
            if suboptions.get("ps"):
                request.data(_("Converting to PS"))
                proc = self.tools.run(
                    [
                        cast("str", suboptions["pstool"]),
                        filename,
                        cast("str", suboptions["ps"]),
                    ],
                    cast("TextIO | None", options["pidfile"]),
                )
                if proc.returncode != 0 or (
                    proc.stderr is not None and proc.stderr != ""
                ):
                    logger.info(proc.stderr)
                    request.error(_("Error converting PDF to PS: %s") % (proc.stderr))
                    return

                _post_save_hook(
                    cast("str", suboptions["ps"]),
                    suboptions,
                    pidfile=cast("TextIO | None", options.get("pidfile")),
                    tools=self.tools,
                )

            else:
                _post_save_hook(
                    filename,
                    cast("Mapping[str, object] | None", options.get("options")),
                    pidfile=cast("TextIO | None", options.get("pidfile")),
                    tools=self.tools,
                )
        else:
            _post_save_hook(
                filename,
                cast("Mapping[str, object] | None", options.get("options")),
                pidfile=cast("TextIO | None", options.get("pidfile")),
                tools=self.tools,
            )

    def save_djvu(self, **kwargs: object) -> uuid.UUID:
        """Save DjvU."""
        callbacks = _note_callbacks(kwargs)
        return self.send("save_djvu", kwargs, **callbacks)

    def do_save_djvu(self, request: Request) -> None:
        """Save DjvU in thread."""
        args = cast("SaveOptions", request.args[0])
        filelist = []
        for i, page_id in enumerate(args["list_of_pages"], start=1):
            page = self.get_page(id=page_id)
            request.data(i / (len(args["list_of_pages"]) + 1))
            request.data(
                _("Writing page %(current)i of %(total)i")
                % {
                    "current": i,
                    "total": len(args["list_of_pages"]),
                }
            )
            with tempfile.NamedTemporaryFile(
                dir=args.get("dir"), suffix=".djvu", delete=False
            ) as page_djvu:
                page.write_image_for_djvu(page_djvu.name, args)
                self._add_page_layers_to_djvu(
                    page,
                    page_djvu.name,
                    cast("dict[str, object]", cast("object", args)),
                )
                filelist.append(page_djvu.name)

        request.data(1.0)
        request.data(_("Merging DjVu"))
        proc = self.tools.run(
            ["djvm", "-c", args["path"], *filelist],
            args["pidfile"],
        )
        for filename in filelist:
            pathlib.Path(filename).unlink()
        self.check_cancelled()
        if proc.returncode:
            logger.error("Error merging DjVu: %s", proc.stderr)
            request.error(_("Error merging DjVu: %s") % (proc.stderr,))

        self._add_metadata_to_djvu(cast("dict[str, object]", cast("object", args)))
        _set_timestamp(cast("dict[str, object]", cast("object", args)))
        _post_save_hook(
            args["path"],
            args.get("options"),
            pidfile=args.get("pidfile"),
            tools=self.tools,
        )
        self.do_set_saved(
            Request("set_saved", (args["list_of_pages"], True), self.responses)
        )

    def _add_page_layers_to_djvu(
        self, page: Page, djvu_path: str, options: dict[str, object]
    ) -> None:
        """Embed the page's text and annotation layers into its DjVu."""
        for name, payload, export, expression, message in (
            (
                "text",
                page.text_layer,
                page.export_djvu_txt,
                "select 1; set-txt",
                _("Error adding the text layer to the DjVu: %(detail)s"),
            ),
            (
                "annotation",
                page.annotations,
                page.export_djvu_ann,
                "select 1; set-ant",
                _("Error adding the annotation layer to the DjVu: %(detail)s"),
            ),
        ):
            if payload is None or payload == "":
                continue
            try:
                data = export()
            except json.decoder.JSONDecodeError as err:
                logger.warning("Skipping the %s layer: %s", name, err)
                continue
            if data is None or data == "":
                continue
            self._embed_djvu_payload(djvu_path, expression, data, message, options)

    def _embed_djvu_payload(
        self,
        djvu_path: str,
        expression: str,
        payload: str,
        message: str,
        options: Mapping[str, object],
    ) -> None:
        """Write one payload into a DjVu, reporting cancel before failure."""
        proc = self.tools.embed_djvu_payload(
            djvu_path,
            expression,
            payload,
            dirname=cast("str | None", options.get("dir")),
            pidfile=cast("TextIO | None", options.get("pidfile")),
        )
        if proc.returncode:
            self.check_cancelled()
            raise RuntimeError(
                message % {"detail": proc.stderr or str(proc.returncode)}
            )
        self.check_cancelled()

    def _add_metadata_to_djvu(self, options: Mapping[str, object]) -> None:
        if "metadata" in options and options["metadata"] is not None:
            metadata = prepare_output_metadata(
                "DjVu", cast("Mapping[str, object]", options["metadata"])
            )

            payload = "(metadata\n"
            for key, raw_val in metadata.items():
                if raw_val is not None:
                    # backslash-escape any double quotes and bashslashes
                    val = re.sub(
                        r"\\",
                        r"\\\\",
                        str(raw_val),
                        flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
                    )
                    val = re.sub(
                        r"\"",
                        r"\\\"",
                        val,
                        flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
                    )
                    payload += f'{key} "{val}"\n'
            payload += ")\n"

            self._embed_djvu_payload(
                cast("str", options["path"]),
                "set-meta",
                payload,
                _("Error adding the metadata to the DjVu: %(detail)s"),
                options,
            )

    def save_tiff(self, **kwargs: object) -> uuid.UUID:
        """Save TIFF."""
        callbacks = _note_callbacks(kwargs)
        return self.send("save_tiff", kwargs, **callbacks)

    def do_save_tiff(self, request: Request) -> None:
        """Save TIFF in thread."""
        options = cast("SaveOptions", request.args[0])

        filelist = []
        for i, page_id in enumerate(options["list_of_pages"]):
            page = self.get_page(id=page_id)
            request.data(i / (len(options["list_of_pages"]) + 1))
            with tempfile.NamedTemporaryFile(
                dir=options.get("dir"), suffix=".tif", delete=False
            ) as out:
                page.write_image_for_tiff(out.name, options)
                self.check_cancelled()
                filelist.append(out.name)

        compression: list[str] = []
        if "compression" in options["options"]:
            compression = ["-c", str(options["options"]["compression"])]
            if options["options"]["compression"] == "jpeg":
                compression[1] += f":{options['options']['quality']}"
                compression += ["-r", "16"]

        # Create the tiff
        request.data(1.0)
        cmd = ["tiffcp", *compression, *filelist, str(options["path"])]
        self.tools.run_checked(cmd, options.get("pidfile"), check=True)
        for filename in filelist:
            pathlib.Path(filename).unlink()
        self.check_cancelled()

        if "ps" in options["options"] and options["options"]["ps"] is not None:
            # MacOS requires the input TIFF to be last argument
            cmd = [
                "tiff2ps",
                "-3",
                "-O",
                cast("str", options["options"]["ps"]),
                options["path"],
            ]
            proc = self.tools.run(cmd, options["pidfile"])
            if proc.returncode != 0 or (proc.stderr is not None and proc.stderr != ""):
                logger.info(proc.stderr)
                request.error(_("Error converting TIFF to PS: %s") % (proc.stderr))
                return

            _post_save_hook(
                cast("str", options["options"]["ps"]),
                options["options"],
                pidfile=options.get("pidfile"),
                tools=self.tools,
            )

        else:
            _post_save_hook(
                options["path"],
                options["options"],
                pidfile=options.get("pidfile"),
                tools=self.tools,
            )
        self.do_set_saved(
            Request("set_saved", (options["list_of_pages"], True), self.responses)
        )

    def save_image(self, **kwargs: object) -> uuid.UUID:
        """Save pages as image files."""
        callbacks = _note_callbacks(kwargs)
        return self.send("save_image", kwargs, **callbacks)

    def do_save_image(self, request: Request) -> None:
        """Save pages as image files in thread."""
        options = _options_from_request(request)
        page_ids = cast("list[int]", options["list_of_pages"])

        for i, page_id in enumerate(page_ids, start=1):
            page = self.get_page(id=page_id)
            path = cast("str", options["path"])
            filename = path % (i) if len(page_ids) > 1 else path
            page.image_object.save(filename)
            self.check_cancelled()

            _post_save_hook(
                filename,
                cast("Mapping[str, object] | None", options.get("options")),
                pidfile=cast("TextIO | None", options.get("pidfile")),
                tools=self.tools,
            )
        self.do_set_saved(
            Request("set_saved", (options["list_of_pages"], True), self.responses)
        )

    def save_text(self, **kwargs: object) -> uuid.UUID:
        """Save text file."""
        callbacks = _note_callbacks(kwargs)
        return self.send("save_text", kwargs, **callbacks)

    def do_save_text(self, request: Request) -> None:
        """Save text file in thread."""
        options = _options_from_request(request)

        string = ""
        for page_id in cast("list[int]", options["list_of_pages"]):
            page = self.get_page(id=page_id)
            string += page.export_text()
            self.check_cancelled()

        with pathlib.Path(cast("str", options["path"])).open(
            "w", encoding="utf-8"
        ) as fhd:
            fhd.write(string)

        if "options" not in options:
            options["options"] = None
        _post_save_hook(
            cast("str", options["path"]),
            cast("Mapping[str, object] | None", options["options"]),
            pidfile=cast("TextIO | None", options.get("pidfile")),
            tools=self.tools,
        )

    def save_hocr(self, **kwargs: object) -> uuid.UUID:
        """Save hocr file."""
        callbacks = _note_callbacks(kwargs)
        return self.send("save_hocr", kwargs, **callbacks)

    def do_save_hocr(self, request: Request) -> None:
        """Save hocr file in thread."""
        options = _options_from_request(request)

        with pathlib.Path(cast("str", options["path"])).open(
            "w", encoding="utf-8"
        ) as fhd:
            written_header = False
            for page_id in cast("list[int]", options["list_of_pages"]):
                page = self.get_page(id=page_id)
                hocr = page.export_hocr()
                regex = re.search(
                    r"([\s\S]*<body>)([\s\S]*)<\/body>",
                    hocr,
                    re.MULTILINE | re.DOTALL | re.VERBOSE,
                )
                if hocr is not None and regex:
                    header = regex.group(1)
                    hocr_page = regex.group(2)
                    if not written_header:
                        fhd.write(header)
                        written_header = True

                    fhd.write(hocr_page)
                    self.check_cancelled()

            if written_header:
                fhd.write("</body>\n</html>\n")

        if "options" not in options:
            options["options"] = None
        _post_save_hook(
            cast("str", options["path"]),
            cast("Mapping[str, object] | None", options["options"]),
            pidfile=cast("TextIO | None", options.get("pidfile")),
            tools=self.tools,
        )

    def do_set_paper_sizes(self, request: Request) -> None:
        """Set paper sizes in thread."""
        paper_sizes = request.args[0]
        self.paper_sizes = paper_sizes

    def user_defined(self, **kwargs: object) -> uuid.UUID:
        """Run user defined command on page."""
        callbacks = _note_callbacks(kwargs)
        return self.send("user_defined", kwargs, **callbacks)

    def do_user_defined(self, request: Request) -> None:
        """Run user defined command on page in thread."""
        options = cast("SaveOptions", request.args[0])
        if options.get("pages") is not None:
            self._do_user_defined_batch(
                request, cast("dict[str, object]", cast("object", options))
            )
            return
        try:
            with (
                tempfile.NamedTemporaryFile(
                    dir=options.get("dir"), suffix=".png"
                ) as infile,
                tempfile.NamedTemporaryFile(
                    dir=options.get("dir"), suffix=".png"
                ) as out,
            ):
                page = self.get_page(id=options["page"])
                page.image_object.save(infile.name)
                command = options["command"]
                if re.search("%o", command):
                    command = re.sub(
                        r"%o",
                        out.name,
                        command,
                        flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
                    )
                    command = re.sub(
                        r"%i",
                        infile.name,
                        command,
                        flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
                    )

                else:
                    if not shutil.copy2(infile.name, out.name):
                        request.error(_("Error copying page"))
                        return

                    command = re.sub(
                        r"%i",
                        out.name,
                        command,
                        flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
                    )

                command = re.sub(
                    r"%r",
                    rf"{page.resolution[0]}",
                    command,
                    flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
                )
                sbp = self.tools.run_checked(  # noqa: S604 - shell=True is deliberate: the command template is user-authored
                    command,
                    options.get("pidfile"),
                    capture_output=True,
                    check=True,
                    text=True,
                    shell=True,
                )
                self.check_cancelled()
                logger.info("stdout: %s", sbp.stdout)
                logger.info("stderr: %s", sbp.stderr)

                # don't return in here, just in case we can ignore the error -
                # e.g. theming errors from gimp
                if sbp.stderr != "":
                    request.data({"type": "message", "info": sbp.stderr})

                # Get file type
                image = Image.open(out.name)
                # Force PIL to load the data before the file is deleted.
                # The upgrade to gdk-pixbuf 2.44.5+dfsg-3/4 without this threw
                # "contains no data", caused by a race condition where PIL attempted
                # to lazy-load data from a deleted temporary file.
                image.load()

                # assume the resolution hasn't changed
                new = Page(
                    image_object=image,
                    dir=options.get("dir"),
                    format=image.format,
                    resolution=page.resolution,
                    text_layer=page.text_layer,
                )
                row = self.replace_page(new, page.id)
                request.data(
                    {
                        "type": "page",
                        "row": row,
                        "replace": page.id,
                    }
                )

        except (OSError, PermissionError) as err:
            logger.exception("Error creating file in %s", options.get("dir"))
            request.error(
                f"Error creating file in {options.get('dir')}: {err}.",
            )

    def _do_user_defined_batch(
        self, request: Request, options: Mapping[str, object]
    ) -> None:
        """Run one user defined command over several pages in thread."""
        command = cast("str", options["command"])
        if re.search("%o|%r", command):
            variable = "%o" if re.search("%o", command) else "%r"
            request.error(
                _(
                    "Batch mode cannot be used with '%(tool)s' because it "
                    "uses %(variable)s. Run it one page at a time instead."
                )
                % {"tool": command, "variable": variable}
            )
            return
        page_ids = cast("list[int]", options["pages"])
        work_paths: dict[int, str] = {}
        digests: dict[int, bytes] = {}
        try:
            for page_id in page_ids:
                page = self.get_page(id=page_id)
                fd, work_path = tempfile.mkstemp(
                    dir=cast("str | None", options.get("dir")), suffix=".png"
                )
                os.close(fd)
                page.image_object.save(work_path)
                work_paths[page_id] = work_path
                digests[page_id] = _file_digest(work_path)
            batched = re.sub(
                r"%i",
                " ".join(work_paths.values()),
                command,
                flags=re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
            sbp = self.tools.run_checked(  # noqa: S604 - shell=True is deliberate: the command template is user-authored
                batched,
                cast("TextIO | None", options.get("pidfile")),
                capture_output=True,
                check=True,
                text=True,
                shell=True,
            )
            self.check_cancelled()
            logger.info("stdout: %s", sbp.stdout)
            logger.info("stderr: %s", sbp.stderr)
            if sbp.stderr != "":
                request.data({"type": "message", "info": sbp.stderr})

            replaced = 0
            for page_id, path in work_paths.items():
                if _file_digest(path) == digests[page_id]:
                    continue
                old = self.get_page(id=page_id)
                image = Image.open(path)
                # Force PIL to load the data before the file is deleted,
                # mirroring the single-page path above.
                image.load()
                new = Page(
                    image_object=image,
                    dir=options.get("dir"),
                    format=image.format,
                    resolution=old.resolution,
                    text_layer=old.text_layer,
                )
                row = self.replace_page(new, page_id)
                request.data({"type": "page", "row": row, "replace": page_id})
                replaced += 1
            if replaced == 0:
                request.data(
                    {
                        "type": "user-message",
                        "info": _(
                            "No pages were modified. If the tool was already "
                            "running (for example GIMP), it may have opened "
                            "the images in the existing instance."
                        ),
                    }
                )
        except subprocess.CalledProcessError as err:
            logger.exception("Error running user-defined tool batch")
            request.error(
                _("'%(tool)s' failed with status %(status)s.")
                % {"tool": command, "status": err.returncode}
            )
        except (OSError, PermissionError) as err:
            logger.exception("Error running user-defined tool batch")
            request.error(
                _("Error running '%(tool)s': %(error)s.")
                % {"tool": command, "error": err}
            )
        finally:
            for path in work_paths.values():
                with contextlib.suppress(OSError):
                    pathlib.Path(path).unlink()


def _file_digest(path: str) -> bytes:
    """Return a digest of a file's bytes."""
    return hashlib.sha256(pathlib.Path(path).read_bytes()).digest()


def _options_from_request(request: Request) -> dict[str, object]:
    """Return the options mapping from a save Request's first positional argument."""
    options: defaultdict[str, object] = defaultdict(None)
    options.update(cast("dict[str, object]", request.args[0]))
    return options


def _need_temp_pdf(options: Mapping[str, object] | None) -> bool:
    return options is not None and (
        "prepend" in options
        or "append" in options
        or "ps" in options
        or ("user-password" in options and options["user-password"] != "")
    )


def _estimate_page_pdf_size(
    image: Image.Image,
    temp_filename: str,
    opts: Mapping[str, object],
    *,
    codec: str | None = None,
) -> int:
    """Estimate a page's contribution to the output PDF size in bytes."""
    if codec is None:
        codec = resolve_pdf_encoding(
            image,
            cast("str | None", opts.get("compression")),
            cast("float | None", opts.get("quality")),
        )[0]
    if codec == PDF_CODEC_PALETTE:
        # The palette PNG is the stream that is embedded, so its size is exact.
        return pathlib.Path(temp_filename).stat().st_size
    if codec in (PDF_CODEC_JPEG, PDF_CODEC_JP2) and not opts.get("downsample"):
        # JPEG and JPEG 2000 are stored verbatim, so the written file size is
        # the size it will take in the PDF.
        return pathlib.Path(temp_filename).stat().st_size
    # Other formats are stored uncompressed, so estimate from the pixel data.
    bpp = _PIXEL_BPP.get(image.mode, 4)
    return int(image.width * image.height * bpp)


def _jbig2_requested(options: Mapping[str, object]) -> bool:
    """Return True when this save asks for bilevel JBIG2 encoding."""
    opts = options.get("options") or {}
    compression = opts.get("compression")
    if compression == PDF_CODEC_JBIG2:
        return True
    return bool(
        compression in (None, "", "auto")
        and opts.get("bilevel compression") == PDF_CODEC_JBIG2
    )


def _convert_bilevel_images_to_jbig2(path: pathlib.Path, root: pathlib.Path) -> None:
    """Replace bilevel Group 4 image streams with lossless JBIG2.

    Runs on the OCR'd PDF (after the text layer is embedded, since OCRmyPDF's
    PDF/A step re-encodes images and would otherwise undo the conversion).
    ``root`` is scratch space for OCRmyPDF's intermediate files.
    """
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        images = optimize.extract_images_jbig2(pdf, root, _JBIG2_OPTIONS)
        if not images:
            return
        optimize.convert_to_jbig2(pdf, images, root, _JBIG2_OPTIONS, SerialExecutor())
        pdf.save(path)


def page_images(page: pikepdf.Page, *, recursive: bool = False) -> _ObjectMapping:
    """Return the images the page references.

    ``Page.get_images`` replaces the deprecated ``Page.images`` property in
    pikepdf 10.9.  ``recursive=False`` preserves the old behaviour, which
    reported only images referenced directly by the page and ignored images
    nested inside form XObjects.
    """
    get_images = cast(
        "Callable[..., _ObjectMapping] | None", getattr(page, "get_images", None)
    )
    if get_images is not None:
        return get_images(recursive=recursive)
    return page.images


def _group4_stream(image: Image.Image, root: pathlib.Path) -> bytes:
    """Return the CCITT Group 4 bytes img2pdf writes for a 1-bit image."""
    with tempfile.NamedTemporaryFile(dir=root, suffix=".pbm", delete=False) as tmp:
        image.save(tmp.name, format="PPM")
        filename = pathlib.Path(tmp.name)
    try:
        pdf_bytes = img2pdf.convert([str(filename)])
    finally:
        filename.unlink()
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        page = pdf.pages[0]
        images = page_images(page)
        stream = images[next(iter(images))]
        return bytes(stream.read_raw_bytes())


def _group4_filter_and_parms(
    width: int, height: int
) -> tuple[pikepdf.Array, pikepdf.Array]:
    """Return the filter and decode parameters for a CCITT Group 4 image."""
    filter_ = pikepdf.Array([pikepdf.Name("/CCITTFaxDecode")])
    parms = pikepdf.Array(
        [
            pikepdf.Dictionary(
                BlackIs1=True,
                Columns=width,
                K=-1,
                Rows=height,
            )
        ]
    )
    return filter_, parms


def _is_unconverted_bilevel_image(
    bits_per_component: int, colorspace: object, filters: Sequence[object]
) -> bool:
    """Return True when an image is 1-bit gray but not yet Group 4 or JBIG2."""
    return (
        bits_per_component == 1
        and str(colorspace) == "/DeviceGray"
        and not (
            {str(codec) for codec in filters} & {"/CCITTFaxDecode", "/JBIG2Decode"}
        )
    )


def _page_xobjects(page: pikepdf.Page) -> pikepdf.Dictionary:
    """Return the page's XObject dictionary, creating it when absent."""
    resources = page.obj.get("/Resources")
    if resources is None:
        resources = pikepdf.Dictionary()
        page.obj.Resources = resources
    xobjects = resources.get("/XObject")
    if xobjects is None:
        xobjects = pikepdf.Dictionary()
        resources.XObject = xobjects
    return cast("pikepdf.Dictionary", xobjects)


def _restore_inline_bilevel_g4(
    pdf: pikepdf.Pdf, page: pikepdf.Page, root: pathlib.Path
) -> bool:
    """Replace Flate-encoded inline bilevel images with Group 4 XObjects.

    Ghostscript inlines very small images instead of keeping them as XObjects,
    so the same rewrite has to cover the page content stream.
    """
    instructions = pikepdf.parse_content_stream(page)
    xobjects = _page_xobjects(page)

    rewritten = []
    changed = False
    index = 0
    for instruction in instructions:
        if not isinstance(instruction, pikepdf.ContentStreamInlineImage):
            rewritten.append(instruction)
            continue
        inline = instruction.iimage
        if not _is_unconverted_bilevel_image(
            inline.bits_per_component, inline.colorspace, inline.filters
        ):
            rewritten.append(instruction)
            continue
        while pikepdf.Name(f"/ScantpaperIm{index}") in xobjects:
            index += 1
        name = pikepdf.Name(f"/ScantpaperIm{index}")
        index += 1
        width = int(inline.width)
        height = int(inline.height)
        data = _group4_stream(inline.as_pil_image(), root)
        filter_, parms = _group4_filter_and_parms(width, height)
        image = pdf.make_stream(data)
        image.Type = pikepdf.Name.XObject
        image.Subtype = pikepdf.Name.Image
        image.Width = width
        image.Height = height
        image.BitsPerComponent = 1
        image.ColorSpace = pikepdf.Name.DeviceGray
        image.Filter = filter_
        image.DecodeParms = parms
        xobjects[name] = image
        rewritten.append(
            pikepdf.ContentStreamInstruction([name], pikepdf.Operator("Do"))
        )
        changed = True
    if changed:
        page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(rewritten))
    return changed


def _restore_bilevel_g4(path: str | pathlib.Path, root: pathlib.Path) -> None:
    """Re-encode 1-bit page images as CCITT Group 4.

    Ghostscript 10.06 (Ubuntu 26.04) rewrites a bilevel page image as Flate
    during PDF/A conversion, even when lossless image handling is requested.
    Re-encode any remaining 1-bit Flate image so the saved PDF keeps the
    CCITT Group 4 encoding its compression option selected.
    """
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        changed = False
        for page in pdf.pages:
            changed = _restore_inline_bilevel_g4(pdf, page, root) or changed
            images = page_images(page)
            for key in list(images):
                stream = cast("pikepdf.Stream", images[key])
                pdf_image = pikepdf.PdfImage(stream)
                if not _is_unconverted_bilevel_image(
                    int(stream.BitsPerComponent),
                    stream.ColorSpace,
                    pdf_image.filters,
                ):
                    continue
                width = int(pdf_image.width)
                height = int(pdf_image.height)
                data = _group4_stream(pdf_image.as_pil_image(), root)
                filter_, parms = _group4_filter_and_parms(width, height)
                stream.write(data)
                stream["/Filter"] = filter_
                stream["/DecodeParms"] = parms
                stream["/BitsPerComponent"] = 1
                stream["/ColorSpace"] = pikepdf.Name("/DeviceGray")
                with contextlib.suppress(KeyError):
                    del stream["/Decode"]
                changed = True
        if changed:
            pdf.save(path)


def _fix_pdf_metadata(path: str, *, remove_title: bool) -> None:
    """Brand scantpaper as the PDF creator and remove any placeholder title."""
    creator = f"scantpaper v{VERSION}"
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        existing_creator = str(
            cast("dict[str, object]", pdf.docinfo).get("/Creator", "")
        ).strip()
        if existing_creator:
            creator = f"{creator} / {existing_creator}"
        with pdf.open_metadata(
            set_pikepdf_as_editor=False, update_docinfo=False
        ) as metadata:
            if remove_title:
                metadata.pop("dc:title", None)
            metadata["xmp:CreatorTool"] = creator
        if remove_title and "/Title" in pdf.docinfo:
            del pdf.docinfo["/Title"]
        pdf.docinfo["/Creator"] = creator
        pdf.save(path, preserve_pdfa=True, linearize=True)


def prepare_output_metadata(
    ftype: str, metadata: Mapping[str, object]
) -> dict[str, object]:
    """Format metadata for PDF or DjVu."""
    out = {}
    if metadata and ftype in ["PDF", "DjVu"]:
        if ftype == "PDF":
            out["creationdate"] = metadata["datetime"]
        else:
            out["creationdate"] = metadata["datetime"].isoformat()
        out["moddate"] = out["creationdate"]
        out["creator"] = f"scantpaper v{VERSION}"
        if ftype == "DjVu":
            out["producer"] = "djvulibre"
        for key in ["author", "title", "subject", "keywords"]:
            if key in metadata and metadata[key] != "":
                out[key] = metadata[key]

    return out


def _append_pdf(
    filename: str,
    options: Mapping[str, object],
    request: Request,
    *,
    tools: ToolBoundary | None = None,
) -> int | None:
    if "options" not in options or options["options"] is None:
        return None
    suboptions = cast("Mapping[str, object]", options["options"])
    if "prepend" in suboptions:
        file1 = filename
        prepend = cast("str", suboptions["prepend"])
        file2 = prepend + ".bak"
        bak = file2
        out = prepend
        message = _("Error prepending PDF: %s")
        logger.info("Prepending PDF")

    elif "append" in suboptions:
        file2 = filename
        append = cast("str", suboptions["append"])
        file1 = append + ".bak"
        bak = file1
        out = append
        message = _("Error appending PDF: %s")
        logger.info("Appending PDF")

    else:
        return None

    try:
        pathlib.Path(out).rename(bak)
    except ValueError:
        request.error(_("Error creating backup of PDF"))
        return None

    runner = SaveToolBoundary() if tools is None else tools
    proc = runner.run(
        ["pdfunite", file1, file2, out],
        cast("TextIO | None", options["pidfile"]),
    )
    if proc.returncode:
        logger.info(proc.stderr)
        request.error(message % (proc.stderr))
    return proc.returncode


def _set_timestamp(options: Mapping[str, object]) -> None:
    suboptions = cast("Mapping[str, object]", options.get("options") or {})
    if (
        not suboptions
        or suboptions.get("set_timestamp") is None
        or suboptions.get("ps")
    ):
        return

    metadata = cast("Mapping[str, object]", options["metadata"])
    adatetime = cast("dt.datetime", metadata["datetime"])

    # Ensure adatetime is timezone-aware
    if adatetime.tzinfo is None:
        adatetime = adatetime.replace(tzinfo=dt.timezone.utc)

    epoch = dt.datetime(1970, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc)
    adatetime = (adatetime - epoch).total_seconds()
    if adatetime < 0:
        msg = "Unable to set file timestamp for dates prior to 1970"
        raise ValueError(msg)
    os.utime(cast("str", options["path"]), (adatetime, adatetime))


def _post_save_hook(
    filename: str,
    options: Mapping[str, object] | None,
    pidfile: TextIO | None = None,
    *,
    tools: ToolBoundary | None = None,
) -> None:
    command = options.get("post_save_hook") if options is not None else None
    if not isinstance(command, str) or not command:
        logger.debug("Skipping post-save hook: no command")
        return
    args = command.split(" ")
    for i, arg in enumerate(args):
        args[i] = re.sub(
            "%i", filename, arg, flags=re.MULTILINE | re.DOTALL | re.VERBOSE
        )
    logger.info(args)
    runner = SaveToolBoundary() if tools is None else tools
    runner.run_checked(args, pidfile, check=True)


def _encrypt_pdf(
    filename: str,
    options: Mapping[str, object],
    request: Request,
    *,
    tools: ToolBoundary | None = None,
) -> int:
    cmd = ["qpdf"]
    suboptions = cast("Mapping[str, object]", options["options"])
    if "user-password" in suboptions:
        # qpdf < 11 only accepts the positional --encrypt form
        # (user-password owner-password key-length); the
        # --owner-password/--user-password/--bits option style was added
        # in qpdf 11. Ubuntu 22.04 (jammy) ships qpdf 10 and is supported
        # until its EOL in June 2027; switch back to the option form once
        # jammy is no longer supported.
        password = cast("str", suboptions["user-password"])
        cmd += [
            "--encrypt",
            password,
            password,
            "256",
            "--allow-insecure",
            "--",
        ]
    cmd += [filename, cast("str", options["path"])]

    runner = SaveToolBoundary() if tools is None else tools
    spo = runner.run_checked(
        cmd,
        cast("TextIO | None", options.get("pidfile")),
        check=True,
        capture_output=True,
        text=True,
    )
    if spo.returncode != 0:
        logger.info(spo.stderr)
        request.error(_("Error encrypting PDF: %s") % (spo.stderr))
    return spo.returncode


def px2pt(pixels: int, resolution: float) -> float:
    """Convert pixels to points given the resolution."""
    return pixels / resolution * POINTS_PER_INCH


def _bbox2markup(
    xresolution: float,
    yresolution: float,
    height: float,
    bbox: list[int],
) -> list[float]:
    left = px2pt(bbox[LEFT], xresolution)
    right = px2pt(bbox[RIGHT], xresolution)
    top = height - px2pt(bbox[TOP], yresolution)
    bottom = height - px2pt(bbox[BOTTOM], yresolution)

    return [left, bottom, right, bottom, left, top, right, top]


# https://py-pdf.github.io/fpdf2/Annotations.html
def _add_annotations_to_pdf(page: object, gs_page: object) -> None:
    """Box is the same size as the page. We don't know the text position.

    Start at the top of the page (PDF coordinate system starts
    at the bottom left of the page).
    """
    xresolution, yresolution, _units = gs_page.get_resolution()
    height = px2pt(gs_page.height, yresolution)
    for box in Bboxtree(gs_page.annotations).each_bbox():
        if box["type"] != "page" and "text" in box and box["text"] != "":
            rgb = [int(ANNOTATION_COLOR[i * 2 : i * 2 + 2], 16) / 255 for i in range(3)]

            annot = page.annotation()
            annot.markup(
                box["text"],
                _bbox2markup(xresolution, yresolution, height, box["bbox"]),
                "Highlight",
                color=rgb,
                opacity=0.5,
            )
