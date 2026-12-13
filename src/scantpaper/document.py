"""main document IO methods."""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import re
import sys
from collections import defaultdict
from functools import partial
from typing import TYPE_CHECKING, Any, cast

from scantpaper.basedocument import BaseDocument
from scantpaper.bboxtree import unescape_utf8
from scantpaper.const import EMPTY
from scantpaper.i18n import _

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from scantpaper.basethread import Response

logger = logging.getLogger(__name__)

STRING_FORMAT = 8
YEAR = 5
BOX_TOLERANCE = 5
ALL_PENDING_ZOMBIE_PROCESSES = -1
INFINITE = -1
SIGNAL_MASK = 127
MONTHS_PER_YEAR = 12
DAYS_PER_MONTH = 31
HOURS_PER_DAY = 24
MINUTES_PER_HOUR = 60
SECONDS_PER_MINUTE = 60
STRFTIME_YEAR_OFFSET = -1900
STRFTIME_MONTH_OFFSET = -1
MIN_YEAR_FOR_DATECALC = 1970
LAST_ELEMENT = -1


class Document(BaseDocument):
    """More methods."""

    def import_files(self, **options: object) -> None:
        """Avoid race conditions by running get_file_info on all files before importing."""
        info: list[dict[str, Any]] = []
        options["passwords"] = []
        for i in range(len(cast("list[object]", options["paths"]))):
            self._get_file_info_finished_callback1(i, info, options)

    def _get_file_info_finished_callback1(
        self, i: int, infolist: list[dict[str, Any]], options: dict[str, Any]
    ) -> None:
        options = defaultdict(None, options)
        path = options["paths"][i]

        # File in which to store the process ID
        # so that it can be killed if necessary
        options["pidfile"] = self.create_pidfile(options, "get_file_info")

        def _select_next_finished_callback(response: Response) -> None:
            if (
                isinstance(response.info, dict)
                and "encrypted" in response.info
                and response.info["encrypted"]
                and "password_callback" in options
            ):
                options["passwords"].append(
                    cast("Callable[[object], object]", options["password_callback"])(
                        path
                    )
                )
                if (options["passwords"][i] is not None) and options["passwords"][
                    i
                ] != EMPTY:
                    self._get_file_info_finished_callback1(i, infolist, options)
                return

            infolist.append(cast("dict[str, Any]", response.info))
            if i == len(options["paths"]) - 1:
                self._get_file_info_finished_callback2(infolist, options)

        self.thread.get_file_info(
            path,
            options["passwords"][i] if i < len(options["passwords"]) else None,
            pidfile=options["pidfile"],
            queued_callback=options.get("queued_callback"),
            started_callback=options.get("started_callback"),
            running_callback=options.get("running_callback"),
            error_callback=options.get("error_callback"),
            finished_callback=_select_next_finished_callback,
        )

    def _get_file_info_finished_callback2_multiple_files(
        self, info: list[dict[str, Any]], options: dict[str, Any]
    ) -> None:
        for i in info:
            if i["format"] == "session file":
                logger.error(
                    "Cannot open a session file at the same time as another file."
                )
                if options["error_callback"]:
                    cast("Callable[..., object]", options["error_callback"])(
                        None,
                        "Open file",
                        _(
                            "Error: cannot open a session file at the same "
                            "time as another file."
                        ),
                    )

                return

            if cast("int", i["pages"]) > 1:
                logger.error(
                    "Cannot import a multipage file at the same time as another file."
                )
                if options["error_callback"]:
                    cast("Callable[..., object]", options["error_callback"])(
                        None,
                        "Open file",
                        _(
                            "Error: importing a multipage file at the same "
                            "time as another file."
                        ),
                    )

                return

        finished_callback = cast("Callable[..., object]", options["finished_callback"])
        del options["paths"]
        del options["finished_callback"]
        for i, item in enumerate(info):
            if "metadata_callback" in options:
                cast("Callable[..., object]", options["metadata_callback"])(
                    _extract_metadata(item)
                )

            if i == len(info) - 1:

                def batch_finished_callback(response: Response) -> None:
                    # Renumber once after the whole batch in case a concurrent
                    # action occurred mid-import; a single pass is negligible.
                    self.renumber()
                    finished_callback(response)

                options["finished_callback"] = batch_finished_callback

            self.import_file(info=item, first_page=1, last_page=1, **options)

    def _get_file_info_finished_callback2(
        self, info: list[dict[str, Any]], options: dict[str, Any]
    ) -> None:
        if len(info) > 1:
            self._get_file_info_finished_callback2_multiple_files(info, options)

        elif info[0]["format"] == "session file":
            self.open_session(db=info[0]["path"], **options)

        else:
            if options.get("metadata_callback"):
                cast("Callable[..., object]", options["metadata_callback"])(
                    _extract_metadata(info[0])
                )

            first_page = 1
            last_page = cast("int", info[0]["pages"])
            if options.get("pagerange_callback") and last_page > 1:
                first_page, last_page = cast(
                    "Callable[[object], tuple[object, object]]",
                    options["pagerange_callback"],
                )(info[0])
                if first_page is None or last_page is None:
                    return

            password = options["passwords"][0] if options.get("passwords") else None
            for key in ["paths", "passwords", "password_callback"]:
                options.pop(key, None)
            self.import_file(
                info=info[0],
                password=password,
                first_page=first_page,
                last_page=last_page,
                **options,
            )

    def import_file(self, **kwargs: object) -> None:
        """Import file."""
        # File in which to store the process ID
        # so that it can be killed if necessary
        kwargs.pop("data_callback", None)
        kwargs["pidfile"] = self.create_pidfile(kwargs, "import_file")
        kwargs["dir"] = EMPTY
        if self.dir is not None:
            kwargs["dir"] = self.dir
        kwargs["first"] = kwargs.pop("first_page")
        kwargs["last"] = kwargs.pop("last_page")

        def _import_file_data_callback(response: Response) -> None:
            try:
                self.add_page(*cast("dict[str, Any]", response.info)["row"])
            except (AttributeError, TypeError):
                if "logger_callback" in kwargs:
                    cast("Callable[..., object]", kwargs["logger_callback"])(response)

        self.thread.import_file(data_callback=_import_file_data_callback, **kwargs)

    def _post_process_rotate(self, page_id: int, options: dict[str, Any]) -> None:

        def updated_page_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                del options["rotate"]
                self._post_process_scan(info["row"][2], options)

        rotate_options = options.copy()
        rotate_options["angle"] = options["rotate"]
        rotate_options["page"] = page_id
        rotate_options["updated_page_callback"] = updated_page_callback
        del rotate_options["finished_callback"]
        self.rotate(**rotate_options)

    def _post_process_auto_rotate(self, page_id: int, options: dict[str, Any]) -> None:
        """Auto-rotate a scanned page, then continue the postprocessing chain."""

        def summary_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and info.get("type") == "auto-rotate-summary":
                del options["auto_rotate"]
                self._post_process_scan(page_id, options)

        auto_options = options.copy()
        auto_options["pages"] = [page_id]
        auto_options["tessdata_dir"] = options.get("tessdata_dir", "")
        auto_options["summary_callback"] = summary_callback
        for key in ("finished_callback", "data_callback", "auto_rotate"):
            auto_options.pop(key, None)
        self.auto_rotate(**auto_options)

    def _post_process_enforce_depth(
        self, page_id: int, options: dict[str, Any]
    ) -> None:
        """Convert a page delivered deeper than the requested 1-bit depth."""

        def updated_page_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                del options["enforce_depth"]
                self._post_process_scan(info["row"][2], options)

        threshold_options = options.copy()
        threshold_options["threshold"] = options["depth_threshold"]
        threshold_options["page"] = page_id
        threshold_options["updated_page_callback"] = updated_page_callback
        del threshold_options["finished_callback"]
        self.threshold(**threshold_options)

    def _post_process_unpaper(self, page_id: int, options: dict[str, Any]) -> None:

        def updated_page_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                del options["unpaper"]
                self._post_process_scan(info["row"][2], options)

        unpaper_options = options.copy()
        unpaper_options["options"] = {
            "command": options["unpaper"].get_cmdline(),
            "direction": options["unpaper"].get_option("direction"),
        }
        unpaper_options["page"] = page_id
        unpaper_options["updated_page_callback"] = updated_page_callback
        del unpaper_options["finished_callback"]
        self.unpaper(**unpaper_options)

    def _post_process_udt(self, page_id: int, options: dict[str, Any]) -> None:

        def updated_page_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                del options["udt"]
                self._post_process_scan(info["row"][2], options)

        udt_options = options.copy()
        udt_options["page"] = page_id
        udt_options["command"] = options["udt"]
        udt_options["updated_page_callback"] = updated_page_callback
        self.user_defined(**udt_options)

    def _post_process_ocr(self, page_id: int, options: dict[str, Any]) -> None:

        def ocr_finished_callback(_response: Response) -> None:
            del options["ocr"]
            self._post_process_scan(None, options)  # to fire finished_callback

        self.ocr_pages(
            pages=[page_id],
            threshold=options.get("threshold"),
            engine=options["engine"],
            language=options["language"],
            psm=options.get("psm"),
            engine_mode=options.get("engine_mode"),
            variables=options.get("variables", ""),
            queued_callback=options.get("queued_callback"),
            started_callback=options.get("started_callback"),
            finished_callback=ocr_finished_callback,
            error_callback=options.get("error_callback"),
            display_callback=options.get("display_callback"),
        )

    def _post_process_scan(self, page_id: int | None, options: dict[str, Any]) -> None:
        options = defaultdict(None, options)

        if options.get("enforce_depth"):
            self._post_process_enforce_depth(cast("int", page_id), options)
            return

        if options.get("rotate"):
            self._post_process_rotate(cast("int", page_id), options)
            return

        if options.get("auto_rotate"):
            self._post_process_auto_rotate(cast("int", page_id), options)
            return

        if options.get("unpaper"):
            self._post_process_unpaper(cast("int", page_id), options)
            return

        if options.get("udt"):
            self._post_process_udt(cast("int", page_id), options)
            return

        if options.get("ocr"):
            self._post_process_ocr(cast("int", page_id), options)
            return

        if options.get("finished_callback"):
            cast("Callable[..., object]", options["finished_callback"])(None)

    def import_scan(self, **kwargs: object) -> None:
        """Take new scan, display it, and set off any post-processing chains."""
        page_kwargs = {
            "resolution": kwargs["resolution"],
            "format": "Portable anymap",
        }
        for key in ["image_object", "filename", "dir"]:
            if key in kwargs:
                page_kwargs[key] = kwargs[key]

        import_scan_kwargs = kwargs.copy()

        def _post_process(page_id: int, options: dict[str, Any]) -> None:
            self._post_process_scan(page_id, options)

        import_scan_kwargs["data_callback"] = partial(
            self.data_callback, options=kwargs, post_process=_post_process
        )
        if "finished_callback" in import_scan_kwargs:
            del import_scan_kwargs["finished_callback"]
        self.thread.import_page(**import_scan_kwargs)

    def split_page(self, **kwargs: object) -> None:
        """Split a page vertically or horizontally, creating an additional page."""
        kwargs.pop("data_callback", None)
        data_callback = partial(self.data_callback, options=dict(kwargs))
        self.thread.split_page(data_callback=data_callback, **kwargs)

    def ocr_pages(self, **kwargs: object) -> None:
        """Wrap the various OCR engines."""
        for page in cast("list[object]", kwargs["pages"]):
            kwargs["page"] = page
            if kwargs["engine"] == "tesseract":
                self.tesseract(**kwargs)

    def unpaper(self, **kwargs: object) -> None:
        """Run unpaper on the given page."""
        kwargs.pop("data_callback", None)
        data_callback = partial(self.data_callback, options=dict(kwargs))
        self.thread.unpaper(data_callback=data_callback, **kwargs)

    def user_defined(self, **kwargs: object) -> None:
        """Run a user-defined command on a page."""
        kwargs.pop("data_callback", None)
        data_callback = partial(self.data_callback, options=dict(kwargs))
        self.thread.user_defined(data_callback=data_callback, **kwargs)

    def auto_rotate(self, **kwargs: object) -> None:
        """Detect and correct the orientation of the given pages."""
        kwargs.pop("data_callback", None)
        summary_callback = kwargs.pop("summary_callback", None)
        self._note_callbacks(kwargs, "auto_rotate")

        def _data_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and info.get("type") == "auto-rotate-summary":
                if summary_callback is not None:
                    cast("Callable[..., object]", summary_callback)(response)
                return
            self.data_callback(response, options=dict(kwargs))

        self.thread.auto_rotate(data_callback=_data_callback, **kwargs)

    def undo(
        self,
        finished_callback: Callable[..., object] | None = None,
        error_callback: Callable[..., object] | None = None,
    ) -> None:
        """Undo the last action."""
        self.thread.send("set_selection", self.get_selected_indices())

        def _undo_finished(response: Response) -> None:
            # Block slist signals whilst updating
            self.get_model().handler_block(self.row_changed_signal)
            self.get_selection().handler_block(self.selection_changed_signal)
            self._block_signals = True
            self.data = cast("dict[str, Any]", response.info)["snapshot"]
            self._block_signals = False

            # Unblock slist signals now finished
            self.get_selection().handler_unblock(self.selection_changed_signal)
            self.get_model().handler_unblock(self.row_changed_signal)

            # Reselect the pages to display the detail view
            self.select(cast("dict[str, Any]", response.info)["selection"])

            if finished_callback is not None:
                finished_callback()

        callbacks = {"finished_callback": _undo_finished}
        if error_callback is not None:
            callbacks["error_callback"] = error_callback
        self.thread.send("undo", **callbacks)

    def unundo(
        self,
        finished_callback: Callable[..., object] | None = None,
        error_callback: Callable[..., object] | None = None,
    ) -> None:
        """Redo the last action."""
        self.thread.send("set_selection", self.get_selected_indices())

        def _redo_finished(response: Response) -> None:
            # Block slist signals whilst updating
            self.get_model().handler_block(self.row_changed_signal)
            self.get_selection().handler_block(self.selection_changed_signal)
            self._block_signals = True
            self.data = cast("dict[str, Any]", response.info)["snapshot"]
            self._block_signals = False

            # Unblock slist signals now finished
            self.get_selection().handler_unblock(self.selection_changed_signal)
            self.get_model().handler_unblock(self.row_changed_signal)

            # Reselect the pages to display the detail view
            self.select(cast("dict[str, Any]", response.info)["selection"])

            if finished_callback is not None:
                finished_callback()

        callbacks = {"finished_callback": _redo_finished}
        if error_callback is not None:
            callbacks["error_callback"] = error_callback
        self.thread.send("redo", **callbacks)

    def begin_undo_batch(self) -> None:
        """Begin a batch of operations that undo/redo as one step."""
        self.thread.send("begin_batch")

    def end_undo_batch(self) -> None:
        """End a batch of operations that undo/redo as one step."""
        self.thread.send("end_batch")

    def indices2pages(self, list_of_indices: list[int]) -> Iterator[object]:
        """Convert an array of indices into an array of UUIDs."""
        return (self.data[x][2] for x in list_of_indices)

    def get_selected_properties(self) -> tuple[float | None, float | None]:
        """Get the selected properties."""
        page = self.get_selected_indices()
        xresolution = None
        yresolution = None
        if len(page) > 0:
            i = page.pop(0)
            xresolution, yresolution = self.thread.get_resolution(self.data[i][2])
            logger.debug(
                "Page %s has resolutions %s,%s",
                self.data[i][0],
                xresolution,
                yresolution,
            )

        for i in page:
            xres, yres = self.thread.get_resolution(self.data[i][2])
            if xres != xresolution:
                xresolution = None
                break

        for i in page:
            xres, yres = self.thread.get_resolution(self.data[i][2])
            if yres != yresolution:
                yresolution = None
                break

        # round the value to a sensible number of significant figures
        return cast("tuple[float | None, float | None]", (xresolution, yresolution))


def _is_placeholder_title(value: str) -> bool:
    """Check whether a title is a placeholder such as 'Untitled'."""
    return value.strip().strip("'").strip().lower() == "untitled"


def _extract_metadata(info: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    for key, value in info.items():
        if (
            re.search(
                r"(author|title|subject|keywords)",
                key,
                re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
            and value != "NONE"
            and not (key == "title" and _is_placeholder_title(unescape_utf8(value)))
        ):
            metadata[key] = unescape_utf8(value)

    if "datetime" in info and info["format"] in ["Portable Document Format", "DJVU"]:
        # before python 3.11, fromisoformat() did not understand Z==UTC, or TZs without minutes
        if sys.version_info < (3, 11):
            if info["datetime"][-1] == "Z":
                info["datetime"] = info["datetime"][:-1] + "+00:00"
            elif re.search(
                r"^\d\d\d\d-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d$", str(info["datetime"])
            ):
                info["datetime"] = cast("str", info["datetime"]) + ":00"
        with contextlib.suppress(ValueError):
            metadata["datetime"] = dt.datetime.fromisoformat(info["datetime"])

    return metadata
