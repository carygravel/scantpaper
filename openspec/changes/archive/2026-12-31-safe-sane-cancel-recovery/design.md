# Design

## Context

See `proposal.md` for why the current cancel recovery crashes. In the current
code, `SaneThread` runs SANE calls on a worker thread while three unsafe
operations cross threads:

- `dialog.sane.cancel_scan()` calls `SaneThread.cancel()`, which invokes
  `device_handle.cancel()` directly on the GTK main thread when `_scan_active`
  is true.
- After five seconds, `_cancel_watchdog()` calls `abandon_batch()`, which
  closes the device handle from a new helper thread while the worker may still
  be inside `device_handle.snap()`.
- `_recover_after_cancel()` immediately replaces the thread and calls
  `scan_options()`, opening the same device while the old worker is still
  using (or has just closed) the previous handle.

`_scan_active` is also only set after `start()` and `get_parameters()`, so a
cancel that lands during page setup is not noticed until after the whole page
is read. The SANE handle and its `_sane` C wrapper have no thread-safety
guarantees for concurrent close/read or open/read; concurrent `sane_close`
while `sane_read` is active leads to native memory corruption and the fatal
segmentation fault in issue #150.

## Goals / Non-Goals

**Goals:**

- Keep all device lifecycle operations (open, close, option access, page
  acquisition, and session cleanup) on the worker thread that owns the device
  handle.
- Preserve prompt cancellation during an active transfer where the backend
  supports it, and stop before starting a transfer if cancel lands during page
  setup.
- On a recovery timeout, report the failure and keep the application usable
  without touching the live handle; retire the old worker only when its
  in-flight call returns.
- Prevent a new worker or device session from opening until the previous
  worker has safely released the device.
- Ensure pages acquired before the cancel are kept and a late page from an
  abandoned transfer is never imported.

**Non-Goals:**

- Isolating the SANE backend in a child process so a permanently blocked C
  call can be killed and restarted. This change accepts that a backend which
  never returns keeps that device unavailable until the application restarts;
  the application itself remains usable.
- Changing scan options, progress bar layout, or non-SANE background jobs.
- Redesigning `BaseThread` beyond the hooks needed to retire an abandoned
  worker safely.

## Decisions

### Decision: Worker owns the device handle; only cancellation crosses threads

The worker remains the only thread allowed to open, close, or tear down a
device session. The main thread may only mark the batch as cancelled and, when
the worker is currently inside `snap()`/reading phase, make the existing
best-effort direct `sane_cancel()` call to unblock the transfer. It MUST NOT
call `close()` or any other handle operation. A queued `cancel` request still
terminates the session on the worker thread once the current page request
returns.

Alternative considered: move all cancellation to the queued `cancel` request.
This is simpler and avoids any cross-thread C call, but cannot interrupt a
worker blocked in `snap()` until the backend returns, regressing the prompt
cancel requirement for normal scanners. Keeping only the single best-effort
cancel call while removing all cross-thread close/open retains prompt cancel
without the use-after-free.

### Decision: Track the acquisition phase and honour setup-phase cancels

`do_scan_page()` records whether it is in setup (`start()` /
`get_parameters()`) or transfer (`snap()`). After `start()` and after
`get_parameters()`, it checks `_cancel_requested` and raises cancellation
instead of entering `snap()`. The main-thread direct `sane_cancel()` is only
attempted while the phase is transfer, never during setup, so a cancel during
setup cannot race a backend call that has not started reading; the queued
`cancel` request and worker cleanup terminate that session safely.

### Decision: Timed-out recovery retires, it does not tear down

On the dialog watchdog timeout:

- The dialog stops the scan UI state, reports the existing "scanner did not
  respond to cancel" failure, and keeps the acquired pages.
- `SaneThread.abandon_batch()` marks the worker retiring and drops the
  abandoned scan request's user callbacks so a late page cannot be imported
  or re-queue the batch. It does not close the handle and does not start a
  replacement thread.
- When the in-flight call eventually returns, the worker itself performs
  session cleanup (cancel/close on its own thread), releases its GLib sources,
  and exits. It reports retirement through the existing response queue (or an
  equivalent main-loop callback) so the dialog can observe it safely.
- The dialog keeps scan unavailable while the old worker is retiring. Once
  retirement is observed, it creates a fresh `SaneThread` and reopens the
  device/options as the current recovery path intends. If the worker never
  retires, the dialog remains usable for the document and reports the scanner
  as unavailable; it never opens a second session against the live handle.

Alternative considered: close the handle from a helper thread with a timeout
(the current code). Rejected because `sane_close` frees backend state still
referenced by the blocked `sane_read`.

Alternative considered: leak the old thread/handle forever and immediately
open a new thread. Rejected because libsane/PIXMA backend state is shared per
device and opening while the old session is live is also unsafe.

### Decision: Recovery completion is observed, not assumed

`_recover_after_cancel()` becomes a two-stage operation: request retirement,
then reopen only from the retirement callback. No polling timeout opens the
device. A guard handles a dialog that has been destroyed while the old worker
is retiring, so a late retirement callback cannot touch destroyed widgets.

## Risks / Trade-offs

- **Permanently stuck backend**: the scanner stays unavailable until the old
  worker returns or the application restarts. Mitigation: clear failure
  message, keep the current document usable and saveable, and never start a
  competing session.
- **Best-effort cross-thread `sane_cancel`**: some backends may still not
  interrupt promptly or may behave poorly on a cross-thread cancel.
  Mitigation: restrict it to the transfer phase, keep the queued cancel as the
  authoritative session teardown, and never pair it with a concurrent close.
- **Late worker retirement after dialog closes**: callbacks could target dead
  widgets. Mitigation: weak/guard checks around retirement handling and
  explicit worker resource release.
- **Scan button during retirement**: a user may click Scan while the old
  worker is still retiring. Mitigation: keep scan unavailable until retirement
  is observed and keep the failure message visible.

## Migration Plan

No stored-data migration. The change replaces the in-memory recovery path and
adds regression tests; rollback is reverting the commit if a backend-specific
compatibility issue appears.
