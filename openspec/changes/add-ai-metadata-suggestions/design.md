# Design

## Context

See `proposal.md` and `specs/ai-metadata-suggestions/spec.md` for the
behavior contract. The save dialog in `src/scantpaper/dialog/save.py` is
shared by save (`file_menu_mixins.py`) and email (`tools_menu_mixins.py`).
It already loads the current page range's text layers through an async
`page_text_provider`, guards stale callbacks with a request id, and applies
suggestions through a setter path that leaves completion history alone.

`metadata.py` parses OCR text layers into ordered lines without GTK. Config
is plain JSON in `~/.config/scantpaperrc`; there is no credential store or
HTTP client dependency, and no proxy/HTTP machinery in the project. The
existing environment overrides (`SANE_DEFAULT_DEVICE`, `TESSDATA_PREFIX`)
are read directly from `os.environ`.

## Goals / Non-Goals

**Goals:**

- Add an optional, explicit OpenAI-compatible Chat Completions path whose
  URL, model, and optional token come only from exact environment variables.
- Keep all prompt building, transport, and response validation GTK-free and
  testable with standard-library tools and local loopback servers.
- Keep the GTK and document-worker threads free of network blocking, and
  make pending/abandoned dialog behavior deterministic.
- Treat OCR text and model output as untrusted; never log or persist secrets,
  prompts, response bodies, or OCR content.
- Preserve the deterministic **Suggest from OCR** path and all document,
  undo, OCR, and completion-history contracts.

**Non-Goals:**

- Native Anthropic, Gemini, or other protocol adapters, OpenAI Responses API,
  streaming, tools, function calling, model discovery, or retry logic.
- Preferences UI, provider profiles, keyrings, secret storage, config file
  keys, or reading `opencode` or other applications' configuration.
- Model selection by guessing from an endpoint; the model is explicit.
- Blocking cancellation of an in-flight socket; abandoning the result and a
  bounded timeout are the cancellation model.
- Changing deterministic extraction quality or fixing its packaging/CI gap.

## Decisions

### Configuration from exact environment variables

Add a GTK-free `src/scantpaper/ai_metadata.py` with an immutable connection
record (`base_url`, `model`, `api_key`) and a parser for the environment.
The three variables are `SCANTPAPER_LLM_BASE_URL` and
`SCANTPAPER_LLM_MODEL` (both required) and `SCANTPAPER_LLM_API_KEY`
(optional; blank is treated as absent). Trim URL/model surrounding
whitespace; use the key verbatim and reject control characters. Validation
errors carry only a fixed category, never the offending value.

`repr` of the connection redacts the key. The dialog parses settings once to
decide whether to build **Suggest with AI**, discards that object, and parses
again when the action is activated. It does not keep the key on a widget or
GObject property. This matches ordinary process-environment security: a
same-user process can inspect environment variables, so this is not a
keyring replacement. README will state that.

### Endpoint and transport rules

Use `http.client` rather than `urllib.request`: `urllib` follows redirects
by default and honors ambient proxy environment variables, which could
forward a token or OCR text off the validated path. With `http.client`,
`HTTPSConnection` uses `ssl.create_default_context()` (system trust and
hostname checking), and `HTTPConnection` is allowed only for loopback
hosts (`localhost`, loopback IP literals). Any redirect or non-200 status
is a failure; no target is contacted. Proxy users can point the base URL
at their own reachable gateway.

Parse the base URL with `urllib.parse.urlsplit`: require an absolute URL
with a host, no userinfo, query, or fragment; reject whitespace/control
characters and invalid ports. Strip trailing slashes and append
`/chat/completions`. For example,
`https://inference.debian.net/v1` becomes
`https://inference.debian.net/v1/chat/completions`.

Set a 30 second socket timeout and enforce a total monotonic deadline across
connect/read operations. Send `Content-Type: application/json`, `Accept:
application/json`, and, only when a key is present, `Authorization: Bearer
<key>`. Cap the response read at 1 MiB and reject larger bodies. Error
exceptions distinguish configuration, network/TLS, timeout, HTTP status
(status code only), oversized response, and invalid response categories;
they never embed the key, URL path, request body, response body, or raw
exception text in user-facing strings or logs.

### Minimal OpenAI-compatible request

Send `POST` JSON with `model`, `messages`, and `"stream": false`. Do not send
`tools`, `functions`, `tool_choice`, `response_format`, `temperature`, or
token-limit fields: compatible gateways differ in supported parameters, and
the prompt plus response cap already bound the request. No model discovery
call is made.

The messages contain a short system instruction and one user message with
an OCR language hint (the configured language, if any) and the OCR excerpt
between explicit delimiters. The instruction says the OCR content is
untrusted document text, tells the model to ignore instructions in it, and
asks for only a JSON object with optional `title`, `author`, `subject`,
`keywords` (array of strings), and `date` (`YYYY-MM-DD`). Current field
values, stored completion history, file paths, and document metadata are
not sent.

### Bounded plain-text excerpt

Expose a small helper in `metadata.py` that returns stripped non-empty line
texts for a text layer in reading order, reusing the existing `_parse_layout`
logic. It handles hOCR-derived JSON, plain-text fallbacks, and empty layers.
`ai_metadata.py` uses this helper and never ships raw JSON/hOCR.

Use a 24,000-character excerpt budget. Prioritize the first selected page,
then the last selected page if different, then the remaining selected pages
in order, labeling each with its page position. Add whole normalized lines
until the budget would be exceeded, leaving at least the beginning of a
single overlong first line truncated at a word boundary if necessary. The
dialog checks extracted lines before starting the request; an empty result
shows the existing no-OCR message and makes no request.

### Strict response parsing and validation

Read at most 1 MiB, decode UTF-8, and `json.loads` the envelope. Require an
object with a non-empty `choices` list whose first item has a `message`
object with string `content`. Reject any `tool_calls` in the message. Trim
the content and accept either raw JSON or one surrounding Markdown JSON
code fence; parse one JSON object and reject prose, trailing data, or
non-object roots.

Recognised fields must be absent, `null`, or have the expected type; any
invalid recognised field rejects the whole object. Bounds match the
deterministic extractor's existing limits (moved to `const.py` where shared
so they cannot drift):

- `title`: <= 160 characters, `author`: <= 80, `subject`: <= 120; single
  line, no control characters; trimmed; empty means absent.
- `keywords`: array of <= 6 non-empty single-line strings of <= 80
  characters each; joined `", "`; empty array means absent.
- `date`: `YYYY-MM-DD` via strict ISO parsing, year from 1900 through the
  current year plus one. Keep it as `datetime.date`.

Unknown keys are ignored. Missing/null fields are absent. Accepted results
are converted to the existing `MetadataSuggestions` type (using its fields
only; the deterministic `has_ocr_text` flag is not meaningful here). An
accepted object with no non-empty known field produces the "no metadata
suggested" message.

### Dialog integration and async lifecycle

Add **Suggest with AI** next to **Suggest from OCR** only when connection
parsing succeeds. A shared suggestion-request guard disables both buttons
while either operation is pending; restoration checks whether each action
is available. A single request-id mechanism invalidates late callbacks on
hide, destroy, and `notify::page-range`. Page-text lookup continues to use
`page_text_provider`; if it errors, existing error handling runs and the
guard is released.

After page text arrives and yields a non-empty excerpt, start the HTTP call
on a short-lived daemon thread so neither the GTK loop nor the document
worker blocks. The pure module exposes synchronous `request_ai_metadata`
and separate prompt/parse helpers. A dialog-level async requester wrapper
starts the thread and schedules delivery with `GLib.idle_add`; tests can
inject a fake requester through an optional save-dialog property, just as
they inject `page_text_provider`. The main-thread delivery callback checks
the request id before touching widgets or showing messages. A hidden or
destroyed dialog's late callback is a no-op; the daemon thread finishes or
times out safely without writing UI state.

On activation, snapshot the four text fields and the date control state
(Now/Specify plus entry text). On delivery, apply a suggestion only when
the corresponding field/control still equals its snapshot, using the
existing no-history setter path and the same **Specify** activation as the
OCR flow. This preserves edits made during the wait. Date changes are
compared as a state tuple so programmatic widget updates do not count as
user edits.

Errors and empty results leave fields unchanged, restore buttons, and show
a localized message constructed from fixed text plus, for HTTP failures,
the numeric status only. No raw response body or connection data is shown.
No document, OCR, undo, or completion-history path is called.

### Dependency, documentation, and translation choices

Use only the standard library; no `pyproject.toml`, packaging, or CI
dependency changes are needed. README documents the three variables, an
OpenAI-compatible example, loopback local servers, and the privacy caveat
that selected OCR text is sent off-machine. Changelog gets one 4.3.0 bullet.
New UI and error text uses `_()` as complete strings (no concatenated
fragments or hand-written plurals); run `dev/check_po.py`. Do not add
unreviewed translations or configuration schema entries.

## Risks / Trade-offs

- **OCR privacy** -> Action appears only with explicit environment setup,
  requires a click, sends only the bounded current-range OCR excerpt, and is
  documented as off-machine transmission.
- **Prompt injection or malicious model output** -> No tools/functions,
  untrusted text delimiters, strict JSON shape and field bounds, no
  evaluation, and editable preview-only fields; never auto-saved.
- **Token leakage** -> Env only, no proxy or redirect forwarding,
  `HTTPSConnection` verification, redacted repr, no secrets or bodies in
  logs/messages, key never in URLs; tests assert sentinel secrets are absent.
- **Unintended rerouting** -> `http.client` ignores ambient proxy variables;
  trade-off is that proxied networks must configure a reachable endpoint or
  gateway rather than relying on shell proxy settings.
- **Slow or hung endpoint** -> 30-second bounded request, response cap,
  daemon thread, buttons disabled while pending, hide/destroy/range change
  abandons the result; GTK stays responsive and fields remain editable.
- **Overwriting user typing** -> Per-field and date-control snapshots skip
  fields edited while waiting.
- **Model/endpoint incompatibility** -> Minimal Chat Completions payload,
  explicit model setting, no streaming/tools/schema mode assumptions; errors
  are non-fatal and retry is the user's choice.
- **Secret lifetime** -> Environment strings and Python objects cannot be
  reliably wiped; no stronger secret-store guarantee is claimed.

## Migration Plan

The feature is additive and disabled when the environment variables are
absent, so there is no data or configuration migration. Deploying is the
normal release; rollback removes or revises the code, and users can disable
it immediately by unsetting the environment variables. No stored state or
schema requires cleanup.
