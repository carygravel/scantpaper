"""subclass basethread for SANE."""

from __future__ import annotations

import gc
import logging
import math
import threading
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import sane
from gi.repository import GLib
from typing_extensions import override

from scantpaper.basethread import (
    BaseThread,
    CancelledError,
    Request,
    Response,
    ResponseType,
)
from scantpaper.frontend import enums

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable

logger = logging.getLogger(__name__)

_CANCELLED_MSG = "Scan cancelled"

# Global flag to track if sane.init() has been called
# Using a list so we can modify it from within functions
_sane_initialized = [False]


def _set_default_callbacks(kwargs: dict[str, object]) -> None:
    for callback in [
        "started_callback",
        "running_callback",
        "error_callback",
        "new_page_callback",
        "finished_callback",
    ]:
        if callback not in kwargs:
            kwargs[callback] = None


class SaneThread(BaseThread):
    """subclass basethread for SANE."""

    device_handle = None
    device_name = None
    num_pages_scanned = 0
    num_pages = 0
    scan_page_progress = 0.0
    scan_page_total_lines = None
    _scan_progress_cb = None
    _scan_active = False
    _scan_phase: str | None = None
    _cancel_requested = False
    _batch_id = 0
    _active_batch_id: int | None = None
    _batch_cancelled = False
    _retire_requested = False
    _batch_scan_delay = 0
    _delay_timeout_id: int | None = None
    _delay_batch_id: int | None = None
    _delay_finished_callback: Callable[[Response], object] | None = None
    _delay_last_response: Response | None = None

    @override
    def handler_wrapper(
        self, request: Request, handler: Callable[[Request], object]
    ) -> bool:
        """Override the handler wrapper logic to deal with SANE_STATUS_NO_DOCS."""
        try:
            request.finished(handler(request))
            if request.process in ("quit", "retire"):
                return False
        except CancelledError:
            logger.info("Interrupted running process '%s'", request.process)
            request.cancelled()
        except Exception as err:
            # BLE001 — the handler is a do_<process> SANE method that may
            # raise arbitrary Python/SANE C-level errors, so no narrower
            # set is catchable; the error is wrapped and routed to the
            # caller via request.error()/request.finished() below.
            if (
                request.process == "scan_page"
                and str(err) == "Document feeder out of documents"
            ):
                # An empty feeder is the normal end of a batch, not a
                # failure, so record it as a lifecycle event rather than an
                # error with a traceback.
                logger.info("Document feeder is empty; ending scan batch: %s", err)
                request.finished(None, str(err))
            else:
                logger.exception(
                    "Error running process '%s'",
                    request.process,
                )
                if request.process == "scan_page" and self._cancel_requested:
                    request.cancelled()
                else:
                    request.error(None, str(err))
                    if request.process == "scan_page":
                        self._active_batch_id = None
                        if self.device_handle is not None:
                            self._end_batch()
        return True

    def _close_sane_session(self) -> None:
        """Close the device and release SANE on the worker thread."""
        # Close the device handle properly before setting to None
        if self.device_handle is not None:
            try:
                self.device_handle.close()
            except Exception as e:  # noqa: BLE001
                # BLE001 — device_handle.close() maps to SANE C bindings that
                # can raise arbitrary errors during teardown; any failure here
                # is best-effort cleanup, so we catch broadly and log.
                logger.debug("Ignoring error closing device handle: %s", e)
            self.device_handle = None

        # Force garbage collection to ensure all device handles are freed
        # This prevents segfaults when calling sane.exit()
        gc.collect()

        # Now it's safe to call sane.exit() since all handles are cleaned up
        if _sane_initialized[0]:
            try:
                sane.exit()
            except Exception as e:  # noqa: BLE001
                # BLE001 — sane.exit() maps to SANE C bindings that can raise
                # arbitrary errors during teardown; any failure here is
                # best-effort cleanup, so we catch broadly and log.
                logger.debug("Ignoring error during sane.exit(): %s", e)
            _sane_initialized[0] = False

    @override
    def do_quit(self, _request: Request) -> None:
        """Exit."""
        self._clear_pending_delay()
        self._close_sane_session()

    def do_retire(self, _request: Request) -> None:
        """Release the device after an abandoned batch and stop the worker."""
        self._clear_pending_delay()
        self._close_sane_session()

    @classmethod
    def do_get_devices(cls, _request: Request) -> list[SimpleNamespace]:
        """Get devices."""
        return [
            SimpleNamespace(name=x[0], vendor=x[1], model=x[2], label=x[3])
            for x in sane.get_devices()
        ]

    def do_open_device(self, request: Request) -> None:
        """Open device."""
        device_name = request.args[0]
        # close the handle if it is open
        if self.device_handle is not None:
            self.device_handle.close()
            self.device_handle = None

        # Ensure SANE is initialized globally (only call once across all threads)
        if not _sane_initialized[0]:
            sane.init()
            _sane_initialized[0] = True

        self.device_handle = sane.open(device_name)
        self.device_name = device_name
        request.data(f"opened device '{self.device_name}'")

    def do_get_option(self, request: Request) -> object:
        """Get options."""
        name = request.args[0]
        return getattr(self.device_handle, name.replace("-", "_"))

    def do_get_options(self, _request: Request) -> list[object]:
        """Get options."""
        return cast("list[object]", self.device_handle.get_options())

    def do_get_option_blocking(self, request: Request) -> None:
        """Read a single option value in the worker and signal the caller."""
        name, holder, event = request.args
        try:
            holder.append(getattr(self.device_handle, name.replace("-", "_")))
        except Exception as err:  # noqa: BLE001
            # BLE001 — reading a SANE device attribute can raise arbitrary
            # Python/SANE C-level errors, so no narrower set is catchable;
            # the worker must not die, and the error is wrapped and returned
            # to the caller via holder below.
            holder.append(err)
        finally:
            event.set()

    def do_set_option(self, request: Request) -> int | None:
        """Reimplement sane.__setattr__() to return INFO until it does so natively."""
        key, value = request.args
        key = key.replace("-", "_")
        dic = self.device_handle.__dict__
        if key in ("dev", "optlist", "area", "sane_signature", "scanner_model"):
            raise AttributeError("Read-only attribute: " + key)

        if key not in self.device_handle.opt:
            dic[key] = value
            return 0

        opt = dic["opt"][key]
        if opt.type == enums.TYPE_GROUP:
            raise AttributeError("Groups don't have values: " + key)
        if not enums.OPTION_IS_ACTIVE(opt.cap):
            raise AttributeError("Inactive option: " + key)
        if not enums.OPTION_IS_SETTABLE(opt.cap):
            raise AttributeError("Option can't be set by software: " + key)
        if isinstance(value, int) and opt.type == enums.TYPE_FIXED:
            # avoid annoying errors from backend if int is given instead float:
            value = float(value)
        info = dic["dev"].set_option(opt.index, value)

        # binary AND to find if we have to reload options:
        if info & enums.INFO_RELOAD_OPTIONS:
            reload_options = getattr(
                self.device_handle, "__load_option_dict", None
            ) or getattr(self.device_handle, "_SaneDev__load_option_dict", None)
            if reload_options is not None:
                reload_options()

        logger.info(
            f"sane_set_option {opt.index} ({opt.name})"
            + ("" if opt.type == enums.TYPE_BUTTON else f" to {value}")
            + " returned info "
            + f"{info} ({decode_info(info)})"
            if info is not None
            else None
        )

        return cast("int | None", (info))

    def do_scan_page(self, request: Request) -> object:
        """Scan page."""
        if self.device_handle is None:
            msg = "must open device before starting scan"
            raise ValueError(msg)
        if self._cancel_requested:
            raise CancelledError(_CANCELLED_MSG)
        cancel_between_pages = request.args[0] if request.args else False
        self.scan_page_progress = 0.0
        self._scan_phase = "setup"
        try:
            logger.debug("calling sane_start() on device %s", self.device_name)
            self.device_handle.start()
            logger.debug("sane_start() returned successfully")
            if self._cancel_requested:
                raise CancelledError(_CANCELLED_MSG)
            params = self.device_handle.get_parameters()
            logger.debug("sane_get_parameters(): %s", params)
            if self._cancel_requested:
                raise CancelledError(_CANCELLED_MSG)
            _, _, (_, lines), _, _ = params
            self.scan_page_total_lines = lines if lines > 0 else None

            def _progress_cb(current_line: int, total_lines: int) -> None:
                if total_lines > 0:
                    self.scan_page_progress = min(1.0, current_line / total_lines)

            self._scan_progress_cb = _progress_cb
            self._scan_phase = "transfer"
            self._scan_active = True
            try:
                return self.device_handle.snap(
                    no_cancel=not cancel_between_pages,
                    progress=self._scan_progress_cb,
                )
            finally:
                self._scan_active = False
        finally:
            self._scan_phase = None

    def do_cancel(self, _request: Request) -> None:
        """Cancel."""
        if self.device_handle is not None:
            self.device_handle.cancel()

    def do_close_device(self, request: Request) -> None:
        """Close device."""
        if self.device_handle is None:
            request.data("Ignoring close_device() call - no device open.")
        else:
            self.device_handle.close()
            self.device_handle = None
            request.data(f"closing device '{self.device_name}'")
            self.device_name = None

    def get_devices(self, **kwargs: object) -> uuid.UUID:
        """Get devices."""
        return self.send("get_devices", **kwargs)

    def open_device(self, device_name: str, **kwargs: object) -> uuid.UUID:
        """Open device."""
        return self.send("open_device", device_name, **kwargs)

    def get_options(self, **kwargs: object) -> uuid.UUID:
        """Get options."""
        return self.send("get_options", **kwargs)

    def get_option(self, name: str, **kwargs: object) -> uuid.UUID:
        """Get option."""
        return self.send("get_option", name, **kwargs)

    def set_option(self, name: str, value: object, **kwargs: object) -> uuid.UUID:
        """Set option."""
        return self.send("set_option", name, value, **kwargs)

    def get_option_value(self, name: str, timeout: int = 10) -> object:
        """Fetch a single option value synchronously via the worker thread."""
        holder = []
        event = threading.Event()
        self.send("get_option_blocking", name, holder, event)
        if not event.wait(timeout):
            msg = f"Timed out reading option '{name}'"
            raise TimeoutError(msg)
        result = holder[0]
        if isinstance(result, Exception):
            raise result
        return result

    def scan_page(
        self,
        *,
        cancel_between_pages: bool = False,
        batch_id: int | None = None,
        **kwargs: object,
    ) -> uuid.UUID:
        """Scan page."""
        return self.send(
            "scan_page",
            cancel_between_pages,
            batch_id=batch_id,
            **kwargs,
        )

    def _clear_pending_delay(self) -> bool:
        """Remove any pending inter-page delay timer and clear its state."""
        timeout_id = self._delay_timeout_id
        self._delay_timeout_id = None
        self._delay_batch_id = None
        self._delay_finished_callback = None
        self._delay_last_response = None
        if timeout_id is not None:
            GLib.source_remove(timeout_id)
            return True
        return False

    def _schedule_delayed_page(
        self,
        *,
        batch_id: int,
        delay: int,
        continuation: Callable[[], object],
        finished_callback: Callable[[Response], object] | None,
        last_response: Response,
    ) -> None:
        """Schedule the next automatic page after the configured delay."""
        self._clear_pending_delay()
        self._delay_batch_id = batch_id
        self._delay_finished_callback = finished_callback
        self._delay_last_response = last_response

        def timeout_callback() -> bool:
            if self._delay_batch_id != batch_id:
                return False
            self._delay_timeout_id = None
            self._delay_batch_id = None
            self._delay_finished_callback = None
            self._delay_last_response = None
            if batch_id != self._active_batch_id or self._batch_cancelled:
                return False
            continuation()
            return False

        self._delay_timeout_id = GLib.timeout_add(delay * 1000, timeout_callback)

    def _queue_next_page(
        self,
        *,
        batch_id: int,
        cancel_between_pages: bool,
        waiting_callback: Callable[[int], object] | None,
        callbacks: dict[str, object],
    ) -> None:
        """Queue the next automatic page of the active batch."""
        self.scan_page(
            cancel_between_pages=cancel_between_pages,
            batch_id=batch_id,
            started_callback=callbacks["started_callback"],
            running_callback=callbacks["running_callback"],
            error_callback=callbacks["error_callback"],
            finished_callback=lambda response: self._scan_pages_finished_callback(
                response,
                batch_id=batch_id,
                cancel_between_pages=cancel_between_pages,
                waiting_callback=waiting_callback,
                running_callback=callbacks["running_callback"],
                finished_callback=callbacks["finished_callback"],
                error_callback=callbacks["error_callback"],
                new_page_callback=callbacks["new_page_callback"],
            ),
            cancelled_callback=lambda response: self._scan_pages_cancelled_callback(
                response,
                batch_id=batch_id,
                finished_callback=callbacks["finished_callback"],
            ),
        )

    def _continue_scan_batch(
        self,
        response: Response,
        *,
        batch_id: int,
        cancel_between_pages: bool,
        callbacks: dict[str, object],
    ) -> None:
        """Queue the next automatic page, waiting first when a delay is set."""
        waiting_callback = cast(
            "Callable[[int], object] | None", callbacks.get("waiting_callback")
        )
        if self._batch_scan_delay <= 0:
            self._queue_next_page(
                batch_id=batch_id,
                cancel_between_pages=cancel_between_pages,
                waiting_callback=waiting_callback,
                callbacks=callbacks,
            )
            return

        def continuation() -> None:
            self._queue_next_page(
                batch_id=batch_id,
                cancel_between_pages=cancel_between_pages,
                waiting_callback=waiting_callback,
                callbacks=callbacks,
            )

        if waiting_callback is not None:
            waiting_callback(self._batch_scan_delay)
        self._schedule_delayed_page(
            batch_id=batch_id,
            delay=self._batch_scan_delay,
            continuation=continuation,
            finished_callback=cast(
                "Callable[[Response], object] | None",
                callbacks["finished_callback"],
            ),
            last_response=response,
        )

    def _scan_pages_finished_callback(
        self, response: Response, **kwargs: object
    ) -> None:
        _set_default_callbacks(kwargs)
        batch_id = cast("int | None", kwargs.get("batch_id"))
        if batch_id is None or batch_id != self._active_batch_id:
            return
        cancel_between_pages = cast("bool", kwargs.get("cancel_between_pages", False))
        if response.info is not None:
            self.num_pages_scanned += 1
            if kwargs["new_page_callback"] is not None:
                cast("Callable[..., object]", kwargs["new_page_callback"])(
                    response.info
                )
        if self._batch_cancelled:
            self._active_batch_id = None
            if kwargs["finished_callback"] is not None:
                cast("Callable[..., object]", kwargs["finished_callback"])(response)
            return
        if response.status == "Document feeder out of documents" or (
            self.num_pages != 0
            and self.num_pages_scanned >= cast("int", self.num_pages)
        ):
            self._end_batch()
            self._active_batch_id = None
            if kwargs["finished_callback"] is not None:
                cast("Callable[..., object]", kwargs["finished_callback"])(response)
            return
        self._continue_scan_batch(
            response,
            batch_id=batch_id,
            cancel_between_pages=cancel_between_pages,
            callbacks=kwargs,
        )

    def _scan_pages_cancelled_callback(
        self, response: Response, **kwargs: object
    ) -> None:
        """Handle a page transfer interrupted by a cancel: terminate the session cleanly."""
        _set_default_callbacks(kwargs)
        batch_id = cast("int | None", kwargs.get("batch_id"))
        if batch_id != self._active_batch_id:
            return
        self._active_batch_id = None
        # the queued "cancel" request terminates the device session via do_cancel;
        # the partial page was never handed to new_page_callback
        if kwargs["finished_callback"] is not None:
            cast("Callable[..., object]", kwargs["finished_callback"])(response)

    def scan_pages(
        self,
        *,
        cancel_between_pages: bool = False,
        flatbed_scan_delay: int = 0,
        waiting_callback: Callable[[int], object] | None = None,
        **kwargs: object,
    ) -> uuid.UUID:
        """Scan pages."""
        self._clear_pending_delay()
        self.num_pages_scanned = 0
        self.num_pages = cast("int", kwargs["num_pages"])
        self._batch_id += 1
        batch_id = self._batch_id
        self._active_batch_id = batch_id
        self._batch_cancelled = False
        self._cancel_requested = False
        self._batch_scan_delay = flatbed_scan_delay
        _set_default_callbacks(kwargs)
        return self.scan_page(
            cancel_between_pages=cancel_between_pages,
            batch_id=batch_id,
            started_callback=kwargs["started_callback"],
            running_callback=kwargs["running_callback"],
            error_callback=kwargs["error_callback"],
            finished_callback=lambda response: self._scan_pages_finished_callback(
                response,
                batch_id=batch_id,
                cancel_between_pages=cancel_between_pages,
                waiting_callback=waiting_callback,
                running_callback=kwargs["running_callback"],
                finished_callback=kwargs["finished_callback"],
                error_callback=kwargs["error_callback"],
                new_page_callback=kwargs["new_page_callback"],
            ),
            cancelled_callback=lambda response: self._scan_pages_cancelled_callback(
                response,
                batch_id=batch_id,
                finished_callback=kwargs["finished_callback"],
            ),
        )

    def close_device(self, **kwargs: object) -> uuid.UUID:
        """Close device."""
        return self.send("close_device", **kwargs)

    @override
    def quit(self, **kwargs: object) -> uuid.UUID:
        """Quit."""
        return self.send("quit", **kwargs)

    def _request_device_cancel(self, **kwargs: object) -> uuid.UUID | None:
        """Drop queued work and terminate the device session."""
        if self._retire_requested:
            # The worker is already scheduled to retire once its in-flight
            # call returns; do not drain that request or queue more work.
            return None

        # drop queued requests, notifying their requesters
        self.drain_cancelled_requests()

        # Mark the transfer as deliberately cancelled before anything else:
        # whatever the backend reports for the interrupted page (a cancelled
        # status, or an error like "Invalid argument" on backends whose
        # sane_cancel is not safe to call from another thread), the failure
        # is classified as CANCELLED by handler_wrapper and never surfaced
        # as an error to the user.
        self._cancel_requested = True

        # Queue the cancel request first, so that the serialized do_cancel
        # runs even if the best-effort direct call below raises.
        request = self.send("cancel", **kwargs)

        # During an active transfer, cancel the device directly from this
        # thread: SANE allows sane_cancel to be called from a thread other
        # than the one blocked in a transfer, and this is what unblocks the
        # worker's snap() call so that an in-flight page is interrupted.
        # Some backends raise on a cross-thread cancel racing a read, so this
        # call is best-effort; the queued cancel request already guarantees
        # the session is torn down by the worker.
        if self._scan_phase == "transfer" and self.device_handle is not None:
            try:
                self.device_handle.cancel()
            except Exception:
                logger.exception("Error cancelling device")
        return request

    def cancel(self, **kwargs: object) -> uuid.UUID | None:
        """Cancel the current batch and terminate the device session."""
        self._batch_cancelled = True
        if self._delay_timeout_id is not None:
            finished_callback = self._delay_finished_callback
            last_response = self._delay_last_response
            self._clear_pending_delay()
            self._active_batch_id = None
            request = self._request_device_cancel(**kwargs)
            if finished_callback is not None and last_response is not None:
                finished_callback(
                    last_response._replace(
                        type=ResponseType.CANCELLED, info=None, status=None
                    )
                )
            return request
        return self._request_device_cancel(**kwargs)

    def _end_batch(self, **kwargs: object) -> uuid.UUID | None:
        """Terminate the device session at the natural end of a batch."""
        self._clear_pending_delay()
        return self._request_device_cancel(**kwargs)

    def has_active_batch(self) -> bool:
        """Return whether a scan batch is still awaiting a terminal response."""
        return self._active_batch_id is not None

    def abandon_batch(
        self, retired_callback: Callable[[Response], object] | None = None
    ) -> None:
        """Retire a worker whose batch did not stop after a cancel."""
        self._batch_cancelled = True
        self._active_batch_id = None
        self._cancel_requested = True
        self._clear_pending_delay()
        if self._retire_requested:
            return
        self._retire_requested = True

        # The worker is blocked in the backend; drop the callbacks for the
        # abandoned page so a late response cannot import or re-queue it.
        for uid, callbacks in list(self.callbacks.items()):
            request = callbacks.get("request")
            if request is not None and request.process == "scan_page":
                del self.callbacks[uid]

        # The retire request runs on the worker thread once the in-flight
        # SANE call returns, so the session is closed by its owner instead of
        # concurrently from another thread.
        self.send("retire", finished_callback=retired_callback)


def decode_info(info: int) -> str:
    """Decode the info binary mask for logs that are easier to read."""
    if info == 0:
        return "none"
    opts = ["INEXACT", "RELOAD_OPTIONS", "RELOAD_PARAMS"]
    this = []

    # number of binary digits required
    num = math.log2(info)
    num = int(num) + (1 if num > int(num) else 0)

    i = len(opts)
    while num > i:
        if info >= 2 ** (num - 1):
            this.append("?")
            info -= cast("int", 2 ** (num - 1))
        num -= 1

    while num > -1:
        if info >= 2**num:
            this.append(opts[num])
            info -= cast("int", 2**num)
        num -= 1

    return " + ".join(this)
