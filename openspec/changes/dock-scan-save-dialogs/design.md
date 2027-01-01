# Design

## Context

See `proposal.md` for the motivation. The current structure shapes the work:

- `Dialog` in `src/scantpaper/dialog/__init__.py` subclasses `Gtk.Window` and
  owns the content box, action area, response signal, close-request handling
  and Escape handling. Preferences, message and utility dialogs use it.
- `PageControls(Dialog)` feeds `Scan(Dialog)` and `SaneScanDialog(Scan)`;
  `Save(Dialog)` uses the same base.
- The scan and save mixins create these objects with `transient_for` set to
  the main window, store them in `_windows` / `_windowi`, and call `present()`,
  `hide()` and `destroy()` on them. `SaneScanDialog` starts a SANE worker
  thread and may exist hidden from startup. The scan panel records its size
  when hidden, and `file_menu_mixins._can_quit` persists the size on quit.
- The main window layout is a vertical box: menu bar, toolbar, `hpaned`
  (thumbnail panel | `view_box` with image/layer views and edit bar), and the
  progress row. The existing image/layer split panes live inside `view_box`.
- GTK4, especially on Wayland, does not let the application position or tile
  top-level windows. A side-by-side guarantee must therefore be an in-window
  layout.

## Goals / Non-Goals

**Goals:**

- Give Scan and Save an embeddable panel representation that can live in the
  main window without changing their scanning, saving or option behaviour.
- Add a resizable dock beside the document workspace, with a tab per open
  panel and no space when no panel is open.
- Preserve background-hidden scan creation, panel reuse, dismissal controls,
  async progress/cancellation and child prompts.
- Persist the dock width with a fallback from the old scan window width.

**Non-Goals:**

- A general docking framework for Preferences, message dialogs or other
  modal dialogs; they remain floating windows.
- Floating, detaching, dragging or rearranging dock panels.
- Multiple main windows or restoring which panels were open across restarts.
- Changing the existing image/text/annotation view modes or their split
  dividers.

## Decisions

### D1: Use a right-hand dock in an outer horizontal paned

Add a horizontal `Gtk.Paned` around the existing `hpaned` and a dock
container, so the delta is confined to the main window layout rather than
restructuring the thumbnail/page split or `view_box`. The dock sits on the
end side (right) of the main window. When empty, the paned has no end child and
the dock handle disappears; when the first panel opens, the dock is attached at
its stored or default width. The default width is about 40% of the available
width, clamped by the existing minimum-size logic so both the page and panel
remain visible.

The dock container uses a `Gtk.Notebook` with one page per open panel. Each tab
label includes a close control; only the current page is visible. This matches
the project's existing notebook usage and gives tab switching, tab close, and
a single visible panel without a separate stack switcher.

Alternative considered: put the dock inside `view_box` beside the image. That
would compete with the existing horizontal/vertical image-layer split and make
the page and dock three-way arrangements harder; the outer paned keeps the
document split independent.

### D2: Extract an embeddable dialog frame and panel base

Factor the content area, action area, button registry, response signal,
default button, Escape handling and padding helpers out of `Dialog` into a
widget frame (a `Gtk.Box`-based `DialogFrame`). Existing `Dialog` keeps its
`Gtk.Window` API and wraps a frame, delegating the existing methods and
response signal so Preferences, messages and other dialogs need no behavioural
changes.

Add a `DialogPanel` widget base for workflow panels. It owns a frame, provides
the same content/action helpers as `Dialog`, exposes its title and close
control, and communicates presentation and dismissal through a small host
interface implemented by the main window's dock controller. `Scan`,
`PageControls` and `Save` move to `DialogPanel`; `SaneScanDialog` stays a
`Scan` subclass. Window-only constructor arguments such as `transient_for`
are removed from these panels; the host supplies the parent main window.

Existing `present()` and `hide()` call sites stay meaningful: a panel's
`present()` asks the host to show and activate its tab, and `hide()` asks the
host to hide its tab while keeping the panel object and its control state
alive. Panel `destroy()` notifies the host so the page is removed and panel
references can be cleared as before.

Alternative considered: reparent the existing window's child widget into the
dock while keeping the hidden window object as a controller. Rejected because
window signals, default widgets, sizing, focus handling and tests are tied to
the `Gtk.Window` object; keeping an invisible window as a controller is
fragile and leaves two lifecycle models.

### D3: Keep panel lifecycle and child dialogs explicit

The dock controller maintains the mapping of open panels to notebook pages.
Activating Scan or Save with an existing hidden panel presents that panel
instead of constructing another. A panel created hidden in the background is
stored without attaching the dock; only `present()` attaches and reveals it.
Closing a panel removes its tab; when no pages remain, the controller records
the current width, detaches the dock and clears its reference.

The Escape key controller lives on the panel frame, so it hides only the
focused panel and does not intercept keys in the page workspace. Panel close
controls and Escape route through the same hide path as the existing `hide()`,
including `SaneScanDialog`'s pending-scan cleanup and size recording.

File choosers, date selectors, password prompts and parameter dialogs opened
from a panel keep their floating transient-window behaviour, but their
`transient_for` target becomes the main window (via the host) instead of the
panel.

### D4: Persist the dock width, not a scan window size

Add a `dock panel width` setting with a default of `None`. On first show, use
the saved dock width, or the legacy `scan_window_width` if only that exists,
otherwise the clamped default. Record the divider position before the dock is
detached on the last close, and persist the current width on quit while the
dock is open. The `scan_window_height` setting is no longer read or written;
the legacy width key is left in existing configuration files so a downgrade
still has its last value.

Reuse the clamp/initial-allocation approach from `_init_split_pane`, but do not
apply the even-resize sharer: a user-chosen dock width should stay stable when
the main window grows while the page and dock remain visible.

### D5: Stage the refactor and keep coverage

Deliver the frame extraction first while Scan and Save still float, then
convert the two workflow panels, then add the dock and width persistence. Each
stage has unit tests for the new abstraction and updates the affected scan/save
tests in the same group, preserving the 99% coverage gate and keeping the
mixin-facing signals and properties intact.

## Risks / Trade-offs

- **Narrow windows squeeze the page or scan notebook** -> use a clamped default
  width, enforce minimum widths on both paned children, and allow the user to
  resize the divider.
- **Large scan/save test suites assume `Gtk.Window`** -> convert them with the
  panel classes in the same tasks; keep a fake host for unit tests and reserve
  real main-window tests for the integration suite.
- **Async scan callbacks can arrive after a panel is hidden or destroyed** ->
  preserve existing `SaneScanDialog` destroy/watchdog cleanup, make the host
  detach destroyed pages safely, and add tests for hide/destroy during pending
  work.
- **Child prompts could remain parented to a hidden panel** -> resolve the
  parent through the host's main-window accessor at open time and test each
  picker path.
- **Downgrading loses the dock width** -> keep the legacy scan width key
  usable as a fallback and leave it untouched rather than deleting it.
- **Strict quality gates** -> run `ruff`, `ty`, explicit-`Any` and coverage
  checks per task group; add no suppressions or new dependencies.

## Migration Plan

1. Extract the embeddable dialog frame and wrap the existing `Dialog` window;
   floating dialogs keep working.
2. Convert Scan and Save to dockable panels and parent their prompts to the
   main window.
3. Attach the dock layout and wire action presentation, tab switching, close
   and width persistence; read the legacy scan width as a fallback.

Rollback is a revert of the change; no session database or irreversible data
migration is involved.
