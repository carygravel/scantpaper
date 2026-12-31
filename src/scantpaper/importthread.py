"""Threading model for the Document class."""

from __future__ import annotations

import logging
import pathlib
import re
import subprocess
import tempfile
import threading
from typing import TYPE_CHECKING, TextIO, cast

from PIL import Image
from typing_extensions import override

from scantpaper.basethread import (
    BaseThread,
    CancelledError,
    Request,
)
from scantpaper.helpers import Proc, exec_command, exec_command_run
from scantpaper.i18n import _
from scantpaper.page import Page

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable

    from scantpaper.payload import ImportOptions

logger = logging.getLogger(__name__)

image_format = {
    "pnm": "Portable anymap",
    "ppm": "Portable pixmap format (color)",
    "pgm": "Portable graymap format (gray scale)",
    "pbm": "Portable bitmap format (black and white)",
}

PDFIMAGES_LIST_COLUMNS = 14


class ToolBoundary:
    """External-process boundary used by the import worker.

    Tests substitute an instance of this class so import and save
    orchestration can run synchronously without spawning tools.
    """

    def run(self, cmd: list[str], pidfile: TextIO | None = None) -> Proc:
        """Run a command to completion and capture its output."""
        return exec_command(cmd, pidfile)

    def run_checked(
        self,
        cmd: str | list[str],
        pidfile: TextIO | None = None,
        **kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        """Run a command with subprocess.run-like options."""
        return cast(
            "Callable[..., subprocess.CompletedProcess[str]]", exec_command_run
        )(cmd, pidfile, **kwargs)


class Importhread(BaseThread):
    """subclass basethread for document."""

    def __init__(self, tools: ToolBoundary | None = None) -> None:
        """Initialise the import worker."""
        BaseThread.__init__(self)
        self.tools = ToolBoundary() if tools is None else tools
        self.lock = threading.Lock()
        self.running_pids = {}
        self.message = None
        self.progress = None
        self.cancel = False
        self.paper_sizes = {}

    def _request_pidfile(self, request: Request) -> TextIO | None:
        """Locate the pidfile attached to a request for this thread."""
        pidfile = cast("TextIO | None", getattr(request, "pidfile", None))
        if pidfile is not None:
            return pidfile
        for args in request.args:
            if isinstance(args, dict) and "pidfile" in args:
                return cast("TextIO | None", args["pidfile"])
        return None

    def _release_pidfile(self, request: Request) -> None:
        """Deregister and close a request's pidfile, suppressing errors."""
        pidfile = self._request_pidfile(request)
        if pidfile is None:
            return
        with self.lock:
            self.running_pids.pop(pidfile, None)
            try:
                pidfile.close()
            except (OSError, ValueError):
                logger.warning("Error closing PID file %s", pidfile, exc_info=True)

    @override
    def _request_completed(self, _request: Request) -> None:
        """Release the request's pidfile now that its handler has finished."""
        self._release_pidfile(_request)

    @override
    def _request_drained(self, _request: Request) -> None:
        """Release the pidfile of a queued request cancelled before it starts."""
        self._release_pidfile(_request)

    def do_cancel(self, _request: Request) -> None:
        """Cancel running tasks."""
        self.cancel = False

    def check_cancelled(self) -> None:
        """Check if operation was cancelled."""
        if self.cancel:
            raise CancelledError

    def do_get_file_info(self, request: Request) -> dict[str, object]:
        """Get file info."""
        path, password = cast("tuple[str, str]", request.args)
        pidfile = getattr(request, "pidfile", None)
        info = {}
        if not pathlib.Path(path).exists():
            raise FileNotFoundError(_("File %s not found") % (path,))

        logger.info("Getting info for %s", path)
        proc = self.tools.run(["file", "-Lb", path], pidfile)
        if proc.stdout is None:
            raise RuntimeError(
                _("Error getting file info for %(path)s: %(error)s")
                % {"path": path, "error": proc.stderr}
            )
        proc.stdout = proc.stdout.rstrip()
        logger.info("Format: '%s'", proc.stdout)
        if proc.stdout in ["very short file (no magic)", "empty"]:
            raise RuntimeError(_("Error importing zero-length file %s.") % (path,))

        if re.search(r"SQLite[ ]3.x[ ]database", proc.stdout):
            info["path"] = path
            info["format"] = "session file"

        elif re.search(r"DjVu", proc.stdout):
            self._get_djvu_info(info, path, pidfile)

        elif re.search(r"PDF[ ]document", proc.stdout):
            self._get_pdf_info(info, path, password, request, pidfile)

        elif re.search(r"^TIFF[ ]image[ ]data", proc.stdout):
            self._get_tif_info(info, path, request, pidfile)

        else:
            # Get file type
            image = Image.open(path)

            self.check_cancelled()
            info["format"] = image.format

            logger.info("Format %s", info["format"])
            info["width"] = [image.width]
            info["height"] = [image.height]
            info["pages"] = 1

        info["path"] = path
        return info

    def _get_djvu_info(
        self, info: dict[str, object], path: str, pidfile: TextIO | None = None
    ) -> None:
        """Get DjVu info."""
        # Dig out the number of pages
        proc = self.tools.run(["djvudump", path], pidfile)
        if proc.stdout is None:
            raise RuntimeError(
                _("Please install djvulibre-bin in order to open DjVu files: %s")
                % (proc.stderr,)
            )

        logger.info(proc.stdout)
        self.check_cancelled()
        pages = 1
        regex = re.search(
            r"\s(\d+)\s+page", proc.stdout, re.MULTILINE | re.DOTALL | re.VERBOSE
        )
        if regex:
            pages = int(regex.group(1))

        # Dig out the size and resolution of each page
        width, height, ppi = [], [], []
        info["format"] = "DJVU"
        regex = re.findall(
            r"DjVu\s(\d+)x(\d+).+?\s+(\d+)\s+dpi",
            proc.stdout,
            re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        for _w, _h, _p in regex:
            width.append(int(_w))
            height.append(int(_h))
            ppi.append(int(_p))
            logger.info(
                "Page %s is %sx%s, %s ppi", len(ppi), width[-1], height[-1], ppi[-1]
            )

        if pages != len(ppi):
            raise RuntimeError(
                _("Unknown DjVu file structure. Please contact the author.")
            )

        info["width"] = width
        info["height"] = height
        info["ppi"] = ppi
        info["pages"] = pages
        info["path"] = path
        # Dig out the metadata
        proc = self.tools.run(["djvused", path, "-e", "print-meta"], pidfile)
        if proc.stdout is None:
            raise RuntimeError(
                _("Please install djvulibre-bin in order to open DjVu files: %s")
                % (proc.stderr,)
            )

        logger.info(proc.stdout)
        self.check_cancelled()

        # extract the metadata from the file
        _add_metadata_to_info(info, proc.stdout, r'\s+"([^"]+)')

    def _get_pdf_info(
        self,
        info: dict[str, object],
        path: str,
        password: str | None,
        request: Request,
        pidfile: TextIO | None = None,
    ) -> None:
        """Get PDF info."""
        info["format"] = "Portable Document Format"
        args = ["pdfinfo", "-isodates", path]
        if password is not None:
            args.insert(2, "-upw")
            args.insert(3, password)

        try:
            process = self.tools.run_checked(
                args, pidfile, capture_output=True, text=True, check=True
            )
        except subprocess.CalledProcessError as err:
            logger.info("stdout: %s", err.stdout)
            logger.info("stderr: %s", err.stderr)
            if err.stderr is not None and re.search(
                r"Incorrect[ ]password",
                err.stderr,
                re.MULTILINE | re.DOTALL | re.VERBOSE,
            ):
                info["encrypted"] = True
                return
            request.error(err.stderr)
            return

        info["pages"] = 1
        regex = re.search(
            r"Pages:\s+(\d+)",
            process.stdout,
            re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        if regex:
            info["pages"] = int(regex.group(1))

        logger.info("%s pages", info["pages"])
        floatr = r"\d+(?:[.]\d*)?"
        regex = re.search(
            rf"Page\ssize:\s+({floatr})\s+x\s+({floatr})\s+(\w+)",
            process.stdout,
            re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        if regex:
            info["page_size"] = [
                float(regex.group(1)),
                float(regex.group(2)),
                regex.group(3),
            ]
            logger.info(
                "Page size: %s x %s %s",
                regex.group(1),
                regex.group(2),
                regex.group(3),
            )

        self.check_cancelled()

        # extract the metadata from the file
        _add_metadata_to_info(info, process.stdout, r":\s+([^\n]+)")

    def _get_tif_info(
        self,
        info: dict[str, object],
        path: str,
        request: Request,
        pidfile: TextIO | None = None,
    ) -> None:
        """Get TIFF info."""
        info["format"] = "Tagged Image File Format"
        proc = self.tools.run(["tiffinfo", path], pidfile)
        if proc.stdout is None:
            raise RuntimeError(
                _("Please install libtiff-tools in order to open TIFF files: %s")
                % (proc.stderr,)
            )

        self.check_cancelled()
        logger.info(info)

        # Count number of pages
        info["pages"] = len(
            re.findall(
                r"TIFF[ ]Directory[ ]at[ ]offset",
                proc.stdout,
                re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
        )
        logger.info("%s pages", info["pages"])

        # Dig out the size of each page
        width, height = [], []
        regex = re.findall(
            r"Image\sWidth:\s(\d+)\sImage\sLength:\s(\d+)",
            proc.stdout,
            re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        for _w, _h in regex:
            width.append(int(_w))
            height.append(int(_h))
            request.data(f"Page {len(width)} is {width[-1]}x{height[-1]}")

        info["width"] = width
        info["height"] = height

    def do_import_file(self, request: Request) -> None:
        """Import file in thread."""
        args = cast("ImportOptions", request.args[0])
        if args["info"]["format"] == "DJVU":
            self._do_import_djvu(request)

        elif args["info"]["format"] == "Portable Document Format":
            self._do_import_pdf(request)

        elif args["info"]["format"] == "Tagged Image File Format":
            # Only one page, so skip tiffcp in case it gives us problems
            if args["last"] == 1:
                page = Page(
                    filename=args["info"]["path"],
                    dir=args["dir"],
                    format=args["info"]["format"],
                    width=args["info"]["width"][0],
                    height=args["info"]["height"][0],
                )
                request.data(
                    {
                        "type": "page",
                        "row": self.add_page(page),
                    }
                )

            # Split the tiff into its pages and import them individually
            elif args["last"] >= args["first"] and args["first"] > 0:
                for i in range(args["first"] - 1, args["last"] - 1 + 1):
                    self.progress = i / (args["last"] - args["first"] + 1)
                    self.message = _("Importing page %(current)i of %(total)i") % {
                        "current": i,
                        "total": args["last"] - args["first"] + 1,
                    }
                    with tempfile.NamedTemporaryFile(
                        dir=args["dir"], suffix=".tif"
                    ) as tif:
                        self.tools.run_checked(
                            ["tiffcp", f"{args['info']['path']},{i}", tif.name],
                            args.get("pidfile"),
                            check=True,
                        )
                        self.check_cancelled()
                        page = Page(
                            filename=tif.name,
                            dir=args["dir"],
                            format=args["info"]["format"],
                            width=args["info"]["width"][i - 1],
                            height=args["info"]["height"][i - 1],
                        )
                        request.data(
                            {
                                "type": "page",
                                "row": self.add_page(page),
                            }
                        )

        else:
            page = Page(
                filename=args["info"]["path"],
                dir=args["dir"],
                format=args["info"]["format"],
                width=args["info"]["width"][0],
                height=args["info"]["height"][0],
            )
            page.get_resolution(self.paper_sizes)
            request.data(
                {
                    "type": "page",
                    "row": self.add_page(page),
                }
            )

    def get_file_info(
        self, path: str, password: str | None, **kwargs: object
    ) -> uuid.UUID:
        """Get file info."""
        return self.send("get_file_info", path, password, **kwargs)

    def import_file(self, **kwargs: object) -> uuid.UUID:
        """Import file."""
        callbacks = _note_callbacks(kwargs)
        return self.send("import_file", kwargs, **callbacks)

    def _do_import_djvu(self, request: Request) -> None:
        args = cast("ImportOptions", request.args[0])
        # Extract images from DjVu
        if args["last"] >= args["first"] and args["first"] > 0:
            for i in range(args["first"], args["last"] + 1):
                self.progress = (i - 1) / (args["last"] - args["first"] + 1)
                self.message = _("Importing page %(current)i of %(total)i") % {
                    "current": i,
                    "total": args["last"] - args["first"] + 1,
                }
                with tempfile.NamedTemporaryFile(dir=args["dir"], suffix=".tif") as tif:
                    self.tools.run_checked(
                        [
                            "ddjvu",
                            "-format=tiff",
                            f"-page={i}",
                            args["info"]["path"],
                            tif.name,
                        ],
                        args.get("pidfile"),
                        check=True,
                    )
                    txt = self.tools.run_checked(
                        [
                            "djvused",
                            args["info"]["path"],
                            "-e",
                            f"select {i}; print-txt",
                        ],
                        args.get("pidfile"),
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout
                    ann = self.tools.run_checked(
                        [
                            "djvused",
                            args["info"]["path"],
                            "-e",
                            f"select {i}; print-ant",
                        ],
                        args.get("pidfile"),
                        check=True,
                        capture_output=True,
                        text=True,
                    ).stdout
                    self.check_cancelled()
                    page = Page(
                        filename=tif.name,
                        dir=args["dir"],
                        format="Tagged Image File Format",
                        resolution=(
                            args["info"]["ppi"][i - 1],
                            args["info"]["ppi"][i - 1],
                            "PixelsPerInch",
                        ),
                        width=args["info"]["width"][i - 1],
                        height=args["info"]["height"][i - 1],
                    )
                    try:
                        page.import_djvu_txt(txt)
                    except (OSError, PermissionError, ValueError) as err:
                        request.data(
                            None, f"Caught error parsing DjVU text layer: {err}"
                        )

                    try:
                        page.import_djvu_ann(ann)
                    except (OSError, PermissionError):
                        logger.exception("Caught error parsing DjVU annotation layer")
                        request.error("Error: parsing DjVU annotation layer")

                    request.data(
                        {
                            "type": "page",
                            "row": self.add_page(page),
                        }
                    )

    def _do_import_pdf(self, request: Request) -> None:
        args = cast("ImportOptions", request.args[0])

        # Extract images from PDF
        warning_flag = False
        for i in range(args["first"], args["last"] + 1):
            # Remove any extraction files left over from a previous page
            for fname in pathlib.Path().glob("x-*"):
                pathlib.Path(fname).unlink()

            out = self.tools.run_checked(
                _pdf_cmd_with_password(
                    [
                        "pdfimages",
                        "-f",
                        str(i),
                        "-l",
                        str(i),
                        "-list",
                        args["info"]["path"],
                    ],
                    args["password"],
                ),
                args.get("pidfile"),
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            entries = _parse_pdfimages_list(out)

            try:
                self.tools.run_checked(
                    _pdf_cmd_with_password(
                        [
                            "pdfimages",
                            "-f",
                            str(i),
                            "-l",
                            str(i),
                            args["info"]["path"],
                            "x",
                        ],
                        args["password"],
                    ),
                    args.get("pidfile"),
                    check=True,
                )
            except subprocess.CalledProcessError:
                request.error(_("Error extracting images from PDF"))
                return
            self.check_cancelled()

            images_and_resolution, warning = _correlate_pdf_images(entries)
            warning_flag = warning_flag or warning
            self._import_pdf_images(request, i, images_and_resolution)

        if warning_flag:
            request.error(
                None,
                _(
                    "Warning: scantpaper expects one image per page, but "
                    "this was not satisfied. It is probable that the PDF "
                    "has not been correctly imported. If you wish to add "
                    "scans to an existing PDF, use the prepend/append to "
                    "PDF options in the Save dialogue."
                ),
            )

    def _import_pdf_images(
        self,
        request: Request,
        i: int,
        images_and_resolution: list[tuple[str, float | None, float | None, str | None]],
    ) -> None:
        """Import the images extracted from a PDF page."""
        for fname, xresolution, yresolution, mask_fname in images_and_resolution:
            if mask_fname is not None:
                _composite_over_white(fname, mask_fname)
                pathlib.Path(mask_fname).unlink()
            regex = re.search(r"([^.]+)$", fname, re.MULTILINE | re.DOTALL | re.VERBOSE)
            if regex:
                ext = regex.group(1)
                try:
                    page = Page(
                        filename=fname,
                        dir=cast("dict[str, object]", request.args[0])["dir"],
                        format=image_format[ext],
                        resolution=(xresolution, yresolution, "PixelsPerInch"),
                    )
                    page.import_pdftotext(self._extract_text_from_pdf(request, i))
                    request.data(
                        {
                            "type": "page",
                            "row": self.add_page(page),
                        }
                    )
                    pathlib.Path(fname).unlink()
                except (OSError, PermissionError):
                    logger.exception("Caught error importing PDF")
                    request.error(_("Error importing PDF"))

    def _extract_text_from_pdf(self, request: Request, i: int) -> str:
        args = cast("ImportOptions", request.args[0])
        with tempfile.NamedTemporaryFile(
            mode="w+t", dir=args["dir"], suffix=".html"
        ) as html:
            spo = self.tools.run_checked(
                _pdf_cmd_with_password(
                    [
                        "pdftotext",
                        "-bbox",
                        "-f",
                        str(i),
                        "-l",
                        str(i),
                        args["info"]["path"],
                        html.name,
                    ],
                    args["password"],
                ),
                args.get("pidfile"),
                capture_output=True,
                text=True,
            )
            self.check_cancelled()
            if spo.returncode != 0:
                request.error(_("Error extracting text layer from PDF"))
            return html.read()


def _add_metadata_to_info(info: dict[str, object], string: str, regex: str) -> None:
    kw_lookup = {
        "Title": "title",
        "Subject": "subject",
        "Keywords": "keywords",
        "Author": "author",
        "CreationDate": "datetime",
    }
    for key, value in kw_lookup.items():
        match = re.search(
            rf"{key}{regex}", string, re.MULTILINE | re.DOTALL | re.VERBOSE
        )
        if match:
            info[value] = match.group(1)


def _pdf_cmd_with_password(cmd: list[str], password: str | None) -> list[str]:
    if password is not None:
        cmd.insert(1, "-upw")
        cmd.insert(2, password)
    return cmd


def _parse_pdfimages_list(out: str) -> list[dict[str, object]]:
    """Parse pdfimages -list output into a list of image entries."""
    entries: list[dict[str, object]] = []
    for line in out.splitlines():
        tokens = line.split()
        if len(tokens) < PDFIMAGES_LIST_COLUMNS:
            continue
        try:
            page = int(tokens[0])
            num = int(tokens[1])
        except ValueError:
            continue
        entries.append(
            {
                "page": page,
                "num": num,
                "type": tokens[2],
                "x_ppi": float(tokens[-4]),
                "y_ppi": float(tokens[-3]),
            }
        )
    return entries


def _composite_over_white(image_path: str, mask_path: str) -> bool:
    """Composite the image over a white background using its soft mask, in place."""
    try:
        image = Image.open(image_path)
        mask = Image.open(mask_path)
        if image.size != mask.size:
            return False
        background = Image.new("RGB", image.size, "white")
        result = Image.composite(image.convert("RGB"), background, mask.convert("L"))
        if image.mode not in ("RGB", "RGBA"):
            result = result.convert("L")
        result.save(image_path)
    except (OSError, ValueError):
        return False
    return True


def _correlate_pdf_images(
    entries: list[dict[str, object]],
) -> tuple[list[tuple[str, float | None, float | None, str | None]], bool]:
    """Correlate extracted files with pdfimages -list entries by index."""
    images = sorted(str(x) for x in pathlib.Path().glob("x-??*.???"))
    if len(images) != len(entries):
        # Unexpected structure: import every file and warn
        xresolution, yresolution = None, None
        if entries:
            xresolution = float(cast("str", entries[0]["x_ppi"]))
            yresolution = float(cast("str", entries[0]["y_ppi"]))
        return [(fname, xresolution, yresolution, None) for fname in images], True
    images_and_resolution = []
    paired_masks = set()
    for i, (fname, entry) in enumerate(zip(images, entries, strict=False)):
        if entry["type"] == "image":
            mask_fname = None
            if i + 1 < len(entries) and entries[i + 1]["type"] == "smask":
                mask_fname = images[i + 1]
                paired_masks.add(images[i + 1])
            images_and_resolution.append(
                (
                    fname,
                    float(cast("str", entry["x_ppi"])),
                    float(cast("str", entry["y_ppi"])),
                    mask_fname,
                )
            )
    for fname, entry in zip(images, entries, strict=False):
        if entry["type"] != "image" and fname not in paired_masks:
            pathlib.Path(fname).unlink()
    return images_and_resolution, len(images_and_resolution) != 1


def _note_callbacks(kwargs: dict[str, object]) -> dict[str, object]:
    callbacks = {}
    for callback in [
        "queued",
        "started",
        "running",
        "data",
        "finished",
        "error",
        "mark_saved",
        "display",
        "updated_page",
    ]:
        name = callback + "_callback"
        if name in kwargs:
            callbacks[name] = kwargs.pop(name)
    return callbacks
