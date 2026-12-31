# Design

## Context

See `proposal.md` for the user problem and `specs/flatbed-scan-delay/spec.md`
for the behaviour contract. Today `SaneThread._scan_pages_finished_callback`
immediately queues the next `scan_page` request after a page finishes. The scan
dialog passes the number of pages and the effective `cancel_between_pages`
setting when it starts the batch. Preferences are applied at runtime:
`EditWindow._changed_preferences` copies relevant preference values onto an
already-open scan dialog as properties.

The flatbed batch loop lives in the frontend worker coordinator, while the
worker thread itself is busy only during a page transfer. The device session
is left open during gaps unless **Force new scan job between pages** is
enabled, and batch cancellation already has a recovery path for an in-flight
transfer.

## Goals / Non-Goals

**Goals:**

- Deliver the preference, persistence and bounded value from the spec with
  the delay in Preferences, alongside the other flatbed batch settings.
- Pause only the scheduling of the next automatic flatbed acquisition, without
  blocking the UI or worker and without changing device-session semantics.
- Make the waiting period visible and immediately cancellable.
- Keep the delay fixed for the lifetime of a batch and test the scheduling
  deterministically without long sleeps.

**Non-Goals:**

- Exposing or interpreting a device-specific SANE delay option.
- Per-profile, per-device or per-batch overrides, or a manual "scan next page"
  confirmation workflow.
- Delay before the first page, after the last page, or during ADF scanning.

## Decisions

### Schedule the next acquisition on the GLib main loop

`SaneThread` will own a pending timer for the active batch instead of sleeping
in the worker thread. When a page finishes and the batch will continue, it
schedules the next `scan_page` request with `GLib.timeout_add` for
`delay_seconds * 1000` milliseconds. The timer stores its batch id and is
still on the main loop that already owns the response callbacks.

This keeps the worker free for cancellation and shutdown, avoids blocking the
GTK main loop, and lets the scan dialog's existing progress signals describe
the wait and the subsequent scan naturally. The alternative of an
interruptible worker-side wait was rejected because progress would need extra
two-phase notifications and the worker would remain occupied for up to a
minute.

- The delay is captured when `scan_pages()` is called and stored on the
  `SaneThread` for that batch. Later property changes apply only to the next
  batch.
- Before scheduling, the callback checks that the batch has not reached its
  page limit, was not cancelled and has not ended. Delay `0` bypasses the
  timer and preserves the current immediate path.
- A timer callback verifies the active batch id before queuing the next
  request, so a timer from an older batch can never acquire a page for a newer
  one.
- The timer is removed and its id cleared when the batch finishes normally,
  is cancelled, when a new batch starts, and when the worker quits. This
  prevents callbacks from touching a destroyed dialog or released device.

### Keep cancellation prompt while waiting

During a wait there is no `scan_page` request in flight. `SaneThread.cancel()`
will detect the pending timer, remove it before it can fire, mark the batch
cancelled, complete the batch through the normal finished callback without an
error, and terminate the device session through the existing batch-end
request. The cancel watchdog must not be started because there is no in-flight
SANE call to recover.

Because the timer is removed synchronously on the main thread, pressing Cancel
does not wait for the selected delay. The already-acquired pages stay in the
document and the existing worker/session cleanup remains available for the
next batch. Shutdown follows the same timer cleanup without emitting a
cancellation error.

### Report the wait through the existing progress path

`SaneThread.scan_pages()` will accept an optional waiting callback, called on
the main thread when a delay is actually scheduled with the delay value.
`SaneScanDialog.scan()` supplies a callback that emits `changed-progress` with
a translated message such as "Waiting 5 seconds before the next scan" (using
`ngettext` for the singular form). The progress bar pulses with that message.

When the timer fires and the next `scan_page` request starts, the existing
`started_callback` emits `started-process` and restores the normal
`Scanning page N` message and resets the progress fraction. Calling the
waiting callback only after the end-of-batch checks avoids showing the message
after the final page.

### Put the control in Preferences and propagate it as a property

The control belongs in the existing flatbed-batch cluster in the Scan options
page of `PreferencesDialog`, directly after **Allow batch scanning from
flatbed**:

- An integer `Gtk.SpinButton` with range `0..60`, step 1, labelled
  **Delay between flatbed scans** with a seconds indicator and a tooltip that
  explains 0 disables the delay and ADF scanning is unaffected.
- Its sensitivity follows the existing **Allow batch scanning from flatbed**
  toggle, matching how **Force new scan job between pages** is handled. The
  saved value is retained while the control is insensitive.
- Applying Preferences stores the integer in the new configuration default
  and updates an open `SaneScanDialog` through a GObject property, following
  the existing `allow_batch_flatbed` and `cancel_between_pages` propagation.

The scan dialog passes the delay to `SaneThread.scan_pages()` only when the
selected source is a flatbed; ADF batches always pass 0. The value is clamped
to `0..60` at this boundary as well as by the Preferences spinner, so a
manually edited out-of-range configuration cannot produce an unbounded wait.
The scan dialog keeps its existing layout and does not add another control.

### Configuration and documentation

Add the integer preference to `DEFAULTS` with value `0`. The existing
configuration type normalisation handles a wrongly typed value, and old
configuration files receive the default through `add_defaults`. No migration
is required. Document the preference and its flatbed-only, multi-page scope in
the scanning section and flatbed FAQ of `README.md`.

## Risks / Trade-offs

- **A leftover timer fires after cancellation, shutdown or a new batch** ->
  centralise timer removal in the batch lifecycle, include the batch id in
  the check, and cover cancel, quit and stale-timer cases in tests.
- **The UI looks frozen while waiting** -> emit an explicit waiting progress
  message before starting the timer and restore normal scan progress when the
  next scan starts.
- **A global flatbed preference surprises users on later batches** -> default
  to 0, name the setting for flatbed scans, clamp the value and document it;
  users can set it back to 0 at any time.
- **Tests become slow if they wait real seconds** -> isolate the timer
  scheduling so tests can inspect the requested timeout and invoke the
  callback directly with a mocked `GLib.timeout_add`.
- **Cancellation during the wait does not have a scan response to complete
  the batch** -> complete the batch explicitly through the existing finished
  callback and session-termination path, and verify no error dialog or cancel
  watchdog is started.

## Migration Plan

No migration is needed. Missing preference keys receive the default value 0 on
load, preserving the existing immediate-scan behaviour. Rolling back simply
removes the preference and timer behaviour; the extra configuration key is
ignored by older versions.
