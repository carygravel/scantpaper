# Design

## Context

The cleanup spans independent areas: a one-line observable hOCR metadata defect,
stale test comments and dead constants, Perl-era test numbering and duplicate
test modules, and structure created to satisfy pylint's 1000-line module limit.
The existing code and tests already encode most intended behaviour, so the work
is mostly deletion, renaming and making implicit contracts explicit. See
`proposal.md` for motivation and `specs/application-version/spec.md` for the
only changed behaviour.

## Goals / Non-Goals

**Goals:**

- Land the work in small, independently reviewable stages, each leaving the
  full test suite, coverage gate, `ruff` and `ty` clean.
- Remove concrete rot first: the Perl placeholder in Canvas hOCR output,
  stale source-line comments and confirmed-unused constants.
- Give the test suite descriptive names and consolidate tests that cover the
  same module without losing assertions or coverage.
- Replace implicit mixin coupling with an explicit contract so mixins no
  longer depend on undeclared `self` attributes and ad-hoc mock windows.

**Non-Goals:**

- Changing user-visible behaviour other than the corrected hOCR `ocr-system`
  metadata.
- Redesigning the application architecture or replacing GTK4 widgets.
- Rewriting working tests merely to change style, or touching unrelated
  untracked files in the repository root.

## Decisions

- **Stage the cleanup by risk.** Phase 1 covers the hOCR fix, stale
  line-number references and dead constants. Phase 2 renames and consolidates
  legacy tests. Phase 3 addresses the mixin/document structure and misleading
  legacy module names. Each phase can land on its own; later phases are not
  blocked by earlier ones.
- **Reuse the version source for hOCR headers.** `canvas.py` will use the
  `VERSION` constant from `scantpaper.const` (as `bboxtree.py` already does)
  and tests will derive the expected `ocr-system` value from that constant
  rather than duplicating a literal. Sharing the entire header with
  `bboxtree.py` was rejected because Canvas omits the `<body>` opening tag and
  appends its own body wrapper.
- **Delete dead constants only after a repository-wide reference check.**
  Constants identified by a definition-only scan are removed together with any
  now-unused imports; any that turn out to be referenced from packaging,
  translation or UI files are retained.
- **Use `git mv` for test renames and keep test bodies unchanged.** Numbered
  files and `test_N` functions become descriptive names in a dedicated commit
  so blame/history remains usable. Where legacy and newer files overlap, merge
  only tests with the same subject into the descriptive module, preserving
  every scenario and assertion; tests that exercise distinct behaviour stay
  where they are.
- **Make the mixin contract explicit rather than collapsing everything into
  one class.** A single `ApplicationWindow` would exceed 5000 lines and repeat
  the size-driven design problem. Instead, introduce a shared base/contract
  that declares the attributes and shared helpers mixins rely on, then simplify
  test fixtures to inherit from it. Revisit `BaseDocument`/`Document` only
  after the contract exists; split boundaries are kept unless they are shown
  to be purely size-driven and behaviour-neutral to merge.
- **Rename misleading legacy widget/module names last.** Rename only names
  whose GTK3 origin actively misdescribes the GTK4 implementation, updating
  imports and tests mechanically and leaving aliases out unless a compatibility
  need is found.
- **Keep the mixin composition and document the contract.** `WindowContract`
  in `window_contract.py` declares the window attributes and cross-mixin
  helpers without moving method bodies. Mixin tests inherit the contract and
  mock only the callbacks they drive.
- **Keep the BaseDocument/Document split.** Review confirmed that
  `BaseDocument` owns the list model, selection, page mutation, drag/drop and
  session lifecycle, while `Document` owns import, post-processing, OCR,
  rotation and undo operations. The boundary follows responsibility rather
  than only module size, so no behaviour-neutral merge was needed.
- **Use GTK4 implementation names.** `ComboboxText`/`comboboxtext.py` becomes
  `DropDown`/`dropdown.py` (a `Gtk.DropDown` wrapper) and
  `SimpleList`/`simplelist.py` becomes `ListView`/`listview.py` (a
  `Gio.ListStore` view backed by `Gtk.ColumnView` or `Gtk.ListView`), with
  imports and tests updated mechanically.

## Risks / Trade-offs

- [Broad test renames obscure real changes in review] -> Keep renames in
  separate commits with no behavioural edits, and run the suite after each
  commit.
- [Consolidating test modules loses coverage or fixtures] -> Merge only
  same-subject modules, diff collected test names before and after, and keep
  the coverage gate as the acceptance check.
- [Mixin contract change touches many call sites] -> Add the contract first
  without moving method bodies, migrate mixins and test fixtures
  incrementally, and keep `ApplicationWindow` as the composition root.
- [Dead-constant scan misses dynamic references] -> Confirm with
  repository-wide search including UI, packaging and translation files before
  deletion.
- [hOCR header change breaks tests that hard-code the old placeholder] ->
  Update expectations to derive from `VERSION` and add a regression assertion
  that the literal placeholder is absent.
