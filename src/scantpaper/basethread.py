"""A thread backed by internal queues for simple messaging."""

from __future__ import annotations

import contextlib
import logging
import os
import queue
import threading
import uuid
import weakref
from enum import Enum
from typing import TYPE_CHECKING, ClassVar, NamedTuple, cast

from gi.repository import GLib
from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

_RUNNING_TICK_MS = 200


class CancelledError(RuntimeError):
    """Raised when a job is interrupted by a cancel request."""


class Response(NamedTuple):
    """Communication tuple sent from a background thread to the main thread."""

    type: ResponseType
    request: Request
    info: object
    status: str | None
    num_completed_jobs: int | None
    total_jobs: int | None
    pending: object


ResponseTypes = ["QUEUED", "STARTED", "FINISHED", "CANCELLED", "ERROR", "DATA"]
ResponseType = Enum("ResponseType", ResponseTypes)

CALLBACKS = ["queued", "started", "running", "data", "finished", "cancelled", "error"]


class Request:
    """Attributes and methods around requests."""

    def __init__(
        self,
        process_name: str,
        process_args: tuple[object, ...],
        return_queue: queue.Queue[object] | None,
        *args: object,
        notify_cb: Callable[[], None] | None = None,
        **kwargs: object,
    ) -> None:
        """Initialise a request with a name, args, and return queue."""
        super().__init__(*args, **kwargs)
        self.process = process_name
        self.uuid = uuid.uuid1()
        self.args = process_args
        self.return_queue = return_queue
        self._notify_cb = notify_cb

    def put(
        self,
        info: object | None,
        rtype: ResponseType = ResponseType.FINISHED,
        status: str | None = None,
    ) -> None:
        """Put a response on the return queue."""
        if self.return_queue is not None:
            self.return_queue.put(
                Response(
                    type=rtype,
                    request=self,
                    info=info,
                    status=status,
                    num_completed_jobs=None,
                    total_jobs=None,
                    pending=None,
                )
            )
        if self._notify_cb is not None:
            self._notify_cb()

    def queued(self, info: object | None = None, status: str | None = None) -> None:
        """Queued notification."""
        self.put(info, ResponseType.QUEUED, status)

    def started(self, info: object | None = None, status: str | None = None) -> None:
        """Send a started notification."""
        self.put(info, ResponseType.STARTED, status)

    def finished(self, info: object | None = None, status: str | None = None) -> None:
        """Finished notification."""
        self.put(info, ResponseType.FINISHED, status)

    def error(self, info: object | None = None, status: str | None = None) -> None:
        """Error notification."""
        self.put(info, ResponseType.ERROR, status)

    def cancelled(self, info: object | None = None, status: str | None = None) -> None:
        """Send a cancelled notification."""
        self.put(info, ResponseType.CANCELLED, status)

    def data(self, info: object, status: str | None = None) -> None:
        """Pass data back to main thread."""
        self.put(info, ResponseType.DATA, status)


class BaseThread(threading.Thread):
    """A thread backed by internal queues for simple messaging."""

    # Every live thread, so tests can quit any that are not explicitly stopped.
    LiveThreads: ClassVar[weakref.WeakSet[BaseThread]] = weakref.WeakSet()

    def __init__(self) -> None:
        """Initialise the daemon thread with request/response queues and a notify pipe."""
        super().__init__()
        self.daemon = True
        self.requests = queue.Queue()
        self.responses = queue.Queue()
        self.callbacks = {}
        self.additional_callbacks = {}
        self.before = {}
        self.after = {}
        self.num_completed_jobs = 0
        self.total_jobs = 0
        self._notify_r: int | None
        self._notify_w: int | None
        self._notify_r, self._notify_w = os.pipe()
        os.set_blocking(self._notify_r, False)
        os.set_blocking(self._notify_w, False)
        self._cleanup_lock = threading.RLock()
        self.LiveThreads.add(self)
        self._io_watch_id: int | None = GLib.io_add_watch(
            self._notify_r, GLib.PRIORITY_DEFAULT, GLib.IO_IN, self._on_readable
        )
        self._tick_id: int | None = GLib.timeout_add(_RUNNING_TICK_MS, self._tick)
        for callback in CALLBACKS:
            self.before[callback] = set()
            self.after[callback] = set()

    def release_glib_sources(self) -> None:
        """Remove this thread's GLib io-watch and tick sources, if installed.

        Idempotent, and safe to call from either the worker or the main
        thread.
        """
        with self._cleanup_lock:
            if self._io_watch_id is not None:
                GLib.source_remove(self._io_watch_id)
                self._io_watch_id = None
            if self._tick_id is not None:
                GLib.source_remove(self._tick_id)
                self._tick_id = None

    def release_resources(self) -> None:
        """Release GLib sources, notification pipe descriptors, and registry entry.

        Idempotent. Does not rely on a later GLib main-loop iteration, so a
        worker that has stopped leaves no sources, fds, or retained object
        behind.
        """
        with self._cleanup_lock:
            self.release_glib_sources()
            for name in ("_notify_r", "_notify_w"):
                fd = getattr(self, name)
                if fd is not None:
                    with contextlib.suppress(OSError):
                        os.close(fd)
                    setattr(self, name, None)
            self.LiveThreads.discard(self)

    def _release_sources(self) -> None:
        """Release worker resources without waiting for a GLib main loop."""
        self.release_resources()

    def _has_pending_callbacks(self) -> bool:
        """Return whether a queued request still expects a main-loop callback."""
        return any(
            value is not None
            for callbacks in self.callbacks.values()
            for key, value in callbacks.items()
            if key.endswith("_callback")
        )

    def _release_if_finished(self) -> None:
        """Release resources once the worker has stopped and callbacks drained."""
        if (
            self.ident is not None
            and not self.is_alive()
            and not self._has_pending_callbacks()
        ):
            self._release_sources()

    def _notify(self) -> None:
        """Wake up the GLib main loop to process responses."""
        with self._cleanup_lock:
            if self._notify_w is None:
                return
            with contextlib.suppress(OSError):
                os.write(self._notify_w, b"\x01")

    def _on_readable(self, _fd: int, _condition: int) -> bool:
        """React when the notification pipe is readable."""
        with self._cleanup_lock:
            fd = self._notify_r
            if fd is None:
                return cast("bool", GLib.SOURCE_REMOVE)
            try:
                while True:
                    os.read(fd, 1024)
            except BlockingIOError:
                pass
            except OSError:
                return cast("bool", GLib.SOURCE_REMOVE)
        # A failure here must not remove the pipe watch. Nothing else drains
        # the response queue on demand, so a source lost to an exception
        # strands every response that is already queued, and the request
        # waiting on one can never complete or be cancelled.
        try:
            self.monitor()
        except Exception:
            logger.exception(
                "Error monitoring responses for thread %s", type(self).__name__
            )
        return cast("bool", (GLib.SOURCE_CONTINUE))

    def _tick(self) -> bool:
        """Periodic tick for running callbacks (progress reporting)."""
        # As with the pipe watch, losing this source would stop progress
        # reporting for the rest of the request's life.
        try:
            self._execute_callbacks_for_stage("running", None)
        except Exception:
            logger.exception(
                "Error running progress callbacks for %s", type(self).__name__
            )
        return cast("bool", (GLib.SOURCE_CONTINUE))

    def quit(self) -> uuid.UUID:
        """Quit the thread."""
        return self.send("quit")

    @classmethod
    def quit_all_live_threads(cls) -> None:
        """Send a quit request to every live thread (used for test teardown)."""
        for thread in list(cls.LiveThreads):
            if thread.is_alive():
                try:
                    thread.quit()
                except Exception:
                    logger.exception("Error quitting thread %s", thread)

    def input_handler(self, request: Request) -> object:
        """Provide a dummy input handler to be overridden as required."""
        return request.args

    def do_quit(self, _request: Request) -> None:
        """Quit function does nothing."""

    def register_callback(self, name: str, when: str, reference_cb: str) -> None:
        """Register a callback with a name and trigger timing."""
        if when not in ["before", "after"]:
            msg = "when can only be 'before' or 'after'"
            raise ValueError(msg)
        if reference_cb not in [
            "queued",
            "started",
            "running",
            "data",
            "cancelled",
            "finished",
        ]:
            msg = (
                "reference_cb can only be 'queued', 'started', 'running', "
                "'data', 'cancelled', or 'finished'"
            )
            raise ValueError(msg)
        getattr(self, when)[reference_cb].add(name)
        self.additional_callbacks[name] = when, reference_cb

    def send(
        self,
        process: str,
        *args: object,
        **kwargs: object,
    ) -> uuid.UUID:
        """Put the process and args as a `Request` on the requests queue."""
        request = Request(process, args, self.responses, notify_cb=self._notify)
        # The registry keeps the request so that a callback which fails can
        # still be reported by name: by the time it fails there may be no
        # response left to read the request from.
        callbacks = {"started": False, "request": request}
        for callback in CALLBACKS:
            name = callback + "_callback"
            if name in kwargs:
                callbacks[name] = kwargs[name]
        for k, val in kwargs.items():
            if k[:-9] in self.additional_callbacks:
                callbacks[k] = val
            # Non-callback kwargs (e.g. a pidfile for a get_file_info request)
            # are attached to the request so the handler can reach them.
            elif k not in callbacks:
                setattr(request, k, val)
        if not self.callbacks:
            self.total_jobs = 0
            self.num_completed_jobs = 0
        self.callbacks[request.uuid] = callbacks
        self.requests.put(request)
        self.total_jobs += 1
        request.queued()
        self._notify()
        return request.uuid

    @override
    def run(self) -> None:
        """Override the threading run method. Not called directly here."""
        try:
            while True:
                request = self.requests.get()
                request.started()
                request.args = self.input_handler(request)
                handler = getattr(self, f"do_{request.process}", None)
                if handler is None:
                    request.error(None, f"no handler for [{request.process}]")
                elif not self.handler_wrapper(request, handler):
                    break
                self.requests.task_done()
        finally:
            if not self._has_pending_callbacks():
                self._release_sources()

    def handler_wrapper(
        self, request: Request, handler: Callable[[Request], object]
    ) -> bool:
        """Separate the handler wrapper logic so that it can be overriden by subclasses."""
        try:
            result = handler(request)
            if request.process == "quit":
                request.finished(result)
                return False
            # Run completion cleanup before queueing the terminal response so
            # that resources such as PID files are released by the time the
            # terminal callback runs.
            self._request_completed(request)
            request.finished(result)
        except CancelledError:
            # An interrupted job is an expected outcome, not a failure: report
            # it as CANCELLED so the requester is notified without a spurious
            # error dialog and the request is never presented as finished.
            logger.info("Interrupted running process '%s'", request.process)
            self._request_completed(request)
            request.cancelled()
        except Exception as err:
            # BLE001 — the handler is a do_<process> method that may raise
            # arbitrary exceptions from external code (SANE, file I/O, ...),
            # so no narrower set can be caught; the error is wrapped and
            # returned to the caller via request.error() below.
            logger.exception(
                "Error running process '%s'",
                request.process,
            )
            self._request_completed(request)
            request.error(None, str(err))
        return True

    def _request_completed(self, _request: Request) -> None:
        """Provide a hook for when a request's handler finishes or fails."""

    def _request_drained(self, _request: Request) -> None:
        """Provide a hook for a queued request cancelled before it starts."""

    def drain_cancelled_requests(self) -> None:
        """Emit a CANCELLED response for every request still queued and unstarted."""
        drained = []
        while True:
            try:
                drained.append(self.requests.get(False))
            except queue.Empty:  # noqa: PERF203 — queue drain; breaking on queue.Empty is the idiomatic pattern
                break
        for request in drained:
            self._request_drained(request)
            request.cancelled()

    def monitor(self) -> bool:
        """Monitor the thread, triggering one response callback."""
        self._execute_callbacks_for_stage("running", None)
        if not self.responses.empty():
            self._monitor_response()
            GLib.idle_add(self._drain_one)
        return cast("bool", (GLib.SOURCE_CONTINUE))

    def _drain_one(self) -> bool:
        """Process one response from the queue, scheduling the next if needed."""
        try:
            self._execute_callbacks_for_stage("running", None)
            if not self.responses.empty():
                self._monitor_response()
                return cast("bool", (GLib.SOURCE_CONTINUE))
        except Exception:
            # This source is the drain chain: while it keeps returning
            # SOURCE_CONTINUE GLib re-arms it, so ending it on a failure
            # would leave queued responses undelivered until the next
            # notification. Keep it alive while there is anything left to
            # drain, and let it end once there is not.
            logger.exception("Error draining responses for %s", type(self).__name__)
            if not self.responses.empty():
                return cast("bool", (GLib.SOURCE_CONTINUE))
        return cast("bool", (GLib.SOURCE_REMOVE))

    def _execute_callbacks_for_stage(self, stage: str, result: Response | None) -> None:
        """Run the callbacks associated with each stage."""
        if stage == "running":
            # Iterate a snapshot: a running callback can register or retire
            # requests (it may cancel, or open a modal dialog whose nested
            # main loop retires another request), and mutating the registry
            # while iterating it raises. The entry dicts are shared, so the
            # `started` flag read below is still live; only the set of
            # requests is frozen. A request retired earlier in this pass is
            # skipped by `_execute_stage_callbacks`.
            for uid, callbacks in list(self.callbacks.items()):
                if callbacks["started"]:
                    self._execute_stage_callbacks(stage, uid, result)
        else:
            self._execute_stage_callbacks(stage, result.request.uuid, result)

    def _execute_stage_callbacks(
        self, stage: str, uid: uuid.UUID, data: Response | None
    ) -> None:
        if uid not in self.callbacks:
            return
        for callback in self.before[stage]:
            self._execute_single_callback(callback + "_callback", stage, uid, data)
        self._execute_single_callback(stage + "_callback", stage, uid, data)
        for callback in self.after[stage]:
            self._execute_single_callback(callback + "_callback", stage, uid, data)

    def _execute_single_callback(
        self, callback: str, stage: str, uid: uuid.UUID, data: Response | None
    ) -> None:
        if data is not None:
            data = data._replace(
                num_completed_jobs=self.num_completed_jobs,
                total_jobs=self.total_jobs,
                pending=not self.requests.empty(),
            )
        if (
            callback in self.callbacks[uid]
            and self.callbacks[uid][callback] is not None
        ):
            try:
                self.callbacks[uid][callback](data)
            except Exception as err:
                # BLE001 — the callback is user-supplied arbitrary code that
                # can raise anything, so no narrower set is catchable; the
                # error is routed to the caller's error_callback below.
                # The running stage invokes callbacks with no Response, so
                # there is nothing to read the request from: take it from the
                # registry entry, which records it. Reading data.request here
                # would raise while the failure is being reported, hiding it.
                request = data.request if data is not None else None
                if request is None:
                    request = self.callbacks[uid].get("request")
                logger.exception(
                    "Error running %s callback '%s' for process '%s' with args: %s",
                    stage,
                    callback,
                    request.process if request is not None else "unknown",
                    request.args if request is not None else "unknown",
                )
                # A registry entry written by hand, rather than by send(), may
                # record no request. There is then nothing to report the
                # failure against, so it is logged but not routed.
                if (
                    callback != "error_callback"
                    and request is not None
                    and "error_callback" in self.callbacks[uid]
                    and self.callbacks[uid]["error_callback"] is not None
                ):
                    self.callbacks[uid]["error_callback"](
                        self._callback_failure(data, err, request)
                    )

    def _callback_failure(
        self, data: Response | None, err: Exception, request: Request
    ) -> Response:
        """Build the response that reports a failed callback to an error_callback."""
        if data is not None:
            return data._replace(status=str(err))
        # The callback was invoked for a pass with no response, so report an
        # error carrying the request the callback belonged to.
        return Response(
            type=ResponseType.ERROR,
            request=request,
            info=None,
            status=str(err),
            num_completed_jobs=self.num_completed_jobs,
            total_jobs=self.total_jobs,
            pending=not self.requests.empty(),
        )

    def _monitor_response(self) -> bool:
        try:
            result = self.responses.get(False)
        except queue.Empty:
            return cast("bool", (GLib.SOURCE_CONTINUE))
        stage = result.type.name.lower()
        callback = stage + "_callback"
        uid = result.request.uuid
        if uid in self.callbacks and callback not in [
            "queued_callback",
            "started_callback",
            "data_callback",
        ]:
            # The request has reached a terminal state, so stop invoking its
            # running callback before dispatching the terminal callback. This
            # prevents a modal dialog opened from within the callback from
            # keeping the progress bar pulsing in its nested main loop.
            self.callbacks[uid]["started"] = False
        self._execute_callbacks_for_stage(stage, result)
        if uid in self.callbacks:
            if callback in ["queued_callback", "started_callback", "data_callback"]:
                if callback in self.callbacks[uid] and callback != "data_callback":
                    del self.callbacks[uid][callback]
                if callback == "started_callback":
                    self.callbacks[uid]["started"] = True
                elif callback == "data_callback":
                    logger.info(
                        "process %s sent '%s'", result.request.process, result.info
                    )
            else:  # finished, cancelled, error
                del self.callbacks[uid]
                self.num_completed_jobs += 1
                self._release_if_finished()
                return cast("bool", (GLib.SOURCE_REMOVE))
        self._release_if_finished()
        return cast("bool", (GLib.SOURCE_CONTINUE))
