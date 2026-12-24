# Tasks

## 1. Shared saved-style helper and allowlist

- [x] 1.1 Add a shared `saved_style_context(widget, *classes)` context
  manager in `src/scantpaper/helpers.py` that gets the widget style context,
  saves it, adds the requested classes, yields the saved context and restores
  it in a `finally` block. Verify with tests that the yielded context carries
  the temporary classes, the widget's own CSS classes are unchanged, and
  restoration also happens when the body raises.
- [x] 1.2 Add floor-pinned allowlist entries in
  `src/scantpaper/deprecations.py` for `Gtk.StyleContext.save`,
  `Gtk.StyleContext.add_class` and `Gtk.StyleContext.restore`, naming the
  GTK 4.10 snapshot/widget-owned style direction. Verify
  `pytest src/scantpaper/tests/test_deprecations.py --no-cov` passes and the
  new calls produce no unallowlisted deprecation warning.

## 2. ImageView draw path

- [x] 2.1 Apply `imageview` once in `ImageView.__init__()` before the first
  snapshot and remove the per-draw `add_css_class("imageview")` call. Verify
  a freshly constructed ImageView already has the class and drawing does not
  change its CSS classes.
- [x] 2.2 Replace the `background` add/remove pair in
  `ImageView._draw_func()` with a saved style context carrying `background`
  around `Gtk.render_background()`, and do the same for `transparent` around
  the alpha-image background paint and `rubberband` around the selection
  background/frame paints. Verify each block restores its saved context on
  all return paths.
- [x] 2.3 Add an invariant test that records the widget CSS classes and
  widget CSS style before, during and after `_draw_func()` for background,
  transparent-image and selection paints, asserting the widget state never
  changes while the saved context carries the expected class. Update the
  existing render-background spy that checks
  `view.has_css_class(STYLE_CLASS_RUBBERBAND)` to assert the saved context
  instead, keeping its coordinate assertion.
- [x] 2.4 Run the ImageView transparency, draw, selection paint and
  selection-override tests; verify pixel output and user `.rubberband`
  overrides are unchanged.

## 3. Canvas draw path

- [x] 3.1 Replace the `rubberband` add/remove pair in
  `Canvas._draw_selection_rubberband()` with a saved style context carrying
  `rubberband` around `Gtk.render_background()` and `Gtk.render_frame()`.
  Verify the selection draws with the same coordinates transform and restores
  the style state.
- [x] 3.2 Add an invariant test that the Canvas CSS classes and widget CSS
  style do not change while drawing a selection or in-progress drag, and that
  the saved context carries `rubberband`. Verify the existing canvas
  selection paint, themeability and alignment tests still pass.

## 4. Snapshot-level regression coverage

- [x] 4.1 Add a subprocess or isolated integration test that presents a real
  ImageView and Canvas under a GTK frame loop, installs a synthetic CSS
  provider whose temporary classes change the computed style, runs with
  `GTK_DEBUG=no-css-cache`, triggers repeated repaints and asserts a clean
  exit. Verify it does not require Breeze to be installed and exercises a
  real widget snapshot rather than calling `_draw_func()` directly.
- [x] 4.2 Verify the tests in tasks 2.3, 3.2 and 4.1 fail against the old
  draw-time class mutation and pass with the saved-style implementation.

## 5. Documentation and quality gates

- [x] 5.1 Update the Breeze crash section in `README.md` to record that the
  coredump was a draw-time CSS style use-after-free fixed in scantpaper, and
  adjust the workaround/PPA wording so the scrollbar patch is not presented
  as fixing this SIGSEGV. Add a user-visible bug-fix entry under the
  unreleased section of `changelog.md`.
- [x] 5.2 Run `pytest`, `python3 dev/check_test_coverage.py`,
  `ruff format --check .`, `ruff check .` and `ty check .`; verify all pass
  and the coverage/partial-branch ratchets are unchanged.
- [x] 5.3 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `python3 dev/check_generated_instructions.py` and
  `python3 dev/check_change_archive.py`; verify each passes.

## Workflow follow-up

- Archive this change in the commit that ticks its last task, then verify the
  archived result with `openspec validate --archived --no-interactive`.
