## 4.4.1 (unreleased)

* The message dialog no longer opens with the error text pushed off the right
  edge or clipped below the window. Its message column keeps a usable minimum
  width, stops scrolling horizontally, and wraps long paths or URLs inside the
  column. The dialog opens tall enough for its current messages up to a limit
  derived from the display monitor, then scrolls vertically, and remembers its
  width rather than an undersized saved height. Closes #154


## 4.4.0 (2027-01-02)

* A new **Delay between flatbed scans (s)** preference in **Edit →
  Preferences** waits a configurable number of seconds (0 to 60, off by
  default) between pages of an automatic flatbed batch, including **All**.
  The progress bar reports the wait and **Cancel** ends it immediately while
  keeping the pages already scanned. Document-feeder, single-page scans and
  the existing **Force new scan job between pages** behaviour are unchanged.
  Closes #149
* Cancelling a scan while a scanner backend is still returning a page no
  longer crashes scantpaper with a segmentation fault. The SANE worker now
  owns its device handle exclusively: a timed-out cancel reports that the
  scanner did not respond, keeps the pages already scanned and the document
  usable, and leaves the stalled session alone until the in-flight call
  returns. The worker then closes and releases the device on its own thread
  and a subsequent scan can reopen it. A cancel that arrives while a page is
  being set up now stops before the page is read instead of running the whole
  next page. Closes #150
* Saving no longer fails with an `AttributeError` when **Post-save hook** is
  enabled but no usable command has been stored. The command shown in the save
  dialog is the one that is used, the hook is skipped when there is no usable
  command, and a stored command that is no longer eligible (for example
  because the tool now uses `%o`) is cleared. Closes #140
  Thanks to adityaanikam for the patch
* A user-defined tool enabled for scanning is no longer silently skipped when
  no tool has been stored yet. Each user-defined-tool selector now makes the
  tool it displays the active selection, falling back to the first configured
  tool when the stored tool is missing or stale and clearing the selection
  when no tools remain. A scan runs the displayed tool before OCR, skips the
  tool step when no usable command is stored, and reports the scan complete
  once after the remaining postprocessing steps have finished. Closes #144
* A new **Clear metadata when starting a new document** preference in
  **Edit → Preferences** clears the title, author, subject, keywords and date
  pre-filled from the previous save when **File → New** is used or the last
  page is deleted or cut from the page overview. The date returns to
  today/now and any open Save or Email dialog is cleared too. Autocomplete
  suggestion lists and metadata in already saved documents are unchanged.
  The preference is off by default. Closes #143
* **Auto-rotate** no longer leaves correctly detected pages sideways. The
  confidence it uses is Tesseract's margin between the two best orientations,
  and the previous 15.0 requirement was stricter than Tesseract's own 7.0
  default, so ordinary 300 dpi scans were skipped. Pages are now rotated when
  the detection wins by at least that margin; weak detections, including
  uncertain upside-down ones, are still left unchanged and reported.
* The **Edit → Preferences** window now has a bounded height and scrolls its
  **Scan options** and **General options** pages, so configuring many
  user-defined tools no longer makes it taller than the screen. Rows keep
  their natural height and the tool list stays reachable by scrolling.
* The Fedora RPM now recommends `tesseract-osd` and the openSUSE RPMs now
  require `tesseract-ocr-traineddata-osd`, so Auto-rotate works after a
  default install without a separate manual install. Closes #151


## 4.3.0 (2026-12-25)

* Scantpaper no longer crashes with a segmentation fault while redrawing the
  image view or canvas under the Breeze GTK theme. Adding and removing CSS
  classes during a draw could invalidate the widget's GTK style while it was
  still being rendered; the temporary background, transparency and selection
  styles now use saved style-context state instead. Closes #132
* The save dialog, including the email flow, now has a **Suggest from OCR**
  button that fills the title, author, subject, keywords and date fields from
  the OCR text layer already present on the pages in the current page range.
  It never runs OCR or changes pages, images or undo history. Each field with a
  candidate is replaced, including a value loaded from the configuration or
  imported metadata, while a field with no candidate keeps its value. A found
  date switches the date control to **Specify**, and when no page in range has
  OCR text the fields are left unchanged and the user is told so. Suggested
  values join the autocompletion history only when the document is saved. This
  adds the `dateparser` runtime dependency (`python3-dateparser`).


## 4.2.0 (2026-12-19)

* Dragging a page in the thumbnail panel now moves the page you grabbed, even
  when another page is highlighted, instead of moving the highlighted page.
  The internal drag payload is no longer text, so dropping over the page-number
  field reorders that row instead of pasting payload text into the number. A
  page dragged further down now lands immediately after the row under the
  pointer instead of one row past it.
* Dragging a page in the thumbnail panel now shows a green insertion line at
  the gap where the page will land. The line marks the gap before or after the
  row under the pointer, and after the last row when the pages will be
  appended. It is hidden when the pointer leaves the list or the drag ends,
  and file drags do not show it.
* Scan options that report more than one value, such as a gamma table, now
  appear as a disabled row showing how many values the option holds. The
  scanner binding cannot read or write those tables, so the old editable
  control could send a single value with the rest of its buffer
  uninitialised. A saved value for such an option is ignored and dropped.
* Reloading the scanner options now refreshes every scalar control's range,
  choices, displayed value and sensitivity. The refresh was skipped for all
  real options because the descriptor size was read as a value count instead
  of a size in bytes.
* Undoing an edit and then making another now removes the page versions and
  images that only the discarded redo history used. Reopening a session also
  removes any such rows left by earlier versions, so session files no longer
  grow with edits that were undone and replaced. Pages still needed by an
  older undo step are kept.
* A new **Tools → Auto-rotate** action uprights the selected pages by
  detecting their quarter-turn orientation with Tesseract's orientation and
  script detection. Only pages whose orientation is confident are rotated;
  the rest are left unchanged and reported. Rotating a page now also rotates
  its OCR text layer, so a manual rotation no longer leaves the text
  misaligned. A new **Auto-rotate pages** scan option runs the same check
  after the configured rotation and before clean-up, user-defined tools and
  OCR. The action and the scan option are disabled when the Tesseract `osd`
  language data is missing, and startup warns about the missing data.
* The Fedora 43/44/45 and openSUSE Leap 16.0/Tumbleweed RPM release archives
  now include a locally built `jbig2enc` encoder, so lossless JBIG2 PDF
  compression works without building the encoder separately.
* Updated German translation thanks to Martin Butter


## 4.1.1 (2026-12-13)

* Changing the scan source no longer aborts the scan-option reload when the
  scanner marks a source-specific option inactive. Python-SANE raises an
  error if the value of an inactive option is read, and some scanners, such
  as the Ricoh SP C261SFNw, mark `adf-justification-x` as inactive once the
  ADF is selected. The inactive option is now left unread and its widget
  stays disabled, so the remaining scan options still refresh normally.
* Selecting a page no longer raises a `TypeError` on GTK 4.12 and newer, so
  the selected page is displayed again. The thumbnail list and headed lists
  now call the scrolling method belonging to the widget that renders them;
  toolkits before GTK 4.12 keep the adjustment-based fallback. Closes #121
* Renumbering pages after a delete, insert, paste, reorder or number edit now
  updates the numbers shown next to the thumbnails immediately. The page-number
  list stopped repainting those cells when the list widgets were migrated to
  `Gtk.ListView`, so the numbers could disagree with the page order until the
  document was reopened.
* Dragging a page or a selection in the thumbnail panel with **Ctrl** held now
  copies the pages at the drop position instead of moving them. The originals
  stay in place, the copies are selected, and **Undo** removes them in a single
  step. A plain drag still reorders the pages in place.
* DjVu text layers, annotation layers and metadata are now written as UTF-8,
  so non-ASCII text such as accented or Cyrillic characters survives the save
  regardless of the system locale. Embedding a layer can now be cancelled, and
  an interrupted save is reported as cancelled rather than as an error. A
  failed embedding aborts the save with a message naming the layer and the
  `djvused` error instead of silently omitting the layer.
* The image-view and thumbnail right-click menus are now standard GTK4 menu
  popovers instead of panels of buttons. Commands are grouped into sections,
  the active tool is shown as a checked radio item, keyboard mnemonics and
  shortcuts are displayed, and each item follows the availability of its
  action. The menus still open at the pointer and stay on screen.
* Autocompletion in the save dialog's Title, Author, Subject and Keywords
  fields shows its suggestion popup again. The popup was gated on the entry
  itself having focus, but GTK 4 gives a `Gtk.Entry`'s keyboard focus to an
  internal child, so the list was never presented. The popup no longer takes
  the keyboard focus, so typing continues while it is open. Saved suggestions
  that are empty strings are also dropped instead of appearing as blank rows.
* The same metadata fields complete inline again. As you type, the rest of the
  best-matching previously used value is filled in and selected: Enter or
  leaving the field keeps it, Escape removes it, and typing replaces it. A
  value the dialog loads from the configuration is left alone.
* The scan profile editor now shows each saved option with its current value.
  Backend values are formatted for the option type: On/Off for booleans,
  locale-aware numbers with their unit, translated driver strings, and
  comma-separated lists. Frontend options use readable labels such as
  **Paper size** and **Number of pages**, and their named values such as
  **Manual** and **Scan all pages**. The values are read-only, and options can
  still be removed. Rows are aligned in columns with the remove control at the
  trailing edge, and a profile that refers to an option the current scanner no
  longer offers now opens instead of failing.
* The scan-profile selector now shows a **No profile** row and returns to it
  when a scan option changes or the scanner options reload. Previously the
  selector kept showing the old profile name after the profile had been
  cleared, and choosing that same profile again could not re-apply it.


## 4.1.0 (2026-12-05)

* The configuration file can now be chosen with `--config-file <path>`, so a
  packaged installation, a source checkout and a test configuration can each
  keep their own settings. A leading `~` is expanded and a relative path is
  resolved against the current directory. The selected file is created if it
  does not exist, and a missing parent directory is reported as an error. The
  backup of an unreadable file is written next to the selected file, and the
  legacy `gscan2pdfrc` import applies only to the default location.
* Low-colour colour pages, such as forms printed in one or two spot colours
  with black type and pen marks, are now saved as indexed-palette Flate images
  when that is smaller than JPEG under **Automatic** compression. The palette
  keeps distinct spot colours, is capped at 16 colours, and uses a 1- or 2-bit
  index when the page has only two or four colours. A page with 16 or fewer
  distinct colours also falls back to JPEG when that is smaller.
  Continuous-tone photographs and pages with a photographic inset still use
  JPEG, a page already reduced to a palette is passed through unchanged,
  downsampling keeps the page's own colour count, and the 2 GiB save estimate
  uses the encoded palette size. On a scanned 300 dpi business form this
  reduces a 595 KB JPEG page to about 176 KB in the final PDF/A.
* **Tools → Reduce Colours** reduces the selected or all pages to a chosen
  number of colours from 2 to 16 (default 16). The reduction is destructive
  but undoable as one step, keeps the text layer and annotations, and skips
  transparent, CMYK and bilevel pages. The reduced page is stored as a palette
  PNG, so the result survives a session reload and is embedded without further
  loss. Fewer colours make smaller PDFs; 2, 4 and 16 are the efficient
  choices. Significant spot colours, such as a small logo or stamp, are
  reserved in the palette instead of being mapped to grey; paper and dark ink
  take priority at the lowest colour counts. Automatic palette compression
  applies the same reservation and falls back to JPEG when no palette size up
  to 16 can hold every spot colour or when the palette stream is larger.
  **Brightness / Contrast** and **Unsharp Mask** now accept palette and
  bilevel pages by converting them to RGB first.
* The optional `--log` file is now compressed to gzip (`log.gz`) instead of
  xz on exit, so it can be attached directly to a GitHub issue. The logging
  handlers are now closed before compression, so the archive always contains
  the last records and the plain file is removed reliably.
* Interlingue translation thanks to Silvara
* Updated Russian translation thanks to Silvara


## 4.0.5 (2026-11-28)

* Dragging a page in the thumbnail panel to reorder it no longer crashes the
  application. The crash was a native segfault in GTK's drop-highlight
  drawing, triggered on every supported GTK version because the thumbnail
  list arms the highlight with its own drag-and-drop; the temporary
  drop-position line is therefore no longer drawn while dragging. Reordering
  still works (pages reorder on drop, the moved pages stay selected) and
  **Undo** restores the previous order in a single step.
* Dragging a page now shows its thumbnail as the drag icon instead of the
  literal internal payload text `scantpaper-rows`. The text was GTK 4's default
  icon for the string payload; a transparent fallback is used when the page has
  no thumbnail, so the payload is never shown.
* Right-clicking the image view or the thumbnail panel opens its context
  menu at the pointer again, as on GTK3. The GTK4 port had shown these menus
  pinned to the window's top-left corner; they now anchor to the cursor (or
  as close as the screen edge allows), and right-clicking again while a menu
  is open moves it to the new pointer position instead of leaving it in
  place.
* The "Really cache libusb device names?" question now appears only when a
  freshly scanned device list that contains a libusb name is about to be
  cached. Reusing an existing cache starts without the question, so a network
  scanner whose libusb address changes only occasionally no longer asks on
  every start. Confirming can also select **Don't ask again** to cache later
  lists silently; declining still disables **Cache device list**. The
  suppressed warning can be re-enabled with `warn-libusb-cache` in
  `~/.config/scantpaperrc`.
* A translation that marks a keyboard mnemonic with `_` now shows the marked
  character underlined instead of a literal underscore. This affects the
  buttons in the two view toolbars and the **Save**, **Edit** and **Delete**
  buttons in the scan-profile row, whose labels come from the catalogs; no
  translated text changes, only how its marker is rendered.
* Upgrading an openSUSE RPM now leaves the new version's metadata
  discoverable: the package owns its version-named `*.dist-info` directory,
  so the previous release's empty directory is removed. The application also
  recovers the real version when an empty stale directory is present, instead
  of exiting with
  `TypeError: can only concatenate str (not "NoneType") to str` before the
  window opens. A prior openSUSE upgrade can leave such a directory behind;
  remove it with the `find ... -empty -delete` command in the installation
  notes.
* Updated German translation thanks to Martin Butter
* The German and Spanish translations now cover every shipped string, including
  counted forms.
* Updated Basque, Brazilian Portuguese, Catalan, Croatian, Czech, Danish,
  Dutch, Finnish, French, Galician, Greek, Hebrew, Hungarian, Italian,
  Japanese, Korean, Norwegian Bokmål, Occitan, Persian, Polish,
  Portuguese, Russian, Simplified Chinese, Slovak, Slovenian, Swedish,
  Traditional Chinese, Turkish & Ukrainian translations
* The AppStream metainfo and desktop entry are now translated from the
  approved catalogs at build time. Their inline `xml:lang` and `Comment[xx]`
  translations moved into the catalogs (the existing Czech metainfo and
  German/French/Russian desktop text is kept), so the metadata follows the
  same approval ledger as the application and can no longer go stale.


## 4.0.4 (2026-11-14)

* Cancelling a PDF save now stops the save even when the pages have already
  been assembled: a cancel issued while the text layer is being embedded, the
  pages are being JBIG2-converted, or the PDF finalized no longer lets the
  save finish. The interrupted save is reported as cancelled rather than as an
  error, so the progress bar disappears without a spurious error dialog, and
  the document stays usable (a later save works normally).
* Cancelling a multi-page or multi-file import no longer shows an empty error
  dialog. An interrupted background job is now reported as cancelled rather
  than as an error, so cancelling an import leaves the pages imported before
  the cancel in the document.
* Words containing a typographic ligature, such as `ff`, stay searchable on
  every supported distribution. Ghostscript 10.06, shipped by Ubuntu 26.04,
  dropped the multi-character `ToUnicode` mapping of a shaped ligature during
  the PDF/A conversion, so extracting the text lost the whole word. The
  invisible text layer is now rendered without ligature substitutions, so
  every character keeps its own mapping.
* Scanning with a bilevel backend default no longer stores the page as
  grayscale. Some backends default to a bilevel mode such as Lineart (on the
  fujitsu backend, for instance), but the 1-bit check only considered the
  modes chosen in the scan dialog, so leaving the default untouched kept the
  delivered 8-bit frame as grayscale and saved it with **Automatic** as a
  larger Flate image. The check now uses the mode and depth the scanner
  actually reports, so such a page is converted to black-and-white and saved
  as Group 4, exactly like an explicit 1-bit request. A scan option that is
  missing or inactive still leaves a deeper frame untouched.
* Bilevel pages saved as Group 4 now keep that encoding on every supported
  distribution. Ghostscript 10.06, shipped by Ubuntu 26.04, rewrote 1-bit
  images as Flate during the PDF/A conversion even though scantpaper asked
  for lossless handling. The saved PDF is re-encoded as CCITT Group 4 after
  the text layer is embedded, including images that the converter inlined,
  so the encoding selected by **Automatic** or **G4** is preserved.
* Saving with **Downsample** now completes on every supported distribution.
  The Ubuntu builds of Pillow 12.1 and 12.3, shipped by 26.04 and 26.10,
  carry a bad backport of an upstream Pillow commit which makes
  nearest-neighbour resampling fail, so bilevel and palette pages stopped
  the save with an error. The unpatched PyPI builds of the same versions are
  unaffected. Bilevel pages are now averaged and thresholded back to one
  bit, and palette pages are resampled in their true colours, so the save
  finishes and the output is the same on every series.
* Text fields now keep their standard editing shortcuts. When the text-layer
  editor has focus, `Ctrl+X`, `Ctrl+C`, `Ctrl+V`, `Ctrl+A`, `Ctrl+Z`,
  `Ctrl+Shift+Z`, `+` and `-` edit the text instead of acting on pages or
  zooming the image. Page and zoom shortcuts still work when focus is outside
  a text field, and the mouse wheel continues to zoom.
* Focusing a slice in the text or annotation editor now puts keyboard focus in
  its text control and selects the slice text. Pressing Delete therefore clears
  the OCR text instead of deleting the page, and typing replaces the selected
  text. Page deletion with Delete still works from the page list.
* Saving a scan profile works again. The GTK4 port built the profile naming
  dialog with a positional title, which GTK4 rejects, so the save button in the
  **Scan profiles** frame did nothing. Profiles can now be named, listed and
  reused across sessions.
* The scan profile buttons now show **Save**, **Edit** and **Delete**, and the
  icon-only buttons in the scan and preferences dialogs explain themselves with
  a tooltip and an accessible name. The buttons use symbolic icon names, so
  they render under Adwaita as well as desktop themes, and the Edit button no
  longer shows a broken-image placeholder.
* GitHub releases now group the RPMs into one `.tar.gz` per target
  (`fedora-43`, `fedora-44`, `opensuse-leap-16.0` and
  `opensuse-tumbleweed`) instead of publishing every RPM separately. The
  release page explains which archive to download and how to install it, and
  each archive contains the complete runtime set, `SHA256SUMS` and
  `INSTALL.txt`. Fedora `-debuginfo` and `-debugsource` packages are no
  longer published. The `.deb` and wheel remain single files.
* The Fedora RPM now requires `gtk4` and `gobject-introspection`. The Python
  metadata pulled the GObject bindings but not the Gtk and cairo typelibs, so
  a fresh install could fail to start with `Namespace Gtk not available`.


## 4.0.3 (2026-11-07)

* **File → Import hOCR…** applies a saved hOCR file to the selected pages or
  all pages. Pages are matched in order and each page box must match the
  target page's pixel size within one pixel; only the text layer is replaced,
  as one undo step. A rejected import shows the page count, dimensions, or
  parse reason instead of an empty error message. Images and annotations are
  untouched. Pages without OCR are now included in a multi-page hOCR save as
  empty page boxes, so they keep their position and round-trip as pages with
  no text. This lets corrected OCR be restored after rebuilding a session
  from the original images.
* Restoring a crashed session now copies its snapshot into the current
  temporary session and removes the snapshot once the pages are available. A
  restored session is therefore removed on a normal exit instead of being
  offered again on every start. A failed restore leaves the snapshot intact.
* The crashed-session picker now offers **Discard** as well as **Restore** and
  **Cancel**. **File → Open crashed session** opens the same picker instead of
  a folder chooser that could not select the `.sdb` file. Sessions in use by
  another instance are skipped without blocking startup.
* The Messages dialog no longer clips its global "Don't show this message
  again" label and checkbox. The control now sits in a fixed row below the
  message list and above the buttons, so it stays visible however many messages
  there are, and the list uses the dialog's spare height while each message row
  keeps its natural height. The columns and rows are now separated by the same
  spacing used elsewhere in the dialog, so headers, message cells, and hide
  checkboxes no longer touch. A message without a page number leaves its Page
  cell empty instead of showing "None".
* Closing the Messages dialog with Escape or the window close control now
  returns to the caller instead of leaving it waiting. Message text is a
  selectable label rather than a focusable text view, which avoids a segfault
  in the GTK4 IBus input-method module when the dialog is closed.
* The text-layer and annotation canvases now follow the active Pan, Select or
  Select & Pan tool, so each tool behaves the same in the image and in a layer
  pane. Pan pans with the left button, Select selects with the left button, and
  Select & Pan selects with the left button and pans with the middle button.
  The middle button no longer pans while Pan or Select is active, and the
  pointer shows a grab hand or crosshair to match the active tool.
* Focusing a slice while editing the text or annotation layer now zooms so
  its line is drawn at a consistent, comfortable reading size instead of a
  fixed fraction of the pane. Short and long words from the same line look
  alike, and a long word still fits with a margin around it. A **Focus zoom**
  control beside the navigation buttons adjusts that size in 5% steps from
  50% to 200% (default 100%); it applies live, **Reset** returns it to 100%,
  and the chosen level is remembered across restarts for both layers.
* The control bar below the text or annotation editor now always keeps only
  its minimum height. At startup the scanner-detection progress bar disappears
  once detection finishes, and the space it released used to enlarge the edit
  bar; the view now keeps that space. In a vertical split the image and the
  layer canvas each take half of it.
* A word added manually inside an existing OCR paragraph's bounding box, but
  outside its lines, is now included in the saved PDF's searchable text layer.
  The exporter gives such words the synthetic OCR line the PDF renderer
  requires, so words added after importing an old hOCR layer no longer
  disappear from the output.
* **Scan** now remembers a click made while scan options are still being
  applied and starts the scan as soon as the apply finishes, instead of
  dropping the click and making the user click again. The focus-zoom popover
  also closes when its layer control bar is hidden, so switching layers and
  coming back no longer needs an extra click to open it.
* Pressing or dragging in the image view while no page is displayed no longer
  raises a `TypeError`. Select and Select & Pan now ignore input with no image
  and leave no partial gesture, so the first selection after a page appears
  starts where the user pressed.
* The layer control bar now appears and disappears immediately with its layer,
  without waiting for a window resize. It has a fixed height instead of sitting
  behind a draggable divider, so the image or split view always keeps all the
  remaining vertical space and returning to the Image tab reclaims the bar's
  space at once.
* **Device blacklist** now works as its hint says. The value is matched
  case-insensitively against the label shown in the Device list and the
  backend name, so `CameraA` hides a camera that SANE offers as a scanner.
  A **Blacklist this device** button hides the selected device in one click,
  cached device lists are filtered without a rescan, and a pattern that hides
  every device reports that no devices were found instead of crashing. The
  preference now explains what it matches and gives an example.
* The image selection can now be cleared explicitly with **View → Clear image
  selection**, a toolbar button next to the selection tools, or Escape.
  Clearing removes the rectangle instead of collapsing it to a zero-size
  selection, so **Add** is disabled and **Crop** reports no region; navigating
  to another page keeps it cleared.


## 4.0.2 (2026-10-31)

* Fix a start-up warning for legacy boolean settings such as
  `post_save_hook` that gscan2pdf 2.x stored as an empty string for false.
  The value is now corrected and logged instead of being reported on every
  start, and the corrected `false` is written back on exit.
* A scan batch that ends because the document feeder is empty is no longer
  logged as an error with a traceback. An empty feeder is the normal end of a
  batch, so it is now recorded at INFO level; genuine scan errors still log at
  ERROR with their traceback.
* A saved PDF no longer silently re-encodes a lossless page image as JPEG
  during the PDF/A conversion. When the "Flate" option is used, or "G4" (or
  Automatic resolves a page to Group 4 or Flate), the image now stays Flate or
  Group 4 in the final file, on every supported OCRmyPDF version. A save whose
  pages are all JPEG keeps them as JPEG, so an already-lossy document is not
  inflated.
* A posterised grayscale page - a scan whose pixels use only a few distinct
  intensity levels, such as a document with a half-tone or line-art picture -
  is now stored and saved losslessly. On import it is kept as PNG instead of
  being re-encoded to JPEG, and "Automatic" PDF compression writes it with
  lossless Flate rather than JPEG. JPEG's transform assumes smooth tone, so for
  these pages it both smeared the levels and produced a larger file; the same
  8-level page now saves smaller and without loss. Genuinely continuous-tone
  grayscale and colour pages still use JPEG.
* The misleading "None" option is gone from the PDF compression menu. It never
  produced uncompressed output: it resolved to exactly the same lossless Flate
  stream as the "Flate" option, so it promised something it did not deliver. A
  configuration that had selected it now loads as "Flate", keeping the same
  output with an honest label.
* The OCR "Advanced Tesseract engine parameters" field now says what it wants:
  engine parameters in `name=value` form - the values of tesseract's `-c`
  option - not command-line options. A pasted option such as `--user-words` or
  `--dpi` is refused with the equivalent parameter named (`user_words_file`,
  `user_defined_dpi`), and a leading `-c` is accepted so a line copied from
  tesseract's documentation works. A `user_words_file` or `user_patterns_file`
  that does not exist or cannot be read is reported before OCR starts instead
  of failing silently, and the resolved paths that will be applied are written
  to the log.
* The OCR settings now include a **Page segmentation mode** and an **OCR engine
  mode** selector, alongside the language. The segmentation mode tells
  tesseract how to lay out the page (Automatic, Single column, Single block,
  Single line, Single word, Single character, Sparse text, or Raw line), and
  the engine mode chooses the engine (Default, LSTM only, Legacy, or
  Combined). Both default to the previous behaviour and are stored with the
  other OCR options. Choosing an engine mode the installed language data
  cannot provide no longer fails with a misleading "invalid tessdata path";
  the error names the engine mode instead. Because these two modes are set by
  the new controls, `tessedit_pageseg_mode` and `tessedit_ocr_engine_mode` are
  now rejected in the advanced field with a message pointing to the controls.
* Fixed about dialog
* The OCR options now include a **Tessdata directory** control, so a
  `tessdata_best`, `tessdata_fast`, or per-user language data set can be
  chosen without replacing the system models or exporting `TESSDATA_PREFIX`
  before launch. Leave it empty for the automatic directory; **Browse** picks
  a folder and **Default** clears the choice. The directory is resolved as the
  chosen path first, then `TESSDATA_PREFIX`, then the system default, and it
  must directly contain `.traineddata` files. A `TESSDATA_PREFIX` that names a
  broad parent such as `/usr/share` is now rejected with an explanatory error
  instead of making tesseract search the whole tree and hang while listing
  languages. Changing the directory rebuilds the language list and keeps the
  current language, marked "(not installed)" when the new directory lacks it.
  The selection is stored with the other OCR options. Tesseract 3's removed
  `m_data_sub_dir` parameter remains rejected.
* The OCR **Advanced Tesseract engine parameters** field and the text-layer
  editor now let **Tab** move focus to the next control, so OK (or Scan) stays
  reachable without the mouse; **Ctrl+Tab** and **Ctrl+Shift+Tab** move focus
  forward and backward. A literal tab character is no longer entered in these
  fields.
* The OCR dialog now returns to the height it had before the **Advanced
  Tesseract engine parameters** expander was opened when that expander is
  collapsed. The **Page Range** frame also keeps its natural height instead of
  stretching to fill surplus window height in any dialog that shows it.
* Rows in the scan, Clean up and Preferences dialogs now keep the height their
  content needs when the window is taller than the page. The surplus appears
  as empty space below the last row instead of stretching a frame, a checkbox,
  or a label-and-control row. This keeps the scan **# Pages** and **Source
  document** frames, the rotation controls, the Clean up options and the
  Preferences **General options** page at their natural heights.
* Dialog content no longer runs flush against the window edge, and rows are no
  longer packed together. GTK4 dropped the content-area inset that GTK3 derived
  from the theme, and a box's spacing now defaults to zero, so every dialog sets
  a consistent inset and spacing - including the ones opened from the Tools menu
  and the ones built directly on `Gtk.Dialog`.
* Dialog action buttons no longer touch each other or the window edge. GTK3's
  theme supplied the action area's button spacing and border; GTK4's action
  area is a plain box with zero spacing, so the app now applies a consistent
  inset and gap to every dialog with separate action buttons, including file
  choosers. A message dialog keeps its joined button bar.
* Clicking a word in the text or annotation layer now selects the word under the
  pointer on HiDPI displays and on pages whose horizontal and vertical
  resolutions differ. The click was mapped with an older transform than the one
  the layer is drawn with, so it could land on a neighbouring word or on the
  page, and a correction only began after clicking several times.
* A PDF whose text layer mixes upright and rotated slices now saves every word
  at its own size, so searching a word highlights the word found rather than a
  large surrounding block. A single tall rotated slice used to widen the
  grouping tolerance for the whole flat layer, which merged upright words from
  different rows into one oversized line and made the renderer draw them at that
  line's scale.
* The scan dialog now opens with every saved postprocessing setting. A saved
  alternate-rotation, image clean-up or user-defined-tool setting, a missing
  clean-up tool, or an empty user-defined-tool list no longer raises a
  `TypeError` while the dialog is being built. Applying Preferences after
  removing the last tool also leaves an open scan dialog usable.
* Restoring an empty crashed session no longer fails on the first scan with
  an internal error. It opens as a usable empty document, and the imported
  page becomes its first undo step. Reopening a session whose latest action
  removed every page now stays empty instead of showing the deleted pages
  again; undo still brings them back.
* Selecting a flatbed source now starts **# Pages** at one page instead of
  inheriting the ADF `All` default. An unbounded flatbed batch is only
  possible after choosing `All` explicitly, and the dialog warns that
  scanning continues until cancelled.
* Cancelling a scan between pages no longer queues the next page. If the
  scanner does not respond to cancel, scantpaper reports the failure and
  rebuilds the device session for the next scan; a device still held by the
  operating system is reported as busy instead of leaving the application
  unable to scan.
* The Debian package attached to the GitHub release is now built from
  `packaging/debian/`, which is kept in the repository and rendered from the
  selected git revision, instead of the workflow writing the packaging files
  itself. Its version is `<version>-0.<commit-count>.g<short-sha>`, so it
  sorts above earlier snapshots and below the Debian package for the same
  release. It is built, linted and tested on Debian unstable before it is
  published.
* The Debian and Ubuntu packaging steps are scripted: `dev/sync_salsa.py`
  copies the shared packaging into the salsa checkout and drafts the
  changelog, and `dev/build_ppa.py` builds the per-series PPA source packages
  from `packaging/ubuntu/suites.toml`. Signing and uploads remain manual.


## 4.0.1 (2026-10-25)

* The selection rectangle is visible again when dragging a selection on the
  Image tab or in a text layer/annotations pane. After the move to GTK4 the
  selection is painted with the `.rubberband` style class, which GTK4's
  default stylesheet leaves unstyled, so the box was invisible; scantpaper
  now ships its own default `.rubberband` rule that follows the active GTK
  theme, so the selection shows up out of the box. A user `.rubberband` rule
  in `~/.config/gtk-4.0/gtk.css` still overrides the default (see the FAQ).
* Restore middle-click panning after the GTK4 migration


## 4.0.0 (2026-10-24)

* Migrated Gtk3->4
* User-defined tools can now process all selected pages in a single
  invocation: tick "Process selected pages at once" in the user-defined tools
  dialog and `%i` expands to every page's working file, space-separated, so a
  tool that edits in place (e.g. `mogrify -negate %i`) handles the whole
  selection in one run. Only the pages whose file actually changed are
  replaced, and the whole batch is a single undo step (one Undo restores every
  page). `%o` and `%r` are not available in batch mode, so a tool that uses
  them still runs one page at a time.
* Saving a PDF with the "JBIG2" compression option now encodes greyscale and
  colour pages with JBIG2 as well, by thresholding them to black-and-white
  first, exactly as the "G4" option does. Previously such pages were silently
  embedded as JPEG, so a JBIG2 save of a non-black-and-white document could
  be much larger than expected. Pages with transparency keep lossless Flate
  encoding.
* When the scan options request 1-bit output - a 1-bit depth, or a
  bilevel scan mode such as Lineart - delivered pages are now checked
  against that request. Bilevel transfers always arrive as 8-bit
  grayscale, because the SANE front-end expands them even when the
  driver sends 1-bit data; such pages are now converted to
  black-and-white at scan time with the colour-aware Threshold
  semantics and value, a notice is shown in the progress bar, and a
  warning is logged. Previously the pages stayed grayscale, so saving
  with "Automatic" PDF compression embedded them as JPEG instead of
  Group 4 or JBIG2.
* Rotated text slices are now rendered at their angle in saved PDFs. The
  effective angle is written to the OCR line that OCRmyPDF reads, mixed-angle
  lines are split, and manually added vertical words no longer spill down the
  page as oversized horizontal text. The minimum OCRmyPDF version is now
  16.10.0, the first release that honours the hOCR text angle.
* Long OCR and processing batches no longer run out of file descriptors.
  Each completed background request now closes its PID file immediately
  instead of waiting for a full garbage-collection pass. A PID-file failure
  is also reported through the normal error dialog with the original
  operating-system error, rather than being masked by a callback-signature
  `TypeError`.
* OCR can now recognise several languages at once. In the scan window and the
  **Tools → OCR** dialog, pick a primary language and tick additional
  languages in the popover; they are stored as a `+`-joined list (for example
  `deu+eng`) with the primary first. An **Advanced Tesseract options** field
  accepts one `name=value` engine variable per line, such as a user word list
  (`user_words_file=/home/me/words.txt`); these are applied when the engine is
  initialised and invalid options are reported before any page is modified.
  A stored language that is no longer installed is shown as "(not installed)"
  and blocks OCR instead of being silently replaced.
* The Fedora and openSUSE RPM specs are now templates rendered at build time
  from the selected git revision. The package version and source archive match
  the release, a build is reproducible from `source_ref`, and the
  `0.<commit-count>.g<sha>` RPM release keeps upstream builds below
  distribution packages without an `Epoch`.
* Saving a PDF now processes one page at a time and page images are decoded
  on demand, so a document with many high-resolution pages no longer keeps
  every decoded page in memory at once. Previously a save decoded and held
  every page (roughly 66 MB per page), so a 330-page scan could exhaust the
  process's memory and be killed; such documents now save within a single
  page's working set.


## 3.0.24 (2026-10-17)

* OCR text is now aligned to its baseline instead of being vertically
  centred in each bounding box, so words with and without descenders line
  up correctly with the scanned image.
* hOCR font metrics (x_size, x_height, x_ascenders, x_descenders,
  x_fsize) are now preserved when loading and saving documents.
* A horizontal or vertical split view is now shown on startup and the
  imported image appears immediately, instead of the split panes never being
  attached (the tabbed view stayed in place) so the image only appeared after
  cycling through the view modes. The split divider's position is remembered
  across sessions.
* "Clear OCR" no longer fails with an internal error. It now removes the
  OCR text layer from every selected page, saves the change so it survives a
  reload, and makes clearing several pages at once a single undoable step
  (one Undo restores all of them).
* Saving a PDF with "Automatic" compression now produces much smaller files
  for the same scan: bilevel pages are encoded as CCITT Group 4, pages with
  transparency use lossless Flate, and colour/grayscale pages use JPEG.
* The JPEG quality setting in the Save dialog now affects PDF output, so
  lowering it reduces the file size. An imported JPEG saved with "Automatic"
  compression is still embedded unchanged.
* The Save dialog gained two new PDF compression choices: "JPEG 2000" for
  smaller continuous-tone images and, when the `jbig2` program is installed,
  "JBIG2" for roughly half-size bilevel (black-and-white) pages. Both are
  opt-in; "Automatic" behaves as before.
* A new "Bilevel compression" preference (Edit → Preferences) chooses the
  codec "Automatic" uses for black-and-white pages: CCITT Group 4 (the
  default) or JBIG2 when the encoder is available. It leaves colour and
  transparent pages unaffected.
* The PDF "Compression" menu no longer offers "LZW" or "G3". Both were
  misleading: "LZW" always produced the same Flate output as the "Flate"
  option, and "G3" produced CCITT Group 4 like the "G4" option. A saved
  preference for one of the removed options keeps its output (Flate or
  Group 4) automatically.
* Text you add manually to the OCR text layer (drawing a rectangle and typing
  a word) is now included in the text layer of the saved PDF. Previously such
  manually added words were silently dropped, so the saved PDF's searchable
  text contained only the automatic OCR output.
* You can now draw the first selection rectangle in a layer pane (text layer
  or annotations) on a page that has not been OCRed, or whose layer is empty,
  so a text layer can be started by hand before OCR is ever run. Previously
  drawing was disabled until the pane already had a layer, which only OCR (or
  a prior slice) could provide.
* A focused OCR text slice can now be rotated 90 degrees clockwise or
  anticlockwise from the text layer controls, so vertical text (e.g. rotated
  index columns) that tesseract read wrongly can be authored by hand: the
  corrected glyphs are drawn and saved at the rotated angle, and the box
  itself stays axis-aligned. Slices added while a slice is rotated inherit
  that rotation, letting you type a run of vertical text in one go.
* Reversed the order of the rotate controls, both for the page rotate icons in
  the toolbar and for the text in the layer editor.
* A word you add to the OCR text layer is now oriented automatically from the
  rectangle you draw: a tall, narrow selection becomes vertical text and a
  wide, short one stays upright, so a box drawn for a vertical column renders
  legibly instead of as shrunken horizontal text. This also applies to the
  first slice that creates a new text layer and to duplicated slices, unless a
  rotation is already inherited.
* The selection rectangle now stays aligned between the image and text
  windows in a split view at every zoom level, and when the scan has a
  non-square resolution or the display uses HiDPI scaling. Previously the
  rectangle in the text window drifted out of alignment as you zoomed in or out.
* The text layer's sort criteria now takes effect as soon as you enter the
  editor. Previously it was shown as "Sort by confidence" but navigation
  actually went by position until you changed the selection and changed it
  back; now the selected order is applied immediately, so the first entry
  navigates the way the control says.
* Accepting a correction in the text layer editor now moves on to the next
  slice in the current sort order, instead of staying on the one you just
  corrected. In a confidence-sorted pass this walks from the least to the
  most confident text automatically, so you no longer have to re-select the
  next slice after every fix. Correcting the final slice keeps it focused.


## 3.0.23 (2026-10-11)

* The "+" (Add) control in the text layer and annotations editor is now
  disabled until a rectangle has been drawn or selected, and shows a tooltip
  explaining that one is needed, instead of silently doing nothing or placing
  a box at an unpredictable position.
* You can now draw the selection rectangle directly in the text layer or
  annotations pane, as well as on the image. A single rectangle is shared
  between the image and the layer panes, so adding or correcting a slice no
  longer requires drawing it on the image tab first.
* The selection rectangle is no longer remembered across application launches.
  A stale selection from a previous session is no longer drawn over a freshly
  opened document, so you can start selecting immediately instead of having to
  clear a leftover box first. The selection still persists while you work,
  e.g. across page changes, within a session.
* Cropping no longer fails with a confusing internal error when the selection
  is invalid (e.g. has zero or negative width). An empty or corrupted
  selection is rejected with a clear message instead of leaving the page
  unchanged mid-operation.
* A page that no longer exists in the document (for example one lost after an
  interrupted scan) is now removed from the page list the first time it fails
  to load, instead of being reported as missing on every display. The view
  shows a valid page (or clears if none remain), and the remaining pages are
  renumbered to stay consecutive.
* Fix error preventing running OCR from Tools menu


## 3.0.22 (2026-10-10)

* Optimize page display: creating a page pixbuf now uses pixel data directly
  instead of encoding the full-resolution image as a PNG to a temporary file,
  dramatically speeding up page switching for large color scans.
* Fix saving a session (SDB) - selecting "scantpaper session" in the Save
  dialog now actually saves the full session database to the chosen location
  so it can be reopened and work resumed later.
* Reopened `.sdb` sessions are now edited in place, as intended: the opened
  file is the working session and keeps your edits. Crash recovery no longer
  offers a stale snapshot of it, and saving or reopening a session no longer
  triggers an unsaved-pages warning on quit.
* Allow the "Alternate rotation every 2nd page" toggle to be used with
  one-page-at-a-time flatbed scans (no scanner hardware button). Parity persists
  across consecutive scans until the toggle is explicitly turned off.
* Fix text-layer and annotation corrections not being undoable. Accepting,
  adding, duplicating or deleting a word or annotation is now a real undo
  step: one Undo brings the box back, one Redo re-applies the edit, and the
  page repaints with the restored layer. Previously Undo only reset the view.
* Editing a page's text, annotations or resolution now marks it unsaved
  again, so quitting after the edit offers to save it; undoing the edit
  restores the page's earlier saved/unsaved state.
* Undo a resolution change applied to several pages from the Properties
  dialog in a single step, instead of one undo per page.
* Fix the text-layer and annotation editor keeping a box selected from the
  old page after switching pages, so a following accept or delete can no
  longer act on a stale box.


## 3.0.21 (2026-10-04)

* Undo and redo now treat an operation applied to several pages at once
  (e.g. rotating or cropping a selection) as a single step: one Undo reverts
  every affected page together, and one Redo re-applies the whole operation,
  instead of requiring one undo per page.
* No longer log a spurious "unable to use None for temporary storage" warning
  when no temporary directory has been configured; the system default is used
  silently, and the warning is only shown when a configured directory has to
  be replaced.
* Fix the selection rectangle disappearing when moving between pages: it is
  now re-applied against the full-resolution page image, so it stays visible
  (bounded to each page) and you can preview where a crop will land before
  applying it.
* Fix cancelling a scan sometimes appearing to do nothing. The application
  could be left showing the job as still running, never reporting that it had
  finished or been cancelled, with no way out of that state but closing the
  window. A progress update that fails is now reported as an error instead,
  and cancelling always completes.
* Fix PDFs imported from another PDF (or any page whose text layer has no
  paragraph or line grouping) losing their searchable text layer when saved:
  the saved PDF now embeds an extractable, searchable text layer again instead
  of a blank one. Previously such pages saved with no usable text at all.
* Fix deleting a box in the text layer or annotations window not removing its
  text from the saved PDF/DjVu. Deletions now remove the word from the stored
  text layer, including when the last word of a line, paragraph or column is
  removed, while the page keeps its own geometry.
* Fix a corrected box still being drawn with its old text. The page now
  repaints with the corrected text, and the corrected text is the one written to
  the saved output.
* Fix emptying a box being rejected and springing back to its previous text.
  Clearing a box's text and accepting now deletes the box and moves the
  editor on to the next one, in both the text layer and the annotations window.
* Fix the published openSUSE Leap 16 RPMs not installing. The package names
  now follow the distribution's own `python313-*` scheme, so the artifact
  filenames changed: `python3-sane`, `python3-tesserocr`, `python3-cysignals`,
  `python3-iso639`, `python3-pdfminer.six`, `python3-img2pdf`,
  `python3-ocrmypdf`, `python3-setuptools-scm` and `python3-hatch-vcs` are now
  `python313-sane`, `python313-tesserocr`, `python313-cysignals`,
  `python313-python-iso639`, `python313-pdfminer.six`, `python313-img2pdf`,
  `python313-ocrmypdf`, `python313-setuptools-scm` and `python313-hatch-vcs`.
  Download the whole new set: RPM files from an earlier release are
  superseded and will not satisfy the new dependencies.


## 3.0.20 (2026-09-27)

* Accept fractional values in the numeric spin-button scan options (e.g. the
  scan-area fields `br-x`, `br-y`): typing a value with the locale's decimal
  separator (e.g. `115,2` mm in a German locale) now keeps the fraction
  instead of rounding to whole millimetres. Whole-millimetre values still
  display without trailing zeros, and the arrow buttons step by whole units
  while preserving the typed fraction.
* Enforce the locale's decimal and grouping separators strictly when typing
  numbers: in a comma locale a period is now rejected (`115.2` no longer
  silently passes) instead of being accepted alongside the comma.
* Extend the same fractional entry to the page-properties resolution fields
  and to the blank/dark-page and unpaper white/black thresholds: they accept
  the locale's decimal separator, reject a non-locale separator or non-numeric
  text at commit time (the previous value is restored), and display whole
  values without trailing zeros (e.g. `300` dpi, `0,9` threshold).
* Fixed cancel button in paper size editor
* For people destructively scanning books - a new "Alternate rotation every 2nd
  page" option in the scan dialog's Postprocessing tab for flatbed batches: odd
  pages are rotated by the configured facing angle and even pages by that angle
  plus 180 degrees, so the fronts and flipped-over backs of a destructively
  scanned book all end up upright without rotating every other page by hand
  afterwards.
* + builds for Fedora 43 and 44 to CI/CD. Closes: #63 (Fedora)
* + builds for OpenSuse Leap 16 to CI/CD. Closes: #72 (openSUSE Leap 16 GNOME)
* Updated Brazilian Portuguese, Catalan, Czech, Danish, Dutch, French, German,
  Italian, Japanese, Korean, Polish, Portuguese, Russian, Simplified Chinese,
  Spanish, Swedish, & Ukrainian translations


## 3.0.19 (2026-09-19)

* Log automatic corrections of wrongly typed configuration values instead of
  showing them in the start-up message; only values that cannot be corrected
  are reported to the user.
* Fix PDF encryption to also work with Ubuntu Jammy's (22.04) qpdf 10
* Fix scan options saved by gscan2pdf 2.x (with no frontend list) being
  silently ignored at startup and then wiped from the config file. The stored
  options are now applied to the scan dialog and kept on save.
* Fix startup warning about a legacy `null` image type from gscan2pdf 2.x
  configs by migrating it to the default `pdf`.
* Fix applying a scan-options profile getting stuck in a reload loop and
  ending in a reload-recursion error when the scanner driver reverts or
  couples options (e.g. page size and scan area). Such an option is now set
  at most twice and then dropped for that apply, so the scan proceeds with
  the options the driver accepts.
* Keep sub-millimetre precision (e.g. 115.2 mm instead of 115 mm) when
  defining custom paper sizes in the scan dialog. Fractional dimensions are
  now accepted and preserved, while whole-millimetre sizes are still shown
  without a trailing `.0`.
* Fix the paper-sizes editor showing the Width, Height, Left and Top values
  blank: the dimension cells now display their measurements again (e.g. 210,
  297, 115.2).
* Show and accept the locale's decimal separator (e.g. 115,2 in a German
  locale) when entering fractional paper dimensions; a period still works
  too.
* Show and accept the locale's decimal separator for numeric scan-option
  values too: list/combobox items (e.g. resolutions) and free-text entry
  defaults display with the locale separator at full driver precision, and
  typed comma values are sent to the backend as canonical numbers. Applying
  a scan profile written with a decimal comma no longer crashes.
* Fix the Postprocessing rotate controls always defaulting to 90° in the scan
  dialog, ignoring the "rotate facing" and "rotate reverse" values stored in
  the configuration file (e.g. 270°). The configured angles are now honoured
  when the dialog opens.


## 3.0.18 (2026-09-11)

* Generate thumbnails with high-quality resampling
* Rescue intact settings from an unreadable configuration file instead of
  resetting everything to defaults, keep the original as a backup at
  `~/.config/scantpaperrc.old`, and tell the user what was kept. Wrongly typed
  values are corrected when possible, and the broken file is never silently
  overwritten.
* Fix the scan dialog crashing on startup for profiles written by gscan2pdf
  2.x that contain scanner options but no frontend options. Such profiles are
  now loaded with empty frontend options instead of aborting the application.
* Fix a startup error when crashed-session files are found in the temporary
  directory: the restore dialog could not be built because the file paths
  were passed to the list as native paths instead of strings.


## 3.0.17 (2026-09-05)

* Fix 0-based page numbering after undo
* Render with high-quality interpolation at all zoom levels. A faster filter is
  used only while panning or zooming.
  Closes #75 (Rendering quality is significantly worse than gscan2pdf for A4)
* Make the progress bar's Cancel button actually stop the running background
  work. Cancelling an import, save or conversion now kills the underlying
  helper processes (rather than just hiding the bar), so the job stops
  promptly and the application remains usable: pages already imported are
  kept and further files are not processed.
* Speed up drag-and-drop page reordering in large documents. Reordering a page
  no longer duplicates it through the database (image blobs are left untouched);
  the pages are moved in place as a single undoable step, so dragging a page
  across a large scan is several times faster.
* Update to Italian translation (thanks to Albano Battistella)


## 3.0.16 (2026-08-22)

* Fix import creating an extra page when a PDF contains a soft mask or stencil
  image, e.g. a PDF created including an image with a transparent layer.
  Closes #43 (Added page when opening a PDF created from a transparent image)
* Improve threshold tool behaviour for colour images.
  Closes #20 (threshold does poorly for colour images)
* Optimise PDF pipeline tasks by storing a compact intermediate blob instead
  of always re-encoding to PNG
* When importing many pages, continue to display thumbnail in image viewer to
  show the UI is alive, but only show the last page at the correct resolution
  in order to allow the UI to keep up.
* Refuse to save PDFs estimated to exceed 2 GiB, since downstream tools
  (img2pdf, Ghostscript, pikepdf) overflow 32-bit file offsets at that size
  and produce corrupt output.  Documented the three known overflow bugs
  in README.md for future reference.
* Fix Undo resurrecting pages that existed before "New File" was used.
  New File now clears the document through the document thread like
  ordinary page deletion, making the clear itself an undoable step.
  Closes #74 (Undo brings old pages back to life)
* Fix ADF/duplex scans importing only the first page on some Brother
  scanners (e.g. the DS-740D), which prefetch the reverse side of a sheet
  and discard it when the session is cancelled between pages. The session
  is no longer cancelled between pages when scanning from a feeder; it is
  still cancelled at the end of the batch, when the requested page count is
  reached, on error, or when the scan is cancelled. Multi-page flatbed
  batches now follow gscan2pdf semantics, honouring the "Force new scan
  job between pages" preference.
  Closes #73 (Second page is ignored in duplex scanning mode)


## 3.0.15 (2026-08-09)

* Add new metadata to suggestions
* Match metadata suggestions against any part of the entered text,
  ordering prefix matches above the rest
* Ensure progress bar is hidden after scanner error
* Fix untitled title in metadata
* Change page numbering to always run from 1-n with no gaps.
  Scanning reverse pages therefore interleaves.
  Please see README.md for more details.


## 3.0.14 (2026-07-31)

* Rewrite canvas widget displaying text layer to vastly improve performance
  and also to allow later upgrade to Gtk4.


## 3.0.13 (2026-07-26)

* Implement thread dispatch without polling to improve app
responsiveness
* Fix AttributeError and HocrTransform error


## 3.0.12 (2026-07-19)

* Implement adaptive thread dispatch polling to improve app responsiveness


## 3.0.11 (2026-07-11)

* Fix previous profile not being set on startup
* When adding a user-defined tool in preferences, update the combobox
  in the scan window immediately if the tool is executable and
  otherwise display an error.
* Fix various bugs causing the progress bar not to display properly


## 3.0.10 (2026-07-04)

* Plumb the OCRmyPDF progress into the GUI progress bar
* Fix parsing scan options when name is None.
  Thanks to Christoph Moench-Tegeder for the patch.


## 3.0.8 (2026-06-20)

* When opening the crop dialog, if the pan tool is selected, switch to the
  combined tool. Closes #64 (Opening crop dialog should automatically activate
  rectangular select or combined tool)
* Various performance improvements for the image viewer
* Fix mismatch between image tool and menu/toolbar on start-up.
  Closes #62 (After initial scan, cursor is always in move mode)
* Fix saving and loading session database and dealing with crashed sessions.
* Fix displaying local documentation


## 3.0.7 (2026-05-10)

* Fix bug checking for helper tools. Closes #65 (Graphicsmagick false positive)
* Fix traceback during crop caused by selection being None
* Fix updating date metadata between save operations.
  Closes #68 (Datestamps saving wrong)


## 3.0.6 (2026-05-03)

* Improve error messages when helper tools not found
* Fix bugs adding and removing paper sizes
* More improvements to UI responsiveness showing hidden text layer
* Fix race condition causing occasional hang at startup


## 3.0.5 (2026-04-18)

* Refactor hOCR parsing into thread to improve UI responsiveness
* Batch insertions of words in hidden text layer to improve UI responsiveness


## 3.0.4 (2026-04-11)

* Fix error running OCR from dialog.
  Closes #59 (OCR Fails: `int` object has no attribute `get_size`)
* Eliminate extra tesseract call when saving PDFs.
* Fix message 'Some pages have not been saved' when all pages have been saved
  Closes #61
* Fix delete button in Edit/Preferences/User-defined tools
* Wrap post-save tool combobox in a scrollbar in case it is too long


## 3.0.3 (2026-04-03)

* + `Error during device I/O` to errors triggering "Error opening the last device used" dialog
* Question caching device list including libusb devices
* Fix race conditions when new actions triggered before previous finished
  Closes #55 (Save error)


## 3.0.2 (2026-03-27)

* Also support old method of specifying multiple CLI arguments.
  Closes #56 (--import-all only importing the first image)
  Closes #57 (Support more than one instance of a command-line option)
  Thanks to Chris Mayo for the patch.
* Fix cursor position when typing datetime data in save dialog.
  Closes #54 (Save Dialogue: Reversed order of Digits)
* Suppress warnings like:
  `Warning: ../../../gobject/gsignal.c:2685: instance '0x29948460' has no handler with id '117'`
  when processes finish
* Suppress warnings like:
  `Warning: value "100" of type 'gint' is invalid or out of range for property 'page-number-start' of type 'gint'`
  when importing more than 99 images
* Raise `RuntimeError` if `file` returns no stdout
* Don't complain about empty hocr files being invalid
* Fix roundtrip for PDF without text layer


## 3.0.1 (2026-03-15)

* Fix selection changed callback. Closes #45
  Thanks to Chris Mayo for the patch.
* Fix opening an encrypted PDF. Closes #46
  Thanks to Chris Mayo for the patch.
* Improve session logs. Closes #47
  Thanks to Chris Mayo for the patch.
* Fix image context menu mnemonics. Closes #49
  Thanks to Chris Mayo for the patch.
* Fix missing message when PDF has no images. Closes #50
  Thanks to Chris Mayo for the patch.
* Fix updating image resolution via property dialog.
  Closes #44 (AttributeError when changing resolution)
* Replace deprecated IconSet and IconFactory. Closes #3
  Thanks to Chris Mayo for the patch.
* Use qpdf to encrypt PDFs instead of pdftk. Closes #48
  Thanks to Chris Mayo for the patch.
* Fix messages dialog text width. Closes #52
  Thanks to Chris Mayo for the patch.
* Rename scanner icon to scan. Closes #53
  Thanks to Chris Mayo for the patch.


## 3.0.0 (2026-03-11)

* + minimal en_US translation to prevent warnings. Closes #41
* Be graceful if the previous current working directory no longer exists.
  Closes #42


## 3.0.0-rc5 (2026-03-08)

* Fix search path for icon files.
* Remove unnecessary dependency on xz. Closes #40
  Thanks to Chris Mayo for the patch.


## 3.0.0-rc4 (2026-03-06)

* Fix copying or deleting a word prevents saving PDF. Closes #35
  Thanks to Chris Mayo for the patch.
* Fix error clicking on an empty canvas. Closes #36
* Don't include PDF metadata in text layer.
* Fix failure to start when pdftk is not installed. Closes #37
  Thanks to Chris Mayo for the patch.
* Enforce default image type. Closes #39
  (Save Dialog: No Document type selected by default)


## 3.0.0-rc3 (2026-03-04)

* Fixed error cancelling scan. Closes #32
  Thanks to Chris Mayo for the patch.
* Fixed error saving PDF after correcting text layer. Closes #33


## 3.0.0-rc2 (2026-03-03)

* Fixed error printing. Closes #15
* Fixed error updating text layer. Closes #29
* Fixed error pressing Encrypt PDF ok/cancel buttons. Closes #30


## 3.0.0-rc1 (2026-03-01)

* Rewrite of gscan2pdf in Python
* The UI is basically identical to gscan2pdf
* scantpaper uses OCRmyPDF as the backend to create PDFs. These means we get
  PDF/A out of the box.
* scantpaper uses an SQLite database to store all session data. This eliminates
  the need for gscan2pdf's big hairy temporary directory, and does not suffer
  from gscan2pdf's requirement to hold an open file handle for each page, which meant that some users ran out of file handles when they created several hundred pages.
* Storing sessions in a database also means that the number of undo/redo steps
  is only limited by available storage. gscan2pdf can undo/redo one step.
