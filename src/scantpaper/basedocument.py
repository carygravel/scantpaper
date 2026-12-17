"""Base document methods."""

from __future__ import annotations

import logging
import os
import pathlib
import queue
import signal
import tempfile
from collections import defaultdict
from functools import partial
from typing import TYPE_CHECKING, cast

import gi

from scantpaper.basethread import Request, Response, ResponseType
from scantpaper.docthread import INSERT_AT_START, DocThread
from scantpaper.helpers import _weak_callback, remove_session_snapshot, slurp
from scantpaper.i18n import _
from scantpaper.simplelist import SimpleList

if TYPE_CHECKING:
    from collections.abc import Callable

gi.require_version("Gtk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import (  # noqa: E402
    Gdk,
    GdkPixbuf,
    Gio,
    GLib,
    GObject,
    Gtk,
)

logger = logging.getLogger(__name__)


class _RowDrag(GObject.Object):
    """Internal payload for a thumbnail-row drag (never text)."""

    __gtype_name__ = "ScantpaperRowDrag"


class BaseDocument(SimpleList):
    """a Document is a simple list of pages, backed by SQLite."""

    jobs_completed = 0
    jobs_total = 0

    def __init__(self, **kwargs: object) -> None:
        """Initialise BaseDocument."""
        columns = {"#": "int", _("Thumbnails"): "pixbuf", "Page ID": "hint"}
        super().__init__(**columns)
        self.add_css_class("thumbnail-list")
        self.thread = DocThread(**kwargs)
        self.thread.register_callback("display", "after", "data")
        self.thread.register_callback("updated_page", "after", "data")
        self.set_selection_mode(multiple=True)
        self.set_headers_visible(visible=False)
        self.dir: str | pathlib.Path | None = None
        self._suppress_delete = False
        for key, val in kwargs.items():
            setattr(self, key, val)
        if getattr(self, "dir", None) is None:
            self.dir = self.thread.dir
        if isinstance(self.dir, str):
            self.dir = pathlib.Path(self.dir)

        # GTK4 drag-and-drop (replaces the GTK3 Gtk.TargetEntry /
        # drag_source_set / drag_dest_set API). A Gtk.DragSource starts an
        # internal row drag; one Gtk.DropTarget handles our own row drops and
        # another handles external file drops (GTK converts text/uri-list
        # into a Gdk.FileList automatically).
        #
        # Note: Gtk.TreeView.set_reorderable() is deliberately NOT enabled; it
        # would install its own drag source/drop target that reorders the
        # model directly, bypassing the worker reorder used here.
        self._internal_drag: bool = False
        self._drag_rows: list[int] | None = None
        drag_source = Gtk.DragSource()
        drag_source.set_actions(Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
        drag_source.connect("prepare", self._on_drag_prepare)
        drag_source.connect("drag-begin", self._on_drag_begin)
        drag_source.connect("drag-end", self._on_drag_end)
        self.add_controller(drag_source)

        files_target = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        files_target.connect("drop", self._on_drop_files)
        self.add_controller(files_target)
        self.files_drop_target = files_target

        rows_target = Gtk.DropTarget.new(
            _RowDrag, Gdk.DragAction.COPY | Gdk.DragAction.MOVE
        )
        rows_target.connect("accept", self._on_rows_accept)
        rows_target.connect("leave", self._on_rows_leave)
        rows_target.connect("drop", self._on_drop_rows)
        self.add_controller(rows_target)
        self.rows_drop_target = rows_target

        # Set the page number to be editable
        self.set_column_editable(0, editable=True)
        self.row_changed_signal = self.get_model().connect(
            "items-changed", _weak_callback(self, "_on_row_changed")
        )
        self.selection_changed_signal = self.get_selection().connect(
            "selection-changed", _weak_callback(self, "_on_selection_changed")
        )

        # selection changed signal is not being blocked correctly, so add an extra flag
        self._block_signals = False

    def _on_row_changed(
        self,
        _model: Gio.ListStore,
        _position: int,
        _removed: int,
        _added: int,
    ) -> None:
        """Set up the callback when the page number has been edited."""
        # Note uuids for selected pages
        selection = self.get_selected_indices()
        uuids = [self.data[i][2] for i in selection]

        self._block_row_changed()

        # Move the edited page to the position given by its number
        edited = None
        for i, row in enumerate(self.data):
            if row[0] != i + 1:
                edited = i
                break
        if edited is not None:
            new_position = max(
                1, min(int(cast("int", self.data[edited][0])), len(self.data))
            )
            if new_position - 1 != edited:
                row = self.get_row_data(edited)
                del self.data[edited]
                self.data.insert(new_position - 1, row)

        # Page numbers are always consecutive 1..n
        self.renumber()
        self._unblock_row_changed()

        # Select the renumbered pages via uuid
        selection = []
        for i in uuids:
            selection.append(self.find_page_by_uuid(i))
        self.select(selection)

    def _block_row_changed(self) -> None:
        """Block the list store's items-changed handler."""
        if self.row_changed_signal is not None:
            GObject.signal_handler_block(self.get_model(), self.row_changed_signal)

    def _block_selection_changed(self) -> None:
        """Block the selection model's selection-changed handler."""
        if self.selection_changed_signal is not None:
            GObject.signal_handler_block(
                self.get_selection(), self.selection_changed_signal
            )

    def _unblock_selection_changed(self) -> None:
        """Unblock the selection model's selection-changed handler."""
        if self.selection_changed_signal is not None:
            GObject.signal_handler_unblock(
                self.get_selection(), self.selection_changed_signal
            )

    def _on_selection_changed(
        self,
        _selection: Gtk.SelectionModel,
        _position: int = 0,
        _n_items: int = 0,
    ) -> None:
        """Store the new selection in the worker."""
        if self._block_signals:
            return
        self.thread.send("set_selection", self.get_selected_indices())

    def set_paper_sizes(self, paper_sizes: dict[str, object] | None = None) -> None:
        """Set the paper sizes in the manager and worker threads."""
        self.thread.send("set_paper_sizes", paper_sizes)

    def cancel(
        self,
        cancel_callback: Callable[..., object],
        process_callback: Callable[[int], object] | None = None,
    ) -> None:
        """Kill all running processes."""
        with self.thread.lock:
            # Empty the response queue first so the cancelled notifications
            # queued below are not swallowed by the drain
            logger.info("Emptying process queue")
            try:
                while self.thread.responses.get(False):
                    pass
            except queue.Empty:
                pass

        # Cancel queued requests so their requesters are notified. Run this
        # outside the lock: the worker's drain hook takes the same lock to
        # release the request's PID file.
        self.thread.drain_cancelled_requests()

        with self.thread.lock:
            # Then send the thread a cancel signal
            # to stop it going beyond the next break point
            self.thread.cancel = True

            # Kill all running processes in the thread
            for pidfile in list(self.thread.running_pids):
                try:
                    content = slurp(pidfile)
                except (OSError, TypeError, ValueError):
                    # The request may have completed and closed its pidfile
                    # between the snapshot and this read.
                    self.thread.running_pids.pop(pidfile, None)
                    continue
                try:
                    pid = int(content)
                except (TypeError, ValueError):
                    continue
                if pid <= 1:
                    del self.thread.running_pids[pidfile]
                    continue
                if process_callback is not None:
                    process_callback(pid)

                logger.info("Killing PID %s", pid)

                try:
                    os.killpg(os.getpgid(pid), signal.SIGKILL)
                except ProcessLookupError:
                    logger.info("PID %s already dead", pid)
                finally:
                    del self.thread.running_pids[pidfile]

        # Add a cancel request to ensure the reply is not blocked
        logger.info("Requesting cancel")
        self.thread.send("cancel", finished_callback=cancel_callback)

    def create_pidfile(
        self, options: dict[str, object], process: str = "unknown"
    ) -> object | None:
        """Create file in which to store the PID."""
        options = defaultdict(None, options)
        try:
            # SIM115: the pidfile handle escapes to the thread's running_pids
            # registry so that cancel() can later read the spawn pid from it.
            pidfile = tempfile.TemporaryFile(  # noqa: SIM115
                dir=self.dir, suffix=".pid", mode="w+t"
            )
        except (OSError, PermissionError) as err:
            logger.exception("Caught error writing to %s", self.dir)
            error_callback = options.get("error_callback")
            if error_callback is not None:
                request = Request(process, (dict(options),), None)
                response = Response(
                    type=ResponseType.ERROR,
                    request=request,
                    info=None,
                    status=f"Error: unable to write to {self.dir}: {err}",
                    num_completed_jobs=None,
                    total_jobs=None,
                    pending=None,
                )
                cast("Callable[..., object]", error_callback)(response)
            return None
        if getattr(self.thread, "running_pids", None) is not None:
            with self.thread.lock:
                self.thread.running_pids[pidfile] = pidfile
        return pidfile

    def data_callback(
        self,
        response: Response,
        options: dict[str, object],
        post_process: Callable[..., object] | None = None,
    ) -> None:
        """Add a page from a worker response, then log any errors."""
        info = response.info
        if isinstance(info, dict) and "type" in info and info["type"] == "page":
            self.add_page(*info["row"], **info)
            if post_process:
                post_process(info["row"][2], options)
        elif (
            isinstance(info, dict)
            and info.get("type") == "user-message"
            and "message_callback" in options
        ):
            cast("Callable[..., object]", options["message_callback"])(response)
        elif isinstance(info, (str, float)) and "progress_callback" in options:
            cast("Callable[..., object]", options["progress_callback"])(response)
        elif "logger_callback" in options:
            cast("Callable[..., object]", options["logger_callback"])(response)

    def find_page_by_uuid(self, uid: object) -> int | None:
        """Return page index given uuid."""
        if uid is None:
            logger.error("find_page_by_uuid() called with None")
            return None

        for i, row in enumerate(self.data):
            if uid == row[2]:
                return i
        return None

    def remove_page_by_uuid(self, uid: object) -> bool:
        """Remove a stale page from the list by its id.

        Used to reconcile the page list when a referenced page no longer
        exists in the document (e.g. it was dropped from the current undo
        snapshot), so it is not repeatedly reported as missing. Returns True
        if the page was present and removed.
        """
        i = self.find_page_by_uuid(uid)
        if i is None:
            return False
        logger.info("Removing stale page %s from the page list", uid)
        if self.row_changed_signal is not None:
            self._block_row_changed()
        del self.data[i]
        if self.row_changed_signal is not None:
            self._unblock_row_changed()
        self.renumber()
        return True

    def _find_page_by_ref(self, uid: object) -> int:
        i = self.find_page_by_uuid(uid)
        if i is None:
            logger.error("Requested page %s does not exist.", uid)
            msg = f"Requested page {uid} does not exist."
            raise ValueError(msg)
        return i

    def add_page(
        self, number: int, thumb: object, page_id: int, **kwargs: object
    ) -> int:
        """Add a new page to the document."""
        ref = kwargs.get("insert-after", kwargs.get("replace"))
        i = None
        if ref is not None:
            i = -1 if ref == INSERT_AT_START else self._find_page_by_ref(ref)

        # Block the row-changed signal whilst adding the scan (row).
        if self.row_changed_signal:
            self._block_row_changed()

        # Add to the page list
        if i is None:
            self.data.append([number, thumb, page_id])
            new_index = len(self.data) - 1
            logger.info(
                "Added page id %s at page number %s",
                page_id,
                new_index + 1,
            )

        elif "replace" in kwargs:
            old_id = self.data[i][2]
            self.data[i] = [number, thumb, page_id]
            new_index = i
            logger.info(
                "Replaced page id %s at page number %s with page id %s",
                old_id,
                i + 1,
                page_id,
            )
        else:
            self.data.insert(i + 1, [number, thumb, page_id])
            new_index = i + 1
            logger.info(
                "Inserted %s at page %s",
                page_id,
                new_index + 1,
            )

        # Page numbers are always consecutive 1..n. A pure append whose number
        # already equals its position needs no renumbering; only middle inserts,
        # replaces, and out-of-order appends require the global rewrite.
        self._renumber_after_add(i, number)

        # Block selection_changed_signal
        # to prevent its firing changing pagerange to all
        if self.selection_changed_signal:
            self._block_selection_changed()

        self.get_selection().unselect_all()

        if self.selection_changed_signal:
            self._unblock_selection_changed()

        if self.row_changed_signal:
            self._unblock_row_changed()

        self.select([new_index])
        return new_index

    def _renumber_after_add(self, i: int | None, number: int) -> None:
        """Renumber after adding a page, unless it is an in-order append."""
        if i is not None or number != len(self.data):
            self.renumber()

    def cut_selection(self, **kwargs: object) -> list[list[object]] | None:
        """Cut the selection."""
        data = self.copy_selection()
        self.delete_selection_extra(**kwargs)
        return data

    def copy_selection(self) -> list[list[object]] | None:
        """Copy the selection."""
        selection = self.get_selected_indices()
        logger.debug("copy_selection %s", selection)
        if selection == []:
            return None
        data = [
            [self.data[index][0], self.data[index][1], self.data[index][2]]
            for index in selection
        ]
        logger.info("Copied %s pages", len(data))
        return data

    def paste_selection(self, **kwargs: object) -> None:
        """Paste the selection."""
        # Block row-changed signal so that the list can be updated before the sort
        # takes over.
        if self.row_changed_signal is not None:
            self._block_row_changed()

        data = cast("list[list[object]]", kwargs["data"])
        page_ids = [cast("int", row[2]) for row in data]
        dest = len(self.data)
        if kwargs.get("dest") is not None:
            dest = int(cast("int", kwargs["dest"]))
            if kwargs.get("how") == "after":
                dest += 1
        self._send_clone_pages(
            page_ids,
            dest,
            select_new_pages=bool(kwargs.get("select_new_pages")),
            finished_callback=kwargs.get("finished_callback"),
        )

    def copy_pages_to(self, page_ids: list[int], dest: int) -> None:
        """Copy pages at dest and select the copies, without using the clipboard."""
        if self.row_changed_signal is not None:
            self._block_row_changed()
        self._send_clone_pages(page_ids, dest, select_new_pages=True, action="Copied")

    def _send_clone_pages(
        self,
        page_ids: list[int],
        dest: int,
        *,
        select_new_pages: bool = False,
        finished_callback: object | None = None,
        action: str = "Pasted",
    ) -> None:
        """Clone pages into this document, inserting them at dest."""

        def _data_callback(response: Response) -> None:
            logger.debug("%s _data_callback(%s)", action, response)
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                for offset, row in enumerate(info["new_pages"]):
                    self.data.insert(dest + offset, row)
                self._post_paste_logic(
                    dest,
                    len(page_ids),
                    select_new_pages=select_new_pages,
                    finished_callback=finished_callback,
                    action=action,
                )

        self.thread.send(
            "clone_pages",
            {"page_ids": page_ids, "dest": dest},
            data_callback=_data_callback,
        )

    def _post_paste_logic(
        self,
        dest: int,
        count: int,
        *,
        select_new_pages: bool = False,
        finished_callback: object | None = None,
        action: str = "Pasted",
    ) -> None:
        """Renumber, select and finalise the page list after a clone."""
        # Renumber the newly pasted rows positionally
        self.renumber()

        # Select the new pages
        if select_new_pages:
            selection: list[int | None] = list(range(dest, dest + count))

            self.get_selection().unselect_all()
            self.select(selection)

        if self.row_changed_signal is not None:
            self._unblock_row_changed()

        logger.info("%s %s pages at position %s", action, count, dest)
        if finished_callback is not None:
            cast("Callable[..., object]", finished_callback)()

    def delete_selection(
        self,
        **kwargs: object,
    ) -> None:
        """Delete the selected pages."""
        # A drop during a reorder must not delete the just-moved pages, so
        # deletion is suppressed for the duration of the drag. NOTE: the flag
        # is deliberately NOT cleared here: it is cleared by _on_drag_end once
        # the whole drag is over, because the reorder may still be in flight.
        if getattr(self, "_suppress_delete", False):
            return

        paths = self.get_selected_indices()

        def _data_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                for i in reversed(paths):
                    del self.data[i]
                self.renumber()

            if "finished_callback" in kwargs:
                cast("Callable[..., object]", kwargs["finished_callback"])()

        page_ids = [self.data[i][2] for i in paths]
        send_kwargs = kwargs.copy()
        if "finished_callback" in send_kwargs:
            del send_kwargs["finished_callback"]
        self.thread.send(
            "delete_pages",
            {"page_ids": page_ids},
            data_callback=_data_callback,
            **send_kwargs,
        )

    def delete_all_pages(self, **kwargs: object) -> None:
        """Delete all pages."""

        def _data_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                # Block slist signals whilst updating
                self._block_row_changed()
                self._block_selection_changed()
                self._block_signals = True
                self.data = []
                self._block_signals = False

                # Unblock slist signals now finished
                self._unblock_selection_changed()
                self._unblock_row_changed()

                self.renumber()

            if "finished_callback" in kwargs:
                cast("Callable[..., object]", kwargs["finished_callback"])()

        page_ids = [row[2] for row in self.data]
        send_kwargs = kwargs.copy()
        if "finished_callback" in send_kwargs:
            del send_kwargs["finished_callback"]
        self.thread.send(
            "delete_pages",
            {"page_ids": page_ids},
            data_callback=_data_callback,
            **send_kwargs,
        )

    def _reorder_data(
        self, page_ids: list[int], new_pages: list[tuple[int, object, int]]
    ) -> None:
        """Reorder self.data to match the worker's new ordering after a drag."""
        if self.row_changed_signal is not None:
            self._block_row_changed()

        rows = [list(row) for row in self.data]
        moved = {row[2]: row for row in rows if row[2] in page_ids}
        self.data = [row for row in rows if row[2] not in moved]
        for pos, _thumb, pid in new_pages:
            self.data.insert(pos, moved[pid])

        # Page numbers are always consecutive 1..n
        self.renumber()

        if self.row_changed_signal is not None:
            self._unblock_row_changed()

        self.get_selection().unselect_all()
        self.select([i for i, row in enumerate(self.data) if row[2] in moved])

    def reorder_pages(self, page_ids: list[int], dest: int) -> None:
        """Reorder the given pages to the given position by drag-and-drop."""

        def _data_callback(response: Response) -> None:
            info = response.info
            if isinstance(info, dict) and "type" in info and info["type"] == "page":
                self._reorder_data(page_ids, info["new_pages"])

        # A drop during a reorder must not delete the just-moved pages, so
        # deletion is suppressed for the duration of the drag. NOTE: the flag
        # is deliberately NOT cleared here, in _data_callback or in
        # delete_selection: the worker reorder response (which updates self.data)
        # can be delivered on the main thread before the drag has fully ended.
        # Clearing the flag on any of those paths would let a stray deletion
        # remove the just-moved page from the database while self.data still
        # holds it, making a subsequent save fail with "Page id ... not found".
        # Instead delete_selection just returns (leaving the flag set) for the
        # duration of the drag, and _on_drag_end clears it once the drag is over.
        self._suppress_delete = True
        self.thread.send(
            "reorder_pages",
            {"page_ids": page_ids, "dest": dest},
            data_callback=_data_callback,
        )

    def _on_drag_prepare(
        self, _source: Gtk.DragSource, x: float, y: float
    ) -> Gdk.ContentProvider | None:
        """Start an internal row drag from the row under the pointer."""
        self._drag_rows = None
        row = self.get_row_at(x, y)
        if row is None:
            return None
        selected = self.get_selected_indices()
        self._drag_rows = selected if row in selected else [row]
        self._internal_drag = True
        return Gdk.ContentProvider.new_for_value(_RowDrag())

    def _on_drag_begin(self, source: Gtk.DragSource, _drag: Gdk.Drag) -> None:
        """Show the dragged page's thumbnail instead of the payload text."""
        rows = self._drag_rows or []
        pixbuf = self.data[rows[0]][1] if rows else None
        if isinstance(pixbuf, GdkPixbuf.Pixbuf):
            icon = Gdk.Texture.new_for_pixbuf(pixbuf)
        else:
            # 1x1 transparent RGBA fallback: the payload string must never be
            # rendered as GTK's default drag label.
            icon = Gdk.MemoryTexture.new(
                1,
                1,
                Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED,
                GLib.Bytes.new(b"\0\0\0\0"),
                4,
            )
        source.set_icon(icon, 0, 0)

    def _on_rows_accept(self, _target: Gtk.DropTarget, _drop: Gdk.Drop) -> bool:
        """Accept only our own row drags, not external text drops."""
        return bool(self._internal_drag)

    def _on_rows_leave(self, _target: Gtk.DropTarget) -> None:
        """Hide the insertion line when the pointer leaves the list."""
        self.clear_drop_indicator()

    def _control_held(self, target: Gtk.DropTarget) -> bool:
        """Return whether Control is held for the drop in progress."""
        # Drag-and-drop events carry no modifier state, so
        # Gtk.EventController.get_current_event_state() returns 0 here. Ask the
        # keyboard device for the live state instead.
        drop = target.get_current_drop()
        if drop is None:
            return False
        device = drop.get_device()
        if device is None:
            return False
        seat = device.get_seat()
        if seat is None:
            return False
        keyboard = seat.get_keyboard()
        if keyboard is None:
            return False
        return bool(keyboard.get_modifier_state() & Gdk.ModifierType.CONTROL_MASK)

    def _on_drop_rows(
        self, target: Gtk.DropTarget, _value: _RowDrag, x: float, y: float
    ) -> bool:
        """Copy or reorder the dragged pages at the drop position."""
        self.clear_drop_indicator()
        rows = self._drag_rows or []
        if not rows:
            return False

        dest = len(self.data)
        drop = self.get_drop_index(x, y)
        if drop is not None:
            position, after = drop
            dest = position + (1 if after else 0)

        page_ids = [cast("int", self.data[i][2]) for i in rows]
        if self._control_held(target):
            self.copy_pages_to(page_ids, dest)
        else:
            # get_drop_index yields an index in the current list, but the
            # worker inserts into the list with the moved pages removed.
            dest -= sum(1 for i in rows if i < dest)
            self.reorder_pages(page_ids, dest)
        return True

    def _on_drop_files(
        self, _target: Gtk.DropTarget, value: Gdk.FileList, _x: float, _y: float
    ) -> bool:
        """Import the files that were dropped onto the thumbnail list."""
        paths = [gio_file.get_uri() for gio_file in value.get_files()]
        self.import_files(paths=paths)
        return True

    def _on_drag_end(
        self, _source: Gtk.DragSource, _drag: Gdk.Drag, _delete_data: object
    ) -> None:
        """Clear the drag state and any leftover reorder suppression.

        The signal passes whether the drop was a move (delete_data), which is
        ignored: reordering never deletes the dragged pages.
        """
        self._internal_drag = False
        self._drag_rows = None
        self._suppress_delete = False
        self.clear_drop_indicator()

    def delete_selection_extra(self, **kwargs: object) -> None:
        """Delete the current selection."""
        page = self.get_selected_indices()
        npages = len(page)
        ids = (str(self.data[x][2]) for x in page)
        logger.info("Deleting page ids %s", " ".join(ids))
        if self.selection_changed_signal is not None:
            self._block_selection_changed()

        def _after_delete() -> None:
            # Select nearest page to last current page
            if self.data:
                old_selection = page[0]

                # Select just the first one
                new_sel = [page[0]]
                new_sel[0] = min(new_sel[0], len(self.data) - 1)

                self.select(new_sel)

                # If the index hasn't changed, the signal won't have emitted, so do it
                # manually. Even if the index has changed, if it has the focus, the
                # signal is still not fired (is this a bug in gtk+-3?), so do it here.
                if old_selection == new_sel[0] or self.has_focus():
                    self.get_selection().emit("selection-changed", 0, 0)

            # No pages left, and having blocked the selection_changed_signal,
            # we've got to clear the image
            else:
                self.get_selection().emit("selection-changed", 0, 0)

            logger.info("Deleted %s pages", npages)

            if "finished_callback" in kwargs:
                cast("Callable[..., object]", kwargs["finished_callback"])()

        self.delete_selection(finished_callback=_after_delete)

        if self.selection_changed_signal is not None:
            self._unblock_selection_changed()

    def save_session(self, filename: str) -> None:
        """Write the session db to a file."""
        self.thread.save_as(filename)
        self.thread.mark_all_pages_saved()
        logger.info("Saved document as %s", filename)

    def _remove_temp_session_db(self) -> None:
        """Remove the temporary scratch database and its sidecars."""
        base = str(self.dir) + ".sdb"
        for suffix in ("", "-wal", "-shm"):
            pathlib.Path(base + suffix).unlink(missing_ok=True)

    def _consume_snapshot(self, snapshot: str) -> None:
        """Remove a snapshot after its data has been restored."""
        try:
            remove_session_snapshot(snapshot)
        except OSError:
            logger.exception("Unable to remove consumed session snapshot %s", snapshot)

    @staticmethod
    def _finish_session_open(finished_callback: object) -> None:
        """Signal completion to an import flow that opened this session."""
        if finished_callback:
            cast("Callable[[Response | None], None]", finished_callback)(None)

    def open_session(self, **kwargs: object) -> None:
        """Open session file."""
        if "db" not in kwargs:
            if kwargs["error_callback"]:
                cast("Callable[..., object]", kwargs["error_callback"])(
                    None, "Open file", "Error: session file not defined"
                )
            return

        db = pathlib.Path(cast("str", kwargs["db"]))
        if not db.is_file():
            if kwargs["error_callback"]:
                cast("Callable[..., object]", kwargs["error_callback"])(
                    None, "Open file", f"Error: Unable to read {db}"
                )
            return

        self.thread.close()
        self._remove_temp_session_db()

        # Block the row-changed signal for the entire async sequence
        if self.row_changed_signal is not None:
            self._block_row_changed()

        error_callback = kwargs.get("error_callback")
        finished_callback = kwargs.get("finished_callback")

        def on_open(_response: Response) -> None:
            self.thread.send(
                "page_number_table",
                finished_callback=on_table,
                error_callback=on_error,
            )

        def on_table(response: Response) -> None:
            self._unblock_row_changed()
            self.data = response.info
            self.renumber()
            logger.info("Opened document %s", db)
            logger.info("Found %i pages", len(self.data))
            self.select(0)
            self._finish_session_open(finished_callback)

        def on_error(response: Response) -> None:
            self._unblock_row_changed()
            if error_callback:
                cast("Callable[..., object]", error_callback)(
                    None, "Open file", response.status
                )

        self.thread.send(
            "open",
            db,
            finished_callback=on_open,
            error_callback=on_error,
        )

    def restore_session(self, **kwargs: object) -> None:
        """Restore a crashed snapshot into the temporary session."""
        if "db" not in kwargs:
            if kwargs["error_callback"]:
                cast("Callable[..., object]", kwargs["error_callback"])(
                    None, "Restore file", "Error: session file not defined"
                )
            return

        db = pathlib.Path(cast("str", kwargs["db"]))
        if not db.is_file():
            if kwargs["error_callback"]:
                cast("Callable[..., object]", kwargs["error_callback"])(
                    None, "Restore file", f"Error: Unable to read {db}"
                )
            return

        if self.row_changed_signal is not None:
            self._block_row_changed()

        error_callback = kwargs.get("error_callback")
        finished_callback = kwargs.get("finished_callback")

        def on_restore(_response: Response) -> None:
            self.thread.send(
                "page_number_table",
                finished_callback=on_table,
                error_callback=on_error,
            )

        def on_table(response: Response) -> None:
            self._unblock_row_changed()
            self.data = response.info
            self.renumber()
            logger.info("Restored document %s", db)
            logger.info("Found %i pages", len(self.data))
            self.select(0)
            self._consume_snapshot(str(db))
            self._finish_session_open(finished_callback)

        def on_error(response: Response) -> None:
            self._unblock_row_changed()
            if error_callback:
                cast("Callable[..., object]", error_callback)(
                    None, "Restore file", response.status
                )

        self.thread.send(
            "restore_snapshot",
            str(db),
            finished_callback=on_restore,
            error_callback=on_error,
        )

    def _unblock_row_changed(self) -> None:
        """Re-enable the row-changed signal if it was blocked."""
        if self.row_changed_signal is not None:
            GObject.signal_handler_unblock(self.get_model(), self.row_changed_signal)

    def renumber(self) -> None:
        """Renumber pages so that page numbers are consecutive 1..n."""
        if self.row_changed_signal is not None:
            self._block_row_changed()

        for i, row in enumerate(self.data):
            row[0] = i + 1

        if self.row_changed_signal is not None:
            self._unblock_row_changed()

    def get_page_index(
        self, page_range: str, error_callback: Callable[..., object]
    ) -> list[int]:
        """Return array index of pages depending on which radiobutton is active."""
        index = []
        if page_range == "all":
            if self.data:
                return list(range(len(self.data)))
            error_callback(None, "Get page", _("No pages to process"))
        elif page_range == "selected":
            index = self.get_selected_indices()
            if len(index) == 0:
                error_callback(None, "Get page", _("No pages selected"))
        return index

    def get_page_text_layers(
        self,
        page_range: str,
        finished_callback: Callable[[list[str | None]], None],
        error_callback: Callable[..., object],
    ) -> None:
        """Return the current page range's text layers in page order."""
        page_indices = self.get_page_index(page_range, error_callback)
        if not page_indices:
            return
        page_ids = [self.data[index][2] for index in page_indices]

        def _finished(response: Response) -> None:
            finished_callback(cast("list[str | None]", response.info))

        self.thread.send(
            "get_text_layers",
            {"page_ids": page_ids},
            finished_callback=_finished,
            error_callback=error_callback,
        )

    def _note_callbacks(self, kwargs: dict[str, object], process: str) -> None:
        """Create the mark_saved callback if necessary."""
        # File in which to store the process ID so that it can be killed if necessary
        kwargs["pidfile"] = self.create_pidfile(kwargs, process)
        kwargs["dir"] = self.dir


def _save_method_generator(method_name: str) -> Callable[..., None]:
    def _generic_method(
        self: BaseDocument, _method_name: str, **kwargs: object
    ) -> None:
        kwargs["mark_saved"] = True
        self._note_callbacks(kwargs, _method_name)
        method = getattr(self.thread, _method_name)
        method(**kwargs)

    return lambda self, **kwargs: _generic_method(self, method_name, **kwargs)


def _modify_method_generator(method_name: str) -> Callable[..., None]:
    def _generic_method(
        self: BaseDocument, _method_name: str, **kwargs: object
    ) -> None:
        kwargs.pop("data_callback", None)
        self._note_callbacks(kwargs, _method_name)
        data_callback = partial(self.data_callback, options=dict(kwargs))
        method = getattr(self.thread, _method_name)
        method(data_callback=data_callback, **kwargs)

    return lambda self, **kwargs: _generic_method(self, method_name, **kwargs)


for method_name_ in [
    "save_pdf",
    "save_djvu",
    "save_tiff",
    "save_image",
    "save_text",
    "save_hocr",
]:
    setattr(BaseDocument, method_name_, _save_method_generator(method_name_))


for method_name_ in [
    "rotate",
    "analyse",
    "threshold",
    "reduce_colours",
    "brightness_contrast",
    "negate",
    "unsharp",
    "crop",
    "tesseract",
    "import_hocr",
    "user_defined",
]:
    setattr(BaseDocument, method_name_, _modify_method_generator(method_name_))
