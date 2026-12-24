# Design

## Context

See `proposal.md` - Why for the coredump evidence. The current code has two
draw-time CSS mutations:

- `ImageView._draw_func()` adds `imageview` and `background`, renders the
  background, removes `background`, then optionally adds/removes `transparent`
  and adds/removes `rubberband` around their paints. `imageview` is added on
  every draw and never removed.
- `Canvas._draw_selection_rubberband()` adds `rubberband`, renders the
  selection background and frame, then removes it.

GTK captures a widget's CSS style before invoking its snapshot callback. Any
`add_css_class()`/`remove_css_class()` call on that widget during the callback
invalidates the CSS node and can replace and free the captured style. The
coredump shows the ImageView's old style freed while
`gtk_widget_create_render_node()` still uses it. The Canvas has the same
hazard when a selection is painted.

The supported floor is GTK 4.6 / PyGObject 3.42 (jammy) until 2027-06.
`Gtk.StyleContext` and its `save`, `add_class`, `restore`, `render_background`
and `render_frame` methods exist at the floor and are deprecated from GTK
4.10 onward. `Gtk.Snapshot`-native styled widgets or a computed-colour Cairo
path cannot replace them without either dropping the floor or losing CSS
theming/user overrides, which the archived `cairo-render-to-snapshot` change
already established.

## Goals / Non-Goals

**Goals:**

- Never mutate a widget's CSS classes or state from its draw or snapshot
  callback.
- Preserve the exact CSS-themed appearance of the ImageView background,
  transparent-image area and both selection rubberbands, including the
  shipped rule, active theme and user stylesheet overrides.
- Stay within the GTK 4.6 / PyGObject 3.42 floor and keep the deprecation
  budget explicit.
- Add regression coverage that fails if draw-time widget CSS mutation returns.

**Non-Goals:**

- Changing or reverting the Breeze scrollbar patch or PPA packaging work.
- Fixing GTK's style cache internals upstream.
- Migrating the Cairo draw paths to `Gtk.Snapshot`, computed colours or
  child style widgets before the platform floor permits it.
- Changing selection geometry, colours, zoom/offset transforms or widget
  layout.

## Decisions

### D1: Apply temporary classes to saved style-context state

`Gtk.StyleContext.save()` creates an invisible transient CSS node under the
widget's CSS node, copying the widget's declaration (node name, id, classes,
state) and attaching the same cascade and scale. Calling `add_class()` on the
saved context modifies only that transient node; the widget's own CSS node
and captured style are untouched. `restore()` detaches the transient node and
returns the context to the widget node.

Use one saved context per styled paint:

- ImageView background: saved state with `background` on the widget's
  permanent `imageview` class, then `Gtk.render_background()`.
- ImageView transparent image area: saved state with `transparent`.
- ImageView selection and Canvas selection: saved state with `rubberband`,
  then `Gtk.render_background()` and `Gtk.render_frame()`.

The transient node is invisible, so it does not affect sibling or
`:first-child`/`:last-child` matching. It is also non-animated, so per-paint
styling is immediate rather than starting a theme transition. This matches
the one-frame overlay use of these styles.

### D2: Apply the permanent `imageview` class outside the draw callback

`imageview` is intended to persist once the widget has been drawn. Move its
`add_css_class("imageview")` from `_draw_func()` to `ImageView.__init__()`
so it is established before the first snapshot and is present when the saved
style context copies the widget declaration. No class is added or removed by
the draw callback.

### D3: Share one restoring context manager

Add a shared helper (for example `saved_style_context(widget, *classes)` in
`helpers.py`) that gets the widget style context, calls `save()`, adds the
requested classes, yields the context, and restores it in a `finally` block.
Both widgets use it so an early return or exception cannot leave transient
style state behind. This also keeps the API use, type annotations and
deprecation allowlist in one place.

### D4: Keep the existing CSS cascade and drawing helpers

The saved context retains the widget's display, cascade, scale and
declaration. Therefore `.imageview`, `.imageview.transparent`, `.background`
and `.rubberband` selectors match the same widgets and states as before, and
the application provider and user gtk.css priority order is unchanged.
Continue using `Gtk.render_background()` and `Gtk.render_frame()` for the
Cairo surface; this avoids losing background images, rounded shapes, borders
or theme colours that a hardcoded Cairo implementation would not reproduce.

Alternative rejected: draw explicit RGB colours and borders. The floor lacks
a computed-CSS-colour API, and hardcoding colours would break theme support
and the documented user override.

Alternative rejected: apply all temporary classes before drawing and keep
them on the widget between frames. The classes are mutually different
overlays within one frame, would alter normal GTK background rendering
between frames, and any later addition still invalidates the widget style.

Alternative rejected: create temporary child widgets for each styled paint.
That adds widget lifecycle/layout work inside draw and still needs the floor
style APIs.

### D5: Pin the style-context APIs in the deprecation allowlist

`Gtk.StyleContext.save`, `add_class` and `restore` are deprecated in GTK
4.10 just like the already-allowlisted `get_style_context`,
`render_background` and `render_frame`. Their GTK 4.10 widget-class
replacements (`Gtk.Widget.add_css_class`/`remove_css_class`) cannot be used
here because they are exactly the draw-time widget mutation this change
removes. Add the three calls as floor-pinned allowlist entries alongside the
existing render entries, naming the GTK 4.10 snapshot/widget-owned style
direction, and remove them when the floor and rendering path are migrated
together. Do not add warning filters or `noqa` suppressions.

### D6: Test both the invariant and the rendered result

- Direct invariant tests record `Gtk.Widget.get_css_classes()` and the widget
  CSS style before/during/after draw for both ImageView and Canvas, and assert
  the saved context carries the temporary class while the widget does not.
- Helper tests assert restoration on normal return and when the body raises.
- Keep the existing offscreen pixel tests for transparency, default
  `.rubberband` paint and user `.rubberband` override; these prove the visual
  contract survives.
- Add a snapshot-level regression that presents a real widget under GTK's
  frame loop, installs a stylesheet whose temporary classes change computed
  style, disables GTK's style cache (`GTK_DEBUG=no-css-cache`) and repaints
  repeatedly, asserting a clean exit. This catches the original crash path
  rather than only the helper calls; it must not depend on Breeze being
  installed in CI.

## Risks / Trade-offs

- **More allowlisted deprecation warnings on GTK 4.24.** → Accepted and
  documented as floor-pinned; all calls remain available on GTK 4.6 and are
  removed with the future snapshot migration.
- **One transient CSS node per styled segment per frame.** → Up to three small
  transient nodes per repaint on the main thread; negligible against image
  painting. Avoid cross-frame caching because theme changes must take effect
  on the next paint.
- **Theme transitions on these classes no longer animate.** → The classes are
  only active for one paint, so immediate styling is the intended result;
  verify against the pixel tests.
- **Existing tests spy on `view.has_css_class("rubberband")` during
  `render_background`.** → Update them to inspect the saved style context or
  call ordering while retaining geometry assertions.
- **The real-snapshot regression may rely on GTK version details.** → Pair it
  with the deterministic no-widget-mutation invariant test so the contract is
  enforced even if a future GTK no longer crashes on the old pattern.

## Migration Plan

Source-only change; no data or configuration migration. Deploying the fix
resolves the crash on ordinary redraw without changing the saved session or
theme setup. Rollback is a revert of the affected modules/tests; the
allowlist entries revert with the calls. Verify on GTK 4.6 (jammy) and GTK
4.24 with both Adwaita and Breeze where available.
