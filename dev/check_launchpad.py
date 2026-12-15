"""Report Launchpad translation changes against a committed baseline.

Launchpad exposes the state of the `scantpaper` translation template and of
each language without authentication, but nothing tells the maintainer when
that state has moved between releases. This tool answers "has anything changed
on Launchpad since we last pulled the catalogs?" by comparing the current
state against a snapshot committed as `po/launchpad-state.json`.

It watches two independent triggers, each read from the only public surface
that carries it:

* the **template** (the message set / `.pot`), from the Launchpad JSON API
  resource for the template, using `date_last_updated` and the HTTP entity tag
  with a conditional request (an unchanged template costs a `304`);
* **per-language translation activity**, from the series translation page,
  whose per-language last-changed timestamps exist nowhere else. That page is
  read on every run, because a translation can change without the template
  changing.

A pot or catalog import from this project rewrites every language file. The
tool records the upload time with the pot fingerprint, treats a template whose
message count matches the recorded pot as the maintainer's own upload, and
reports language changes inside the settle window as expected import fallout.
Only work outside that window counts as an upstream change.

The tool never downloads a catalog: every Launchpad `+export` endpoint requires
a logged-in session. It also never authenticates. It is advisory by default:
finding a change is not an error, so the exit status is zero either way and CI
opts into `--fail-on-change`. A state that genuinely could not be read is
reported as "could not determine" and exits non-zero, which is deliberately
distinct from "unchanged".

The baseline is a sampled snapshot of what Launchpad reported, not something
derived from git, and is advanced only by an explicit `--update` run after the
catalogs have been synced. `--update` refuses while the public import queue
still has work; `--wait` polls the queue and the template until the recorded
upload has landed before advancing (see `release_procedure.md`). The import
queue is read only by those baseline-advancing modes; the daily report still
makes exactly two requests.

Usage:
    python3 dev/check_launchpad.py [--json] [--fail-on-change]
    python3 dev/check_launchpad.py --update [--wait] [--dry-run]
    python3 dev/check_launchpad.py --record-pot [--pot PATH] [--dry-run]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import importlib.util
import json
import re
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, cast

from typing_extensions import override

if TYPE_CHECKING:
    from collections.abc import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_API_URL = "https://api.launchpad.net/devel/scantpaper/trunk/+pots/scantpaper"
DEFAULT_HTML_URL = "https://translations.launchpad.net/scantpaper/trunk/+translations"
DEFAULT_IMPORTS_URL = "https://translations.launchpad.net/scantpaper/trunk/+imports"
DEFAULT_BASELINE = REPO_ROOT / "po" / "launchpad-state.json"

SERIES = "trunk"
POT = "scantpaper"

# The import queue's statuses, from the `translationimportstatus<STATUS>`
# class on each entry. `Approved` is waiting to be processed. `Failed`,
# `Blocked`, `Needs review` and `Needs information` need a human before the
# upload can settle. `Imported` and `Deleted` are finished.
_PENDING_IMPORT_STATUSES = frozenset({"APPROVED"})
_SETTLED_IMPORT_STATUSES = frozenset({"IMPORTED", "DELETED"})
_UNSUCCESSFUL_IMPORT_STATUSES = frozenset(
    {"FAILED", "BLOCKED", "NEEDS_REVIEW", "NEEDS_INFORMATION"}
)

# How long after the template update a language import may still be part of
# the same upload. The queue's tail was minutes in the 2026-11-27 release; a
# day is deliberately generous because a false positive names dozens of
# innocent languages.
IMPORT_SETTLE_MARGIN = dt.timedelta(hours=24)

DEFAULT_WAIT_TIMEOUT = 6 * 60 * 60.0
DEFAULT_POLL_INTERVAL = 60.0

USER_AGENT = (
    "scantpaper-translation-check/0.1 (+https://github.com/carygravel/scantpaper)"
)

HTTP_OK = 200
HTTP_NOT_MODIFIED = 304

REQUEST_TIMEOUT = 30

# The per-language link on the series page, from which the language code is
# taken. The `$` keeps it from matching the `?show=...` links in the same row.
_LANGUAGE_ANCHOR = re.compile(r"/\+pots/[^/]+/(?P<lang>[A-Za-z0-9_@.+-]+)/\+translate$")

# The upload moment shown on an import-queue entry, e.g.
# "2026-12-13 07:09:33 UTC". The suffix is dropped when it is stored.
_IMPORT_UPLOAD_TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC")


class LaunchpadError(Exception):
    """An error whose message is safe to show the user."""


@dataclass(frozen=True)
class TemplateState:
    """The template's message-set state as Launchpad reports it."""

    date_last_updated: str
    etag: str
    message_count: int | None = None


@dataclass(frozen=True)
class LanguageState:
    """One language's activity as the series page reports it."""

    last_changed: str
    untranslated: int
    suggestions: int


@dataclass(frozen=True)
class LocalPotState:
    """The message-set fingerprint of a local template."""

    msgids: tuple[str, ...]
    digest: str


@dataclass(frozen=True)
class LocalPotResult:
    """How the local message set compares with the last uploaded pot."""

    changed: bool
    added: list[str]
    removed: list[str]
    msgid_count: int


@dataclass(frozen=True)
class ImportQueueState:
    """The public import queue's entries grouped by their effect."""

    pending: int
    settled: int
    unsuccessful: dict[str, int]
    pot_uploaded_at: str | None = None

    @property
    def clean(self) -> bool:
        """Return True when nothing is pending and nothing needs a human."""
        return self.pending == 0 and not self.unsuccessful


@dataclass(frozen=True)
class ImportFallout:
    """A recorded upload's changes, which are not upstream work."""

    window_start: str
    window_end: str
    languages: dict[str, LanguageState]
    new_languages: dict[str, LanguageState]

    @property
    def any(self) -> bool:
        """Return True when at least one language was suppressed."""
        return bool(self.languages)


@dataclass(frozen=True)
class UpdateOptions:
    """The inputs for a baseline-advancing run."""

    api_url: str
    html_url: str
    imports_url: str
    wait: bool
    timeout: float
    interval: float
    dry_run: bool
    now: dt.datetime


@dataclass(frozen=True)
class RecordOptions:
    """The inputs for a pot-recording run."""

    uploaded_at: str | None
    now: dt.datetime
    dry_run: bool


@dataclass
class CheckResult:
    """The outcome of comparing Launchpad against the baseline."""

    template: TemplateState | None
    languages: dict[str, LanguageState] | None
    problems: list[str]
    template_changed: bool
    changed_languages: dict[str, LanguageState]
    new_languages: dict[str, LanguageState]
    local: LocalPotResult | None
    local_undetermined_reason: str | None
    template_fallout: bool
    fallout: ImportFallout | None

    @property
    def determined(self) -> bool:
        """Return True when the upstream and local states were both read."""
        return not self.problems

    @property
    def changed(self) -> bool:
        """Return True when any upstream unit differs from the baseline."""
        return (
            self.template_changed
            or bool(self.changed_languages)
            or bool(self.new_languages)
        )

    @property
    def local_pot_changed(self) -> bool | None:
        """Return True when the local template is stale, None when unknown."""
        if self.local is None:
            return None
        return self.local.changed


class _TranslationPageParser(HTMLParser):
    """Extract one record per language from the series translation page.

    The parser keys on the anchors the page emits (the per-language
    `…/<lang>/+translate` link plus the optional `?show=untranslated` and
    `?show=new_suggestions` links) and on the `<time>` element, not on
    presentational class names.
    """

    def __init__(self) -> None:
        """Initialise the parser's row and anchor state."""
        super().__init__()
        self.languages: dict[str, LanguageState] = {}
        self._row: dict[str, object] = {}
        self._href: str | None = None
        self._text: list[str] = []
        self._in_anchor = False

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Begin a table row, an anchor, or a timestamp element."""
        if tag == "tr":
            self._row = {}
        elif tag == "a":
            self._in_anchor = True
            self._href = dict(attrs).get("href")
            self._text = []
        elif tag == "time":
            moment = dict(attrs).get("datetime")
            if moment is not None:
                self._row["last_changed"] = _normalise_moment(moment)

    @override
    def handle_data(self, data: str) -> None:
        """Collect the text of the anchor currently in progress."""
        if self._in_anchor:
            self._text.append(data)

    @override
    def handle_endtag(self, tag: str) -> None:
        """Classify a finished anchor, or record a finished row."""
        if tag == "a":
            self._close_anchor()
        elif tag == "tr":
            self._close_row()

    def _close_anchor(self) -> None:
        """Attach the finished anchor's meaning to the current row."""
        href = self._href or ""
        text = "".join(self._text).strip()
        self._in_anchor = False
        self._href = None
        match = _LANGUAGE_ANCHOR.search(href)
        if match is not None:
            self._row["code"] = match.group("lang")
        elif href.endswith("show=untranslated"):
            self._row["untranslated"] = _as_count(text)
        elif href.endswith("show=new_suggestions"):
            self._row["suggestions"] = _as_count(text)

    def _close_row(self) -> None:
        """Record the row's language when it carries a code and a timestamp."""
        code = self._row.get("code")
        last_changed = self._row.get("last_changed")
        if isinstance(code, str) and isinstance(last_changed, str):
            self.languages[code] = LanguageState(
                last_changed=last_changed,
                untranslated=_as_count(self._row.get("untranslated")),
                suggestions=_as_count(self._row.get("suggestions")),
            )
        self._row = {}


def _normalise_moment(value: str) -> str:
    """Reduce an ISO timestamp to ``YYYY-MM-DD HH:MM:SS`` (UTC)."""
    return value[:19].replace("T", " ")


def _as_count(value: object) -> int:
    """Coerce a page value to a non-negative count, defaulting to zero."""
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return 0


def parse_languages(html: str) -> dict[str, LanguageState]:
    """Extract one record per language from a series translation page."""
    parser = _TranslationPageParser()
    parser.feed(html)
    parser.close()
    return parser.languages


@dataclass
class _QueuedImport:
    """One uploaded file parsed from the public import queue."""

    source: str | None = None
    uploaded_at: str | None = None


class _ImportPageParser(HTMLParser):
    """Extract each import-queue entry, its status and its upload moment.

    The page renders each file as a `tr.import_entry_row` carrying a
    `td.import_source` link and a `td.import_status` cell, followed by a
    `tr.lesser.secondary` row whose `span` holds the upload timestamp. The
    status itself is the suffix of the `translationimportstatus<STATUS>`
    class on the status cell's span.
    """

    def __init__(self) -> None:
        """Initialise the parser's row, source and status state."""
        super().__init__()
        self.statuses: list[str] = []
        self.entries: list[_QueuedImport] = []
        self.rows = 0
        self.text: list[str] = []
        self._in_entry = False
        self._in_status = False
        self._status_class: str | None = None
        self._status_text: list[str] = []
        self._in_source = False
        self._in_source_anchor = False
        self._source_seen = False
        self._source_text: list[str] = []
        self._in_secondary = False

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Begin an entry row, a source cell, a status cell or an upload row."""
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "tr" and "import_entry_row" in classes:
            self._in_entry = True
            self.rows += 1
            self.entries.append(_QueuedImport())
            self._status_class = None
            self._status_text = []
            self._in_source = False
            self._in_source_anchor = False
            self._source_seen = False
            self._source_text = []
        elif tag == "tr" and "lesser" in classes and "secondary" in classes:
            self._in_secondary = True
        elif tag == "td" and self._in_entry and "import_status" in classes:
            self._in_status = True
            self._status_class = None
            self._status_text = []
        elif tag == "td" and self._in_entry and "import_source" in classes:
            self._in_source = True
        elif tag == "a" and self._in_source and not self._source_seen:
            self._in_source_anchor = True
            self._source_seen = True
            self._source_text = []
        elif tag == "span" and self._in_status:
            prefix = "translationimportstatus"
            for name in classes:
                if name.startswith(prefix):
                    self._status_class = name[len(prefix) :]
                    break

    @override
    def handle_data(self, data: str) -> None:
        """Collect page text, a source name, a status or an upload moment."""
        self.text.append(data)
        if self._in_status:
            self._status_text.append(data)
        elif self._in_source_anchor:
            self._source_text.append(data)
        elif self._in_secondary:
            moment = data.strip()
            if _IMPORT_UPLOAD_TIME.fullmatch(moment) and self.entries:
                self.entries[-1].uploaded_at = moment[:19]

    @override
    def handle_endtag(self, tag: str) -> None:
        """Finish a source anchor, a status cell, an upload row or an entry."""
        if tag == "a" and self._in_source_anchor:
            source = "".join(self._source_text).strip()
            if source and self.entries:
                self.entries[-1].source = source
            self._in_source_anchor = False
            self._source_text = []
        elif tag == "td" and self._in_status:
            status = self._status_class
            if status is None:
                text = " ".join("".join(self._status_text).split())
                status = text.upper().replace(" ", "_") if text else None
            if status is not None:
                self.statuses.append(status)
            self._in_status = False
            self._status_class = None
            self._status_text = []
        elif tag == "td" and self._in_source:
            self._in_source = False
        elif tag == "tr" and self._in_entry:
            self._in_entry = False
            self._in_status = False
            self._in_source = False
        elif tag == "tr" and self._in_secondary:
            self._in_secondary = False


def parse_import_queue(html: str) -> ImportQueueState:
    """Classify the public import-queue page into pending and finished work."""
    parser = _ImportPageParser()
    parser.feed(html)
    parser.close()
    if not parser.statuses:
        text = " ".join("".join(parser.text).split())
        if "There are no entries that match this filtering." in text:
            return ImportQueueState(pending=0, settled=0, unsuccessful={})
        message = "the import queue page has no recognizable entries"
        raise LaunchpadError(message)
    if parser.rows != len(parser.statuses):
        message = "an import-queue entry has no readable status"
        raise LaunchpadError(message)
    pending = 0
    settled = 0
    unsuccessful: dict[str, int] = {}
    for status in parser.statuses:
        if status in _PENDING_IMPORT_STATUSES:
            pending += 1
        elif status in _SETTLED_IMPORT_STATUSES:
            settled += 1
        elif status in _UNSUCCESSFUL_IMPORT_STATUSES:
            unsuccessful[status] = unsuccessful.get(status, 0) + 1
        else:
            message = f"unrecognised import status {status!r}"
            raise LaunchpadError(message)
    pot_times = [
        entry.uploaded_at
        for entry in parser.entries
        if entry.uploaded_at is not None
        and entry.source is not None
        and entry.source.rsplit("/", 1)[-1] == f"{POT}.pot"
    ]
    return ImportQueueState(
        pending=pending,
        settled=settled,
        unsuccessful=unsuccessful,
        pot_uploaded_at=max(pot_times) if pot_times else None,
    )


def _decode_po_quoted(text: str) -> str:
    """Decode one gettext quoted string, dropping its surrounding quotes."""
    body = text[1:-1] if len(text) > 1 and text[0] == '"' and text[-1] == '"' else text
    return (
        body.replace("\\n", "\n")
        .replace("\\t", "\t")
        .replace("\\r", "\r")
        .replace('\\"', '"')
        .replace("\\\\", "\\")
    )


def _msgids(pot_text: str) -> list[str]:
    """Return the non-empty msgid values of a template, in file order."""
    values: list[str] = []
    lines = pot_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("msgid "):
            value = _decode_po_quoted(line[len("msgid ") :])
            i += 1
            while i < len(lines) and lines[i].lstrip().startswith('"'):
                value += _decode_po_quoted(lines[i].strip())
                i += 1
            if value:
                values.append(value)
            continue
        i += 1
    return values


def fingerprint_pot(pot_text: str) -> list[str]:
    """Return the sorted, unique msgid strings of a template.

    Only the message set is considered: the volatile header, the `#: file:line`
    reference comments and `msgid_plural` forms are ignored, so a refactor that
    moves a string between files, or a gettext upgrade that reorders output,
    does not change the fingerprint.
    """
    return sorted(set(_msgids(pot_text)))


def _pot_state(pot_text: str) -> LocalPotState:
    """Fingerprint a template's message set into a compact local state."""
    msgids = tuple(fingerprint_pot(pot_text))
    digest = hashlib.sha256("\n".join(msgids).encode("utf-8")).hexdigest()
    return LocalPotState(msgids=msgids, digest=digest)


def _load_template_generator() -> Callable[[], str]:
    """Return the ``generate_template`` callable from ``dev/generate_pot.py``.

    ``generate_pot`` is loaded lazily and dynamically because importing it needs
    the ``scantpaper`` package on ``sys.path``, which the plain
    ``dev/check_launchpad.py`` invocation does not provide.
    """
    path = REPO_ROOT / "dev" / "generate_pot.py"
    spec = importlib.util.spec_from_file_location("generate_pot", path)
    if spec is None or spec.loader is None:
        message = f"cannot resolve the template generator at {path}"
        raise LaunchpadError(message)
    module = importlib.util.module_from_spec(spec)
    sys.modules["generate_pot"] = module
    spec.loader.exec_module(module)
    function = module.generate_template
    if not callable(function):
        message = "the template generator has no generate_template()"
        raise LaunchpadError(message)
    return cast("Callable[[], str]", function)


def _read_local_pot(pot_path: Path | None) -> tuple[str | None, str | None]:
    """Return (pot_text, problem) for the current local template.

    When ``pot_path`` is given it is read directly; otherwise the template is
    generated from source.
    """
    if pot_path is not None:
        try:
            return pot_path.read_text(encoding="utf-8"), None
        except OSError as error:
            return None, f"the local pot ({pot_path}): {error}"
    try:
        generate = _load_template_generator()
    except (ImportError, LaunchpadError, OSError) as error:
        return None, f"the local pot: cannot import the template generator: {error}"
    try:
        return generate(), None
    except (OSError, subprocess.CalledProcessError) as error:
        return None, f"the local pot: generation failed: {error}"
    return None, "the local pot: generation failed"


def _local_result(
    pot_text: str | None, baseline: dict[str, object]
) -> tuple[LocalPotResult | None, str | None]:
    """Compare the local message set against the recorded uploaded pot.

    Returns ``(result, reason)`` where a ``reason`` means the local state could
    not be determined (no pot upload recorded yet). A ``None`` ``pot_text``
    leaves the result undetermined without a reason, because the pot problem is
    reported as a hard failure by the caller instead.
    """
    if pot_text is None:
        return None, None
    current = _pot_state(pot_text)
    previous = baseline.get("uploaded_pot")
    if not isinstance(previous, dict) or not isinstance(previous.get("msgids"), list):
        return None, "no pot upload is recorded in the baseline"
    known = set(previous["msgids"])
    current_set = set(current.msgids)
    added = sorted(current_set - known)
    removed = sorted(known - current_set)
    result = LocalPotResult(
        changed=bool(added or removed),
        added=added,
        removed=removed,
        msgid_count=len(current.msgids),
    )
    return result, None


def _get(url: str, *, etag: str | None = None) -> tuple[int, bytes]:
    """Fetch ``url``, returning (status, body); a `304` yields an empty body.

    Only `http`, `https` and `file` URLs are supported. Sending the baseline
    entity tag as `If-None-Match` lets an unchanged template answer `304`
    without a body.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "file":
        return HTTP_OK, _read_file(urllib.parse.unquote(parts.path))
    if parts.scheme not in ("http", "https"):
        message = f"unsupported URL scheme in {url!r}"
        raise LaunchpadError(message)
    return _request(url, parts, etag)


def _read_file(path_text: str) -> bytes:
    """Read a local file, converting OS errors into a LaunchpadError."""
    try:
        return Path(path_text).read_bytes()
    except OSError as error:
        message = f"cannot read {path_text}: {error}"
        raise LaunchpadError(message) from error


def _request_headers(etag: str | None) -> dict[str, str]:
    """Return the headers for one read, asking caches to revalidate the copy."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/html",
        "Cache-Control": "no-cache",
    }
    if etag is not None:
        headers["If-None-Match"] = etag
    return headers


def _request(
    url: str, parts: urllib.parse.SplitResult, etag: str | None
) -> tuple[int, bytes]:
    """Perform one HTTP(S) GET and return (status, body)."""
    headers = _request_headers(etag)
    target = parts.path or "/"
    if parts.query:
        target = f"{target}?{parts.query}"
    if parts.scheme == "https":
        connection = http.client.HTTPSConnection(parts.netloc, timeout=REQUEST_TIMEOUT)
    else:
        connection = http.client.HTTPConnection(parts.netloc, timeout=REQUEST_TIMEOUT)
    try:
        connection.request("GET", target, headers=headers)
        response = connection.getresponse()
        status = response.status
        body = response.read()
    except (OSError, http.client.HTTPException) as error:
        message = f"request to {url} failed: {error}"
        raise LaunchpadError(message) from error
    finally:
        connection.close()
    return status, body


def _parse_template(body: bytes) -> TemplateState:
    """Parse the template resource JSON into a TemplateState."""
    try:
        data = json.loads(body)
    except ValueError as error:
        message = f"the template response is not JSON: {error}"
        raise LaunchpadError(message) from error
    date = data.get("date_last_updated") if isinstance(data, dict) else None
    etag = data.get("http_etag") if isinstance(data, dict) else None
    count = data.get("message_count") if isinstance(data, dict) else None
    if not isinstance(date, str) or not isinstance(etag, str):
        message = "the template response is missing date_last_updated or http_etag"
        raise LaunchpadError(message)
    return TemplateState(
        date_last_updated=date,
        etag=etag,
        message_count=count if isinstance(count, int) else None,
    )


def _read_template(
    api_url: str, baseline: dict[str, object]
) -> tuple[TemplateState | None, str | None]:
    """Fetch the template resource; return (state, problem)."""
    previous = baseline.get("template")
    etag = previous.get("etag") if isinstance(previous, dict) else None
    if not isinstance(etag, str):
        etag = None
    try:
        status, body = _get(api_url, etag=etag)
    except LaunchpadError as error:
        return None, f"the template ({api_url}): {error}"
    if status == HTTP_NOT_MODIFIED:
        if isinstance(previous, dict):
            date = previous.get("date_last_updated")
            tag = previous.get("etag")
            if isinstance(date, str) and isinstance(tag, str):
                count = previous.get("message_count")
                return (
                    TemplateState(
                        date_last_updated=date,
                        etag=tag,
                        message_count=count if isinstance(count, int) else None,
                    ),
                    None,
                )
        return None, f"the template ({api_url}): 304 with no usable baseline entry"
    try:
        return _parse_template(body), None
    except LaunchpadError as error:
        return None, f"the template ({api_url}): {error}"


def _read_languages(
    html_url: str,
) -> tuple[dict[str, LanguageState] | None, str | None]:
    """Fetch and parse the series page; return (languages, problem)."""
    try:
        _, body = _get(html_url)
    except LaunchpadError as error:
        return None, f"the languages ({html_url}): {error}"
    languages = parse_languages(body.decode("utf-8", "replace"))
    if not languages:
        return None, f"the languages ({html_url}): no language rows were parsed"
    return languages, None


def _read_import_queue(
    imports_url: str,
) -> tuple[ImportQueueState | None, str | None]:
    """Fetch and parse the public import queue; return (state, problem)."""
    try:
        _, body = _get(imports_url)
    except LaunchpadError as error:
        return None, f"the import queue ({imports_url}): {error}"
    try:
        return parse_import_queue(body.decode("utf-8", "replace")), None
    except LaunchpadError as error:
        return None, f"the import queue ({imports_url}): {error}"


def _wait_for_settle(
    *,
    read_queue: Callable[[], tuple[ImportQueueState | None, str | None]],
    read_template: Callable[[], tuple[TemplateState | None, str | None]],
    expected_count: int,
    timeout: float,
    interval: float,
) -> tuple[TemplateState | None, str | None]:
    """Poll the queue and template until the recorded upload has landed."""
    deadline = time.monotonic() + timeout
    while True:
        queue, queue_problem = read_queue()
        if queue_problem is not None or queue is None:
            return None, queue_problem or "the import queue was not determined"
        if queue.unsuccessful:
            names = ", ".join(
                f"{status} x{count}"
                for status, count in sorted(queue.unsuccessful.items())
            )
            return None, f"the import queue reports unsuccessful entries: {names}"
        if queue.pending == 0:
            template, template_problem = read_template()
            if template_problem is not None or template is None:
                return None, template_problem or "the template was not determined"
            if template.message_count == expected_count:
                return template, None
        if time.monotonic() >= deadline:
            return None, (f"the import queue did not settle within {timeout:g} seconds")
        time.sleep(interval)


def load_baseline(path: Path) -> dict[str, object]:
    """Read the committed baseline, or an empty document if it is absent."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        message = f"cannot read baseline {path}: {error}"
        raise LaunchpadError(message) from error
    if not isinstance(data, dict):
        message = f"baseline {path} is not a JSON object"
        raise LaunchpadError(message)
    return cast("dict[str, object]", data)


def _template_changed(baseline: dict[str, object], template: TemplateState) -> bool:
    """Return True when the template differs from the baseline entry."""
    previous = baseline.get("template")
    if not isinstance(previous, dict):
        return True
    return bool(
        previous.get("etag") != template.etag
        or previous.get("date_last_updated") != template.date_last_updated
    )


def _changed_languages(
    baseline: dict[str, object], languages: dict[str, LanguageState]
) -> tuple[dict[str, LanguageState], dict[str, LanguageState]]:
    """Return the (changed, new) languages relative to the baseline."""
    previous = baseline.get("languages")
    known = previous if isinstance(previous, dict) else {}
    changed: dict[str, LanguageState] = {}
    new: dict[str, LanguageState] = {}
    for code, state in languages.items():
        old = known.get(code)
        if not isinstance(old, dict):
            new[code] = state
        elif old.get("last_changed") != state.last_changed:
            changed[code] = state
    return changed, new


def _parse_moment(value: object) -> dt.datetime | None:
    """Parse an ISO-8601 or series-page timestamp into an aware UTC datetime."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = dt.datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=dt.timezone.utc
            )
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _template_is_self_upload(
    baseline: dict[str, object], template: TemplateState | None
) -> bool:
    """Return True when the live template is the pot the maintainer uploaded."""
    if template is None:
        return False
    uploaded = baseline.get("uploaded_pot")
    if not isinstance(uploaded, dict):
        return False
    count = uploaded.get("msgid_count")
    return isinstance(count, int) and template.message_count == count


def _upload_lower_bound(
    baseline: dict[str, object], template: TemplateState | None
) -> dt.datetime | None:
    """Return when the upload that is now live was recorded.

    The pot's public upload time is preferred, then the ``recorded_at``
    stamp. A baseline written before either existed falls back to its
    ``captured`` time, but only when the live template is the recorded pot;
    otherwise the bound would be unrelated to an upload.
    """
    uploaded = baseline.get("uploaded_pot")
    if not isinstance(uploaded, dict):
        return None
    uploaded_at = _parse_moment(uploaded.get("uploaded_at"))
    if uploaded_at is not None:
        return uploaded_at
    recorded = _parse_moment(uploaded.get("recorded_at"))
    if recorded is not None:
        return recorded
    if not _template_is_self_upload(baseline, template):
        return None
    return _parse_moment(baseline.get("captured"))


def _fallout_window(
    baseline: dict[str, object], template: TemplateState | None
) -> tuple[dt.datetime, dt.datetime] | None:
    """Return the settle window for the recorded upload, if it is live."""
    if not _template_is_self_upload(baseline, template):
        return None
    if template is None:
        return None
    lower = _upload_lower_bound(baseline, template)
    updated = _parse_moment(template.date_last_updated)
    if lower is None or updated is None:
        return None
    return lower, updated + IMPORT_SETTLE_MARGIN


def _classify_import_fallout(
    baseline: dict[str, object],
    template: TemplateState | None,
    languages: dict[str, LanguageState],
) -> tuple[
    bool,
    dict[str, LanguageState],
    dict[str, LanguageState],
    ImportFallout | None,
]:
    """Split changes into upstream work and the recorded upload's fallout."""
    template_changed = template is not None and _template_changed(baseline, template)
    template_fallout = bool(
        template_changed and _template_is_self_upload(baseline, template)
    )
    changed, new = _changed_languages(baseline, languages)
    window = _fallout_window(baseline, template)
    if window is None:
        return template_fallout, changed, new, None
    start, end = window
    fallout: dict[str, LanguageState] = {}
    fallout_new: dict[str, LanguageState] = {}
    for code, state in {**changed, **new}.items():
        moment = _parse_moment(state.last_changed)
        if moment is not None and start <= moment <= end:
            fallout[code] = state
            if code in new:
                fallout_new[code] = state
    changed = {code: state for code, state in changed.items() if code not in fallout}
    new = {code: state for code, state in new.items() if code not in fallout}
    result = ImportFallout(
        window_start=start.isoformat(),
        window_end=end.isoformat(),
        languages=fallout,
        new_languages=fallout_new,
    )
    return template_fallout, changed, new, result


def run_check(
    baseline: dict[str, object],
    *,
    api_url: str,
    html_url: str,
    pot_text: str | None = None,
    pot_problem: str | None = None,
) -> CheckResult:
    """Read both public surfaces and the local pot, then compare the baseline."""
    problems: list[str] = []
    template, template_problem = _read_template(api_url, baseline)
    if template_problem is not None:
        problems.append(template_problem)
    languages, languages_problem = _read_languages(html_url)
    if languages_problem is not None:
        problems.append(languages_problem)
    if pot_problem is not None:
        problems.append(pot_problem)

    template_changed = template is not None and _template_changed(baseline, template)
    if languages is None:
        changed: dict[str, LanguageState] = {}
        new: dict[str, LanguageState] = {}
        template_fallout = bool(
            template_changed and _template_is_self_upload(baseline, template)
        )
        fallout: ImportFallout | None = None
    else:
        template_fallout, changed, new, fallout = _classify_import_fallout(
            baseline, template, languages
        )
    if template_fallout:
        template_changed = False

    local, local_undetermined_reason = _local_result(pot_text, baseline)

    return CheckResult(
        template=template,
        languages=languages,
        problems=problems,
        template_changed=template_changed,
        changed_languages=changed,
        new_languages=new,
        local=local,
        local_undetermined_reason=local_undetermined_reason,
        template_fallout=template_fallout,
        fallout=fallout,
    )


def _language_line(code: str, state: LanguageState, status: str) -> str:
    """Format one language's change as a report line."""
    return (
        f"  {code} ({status}): {state.last_changed}, "
        f"{state.untranslated} untranslated, {state.suggestions} suggestions"
    )


def _report_local(result: CheckResult) -> None:
    """Print the local-pot section of the human-readable report."""
    if result.local is None:
        if result.local_undetermined_reason is not None:
            print(
                f"[info] local pot not determined: {result.local_undetermined_reason}"
            )
        return
    if not result.local.changed:
        print("Local pot is in sync with the last upload.")
        return
    print(
        f"Local pot is stale: {result.local.msgid_count} strings, "
        f"{len(result.local.added)} added, {len(result.local.removed)} removed"
    )
    for msgid in result.local.added[:5]:
        print(f"  added: {msgid!r}")
    for msgid in result.local.removed[:5]:
        print(f"  removed: {msgid!r}")
    print("  Regenerate and upload a new pot, then run --record-pot.")


def _report(result: CheckResult, baseline: dict[str, object]) -> None:
    """Print the human-readable report."""
    if result.changed:
        print("Launchpad translation changes since the baseline:")
        if result.template_changed and result.template is not None:
            print(f"  template: {result.template.date_last_updated}")
        for code, state in sorted(result.changed_languages.items()):
            print(_language_line(code, state, "changed"))
        for code, state in sorted(result.new_languages.items()):
            print(_language_line(code, state, "new"))
    else:
        captured = baseline.get("captured")
        suffix = f" (captured {captured})" if captured else ""
        print(f"No Launchpad translation changes since the baseline{suffix}.")

    if result.template_fallout or (result.fallout is not None and result.fallout.any):
        print("Expected upload import (no action):")
        if result.template_fallout and result.template is not None:
            print(f"  template: {result.template.date_last_updated}")
        if result.fallout is not None:
            print(
                f"  window: {result.fallout.window_start} to "
                f"{result.fallout.window_end}"
            )
            for code, state in sorted(result.fallout.languages.items()):
                status = (
                    "expected new"
                    if code in result.fallout.new_languages
                    else "expected"
                )
                print(_language_line(code, state, status))

    _report_local(result)

    for problem in result.problems:
        print(f"[FAIL] could not determine {problem}")


def _payload(result: CheckResult, baseline: dict[str, object]) -> dict[str, object]:
    """Build the machine-readable report consumed by the workflow."""
    languages: dict[str, object] = {}
    if result.languages is not None:
        for code, state in sorted(result.languages.items()):
            languages[code] = {
                "changed": code in result.changed_languages,
                "new": code in result.new_languages,
                "last_changed": state.last_changed,
                "untranslated": state.untranslated,
                "suggestions": state.suggestions,
            }
    template: dict[str, object] | None = None
    if result.template is not None:
        template = {
            "changed": result.template_changed,
            "date_last_updated": result.template.date_last_updated,
            "etag": result.template.etag,
            "message_count": result.template.message_count,
        }
    fallout: dict[str, object] = {
        "template": result.template_fallout,
        "window": None,
        "languages": {},
    }
    if result.fallout is not None:
        fallout["window"] = {
            "start": result.fallout.window_start,
            "end": result.fallout.window_end,
        }
        fallout["languages"] = {
            code: {
                "new": code in result.fallout.new_languages,
                "last_changed": state.last_changed,
                "untranslated": state.untranslated,
                "suggestions": state.suggestions,
            }
            for code, state in sorted(result.fallout.languages.items())
        }
    local: dict[str, object] = {
        "determined": result.local is not None,
        "changed": result.local_pot_changed,
        "added": result.local.added if result.local is not None else [],
        "removed": result.local.removed if result.local is not None else [],
        "msgid_count": result.local.msgid_count if result.local is not None else None,
        "reason": result.local_undetermined_reason,
    }
    return {
        "determined": result.determined,
        "problems": result.problems,
        "changed": result.changed,
        "local_pot_changed": result.local_pot_changed,
        "baseline_captured": baseline.get("captured"),
        "template": template,
        "import_fallout": fallout,
        "languages": languages,
        "local_pot": local,
    }


def _emit(result: CheckResult, baseline: dict[str, object], *, as_json: bool) -> None:
    """Write the report as JSON or as text."""
    if as_json:
        print(json.dumps(_payload(result, baseline), indent=2, ensure_ascii=False))
    else:
        _report(result, baseline)


def _build_baseline(
    template: TemplateState,
    languages: dict[str, LanguageState],
    now: dt.datetime,
) -> dict[str, object]:
    """Return the baseline document for the current Launchpad state."""
    return {
        "series": SERIES,
        "pot": POT,
        "captured": now.isoformat(),
        "template": {
            "date_last_updated": template.date_last_updated,
            "etag": template.etag,
            "message_count": template.message_count,
        },
        "languages": {
            code: {
                "last_changed": state.last_changed,
                "untranslated": state.untranslated,
                "suggestions": state.suggestions,
            }
            for code, state in sorted(languages.items())
        },
    }


def _expected_upload_count(previous: dict[str, object]) -> int | None:
    """Return the recorded pot's message count, if there is one."""
    uploaded = previous.get("uploaded_pot")
    if not isinstance(uploaded, dict):
        return None
    count = uploaded.get("msgid_count")
    return count if isinstance(count, int) else None


def _import_queue_review_url(imports_url: str, status: str) -> str:
    """Return the import queue filtered to one blocking status."""
    separator = "&" if "?" in imports_url else "?"
    return f"{imports_url}{separator}field.filter_status={status}"


def _report_unsuccessful_imports(
    unsuccessful: dict[str, int], imports_url: str
) -> None:
    """Report blocking import-queue entries and how to resolve them."""
    names = ", ".join(
        f"{status} x{count}" for status, count in sorted(unsuccessful.items())
    )
    print(
        "[FAIL] refusing to update the baseline: the import queue "
        f"reports unsuccessful entries: {names}"
    )
    status = next(iter(sorted(unsuccessful)))
    print(
        "Resolve them at "
        f"{_import_queue_review_url(imports_url, status)} (log in), then "
        "rerun --update --wait."
    )


def _queued_state(
    result: CheckResult, options: UpdateOptions
) -> tuple[TemplateState, dict[str, LanguageState]] | None:
    """Return the current state when the import queue is settled."""
    queue, problem = _read_import_queue(options.imports_url)
    if queue is None or problem is not None:
        print(
            "[FAIL] refusing to update the baseline: "
            f"{problem or 'the import queue was not determined'}"
        )
        return None
    if queue.pending:
        print(
            "[FAIL] refusing to update the baseline: the import queue still "
            f"has {queue.pending} pending entries; use --wait"
        )
        return None
    if queue.unsuccessful:
        _report_unsuccessful_imports(queue.unsuccessful, options.imports_url)
        return None
    if result.template is None or result.languages is None:
        return None
    return result.template, result.languages


def _waited_state(
    previous: dict[str, object], options: UpdateOptions
) -> tuple[TemplateState, dict[str, LanguageState]] | None:
    """Wait for the recorded upload to settle, then read its languages."""
    expected = _expected_upload_count(previous)
    if expected is None:
        print("[FAIL] refusing to wait: no uploaded pot is recorded")
        return None
    queue, queue_problem = _read_import_queue(options.imports_url)
    if queue is None or queue_problem is not None:
        print(
            "[FAIL] refusing to update the baseline: "
            f"{queue_problem or 'the import queue was not determined'}"
        )
        return None
    if queue.unsuccessful:
        _report_unsuccessful_imports(queue.unsuccessful, options.imports_url)
        return None
    settled, problem = _wait_for_settle(
        read_queue=lambda: _read_import_queue(options.imports_url),
        read_template=lambda: _read_template(options.api_url, {}),
        expected_count=expected,
        timeout=options.timeout,
        interval=options.interval,
    )
    if problem is not None or settled is None:
        print(
            "[FAIL] refusing to update the baseline: "
            f"{problem or 'the import queue did not settle'}"
        )
        return None
    languages, languages_problem = _read_languages(options.html_url)
    if languages is None or languages_problem is not None:
        print("[FAIL] refusing to update the baseline: the languages could not be read")
        if languages_problem is not None:
            print(f"[FAIL] could not determine {languages_problem}")
        return None
    return settled, languages


def _settled_state(
    result: CheckResult, previous: dict[str, object], options: UpdateOptions
) -> tuple[TemplateState, dict[str, LanguageState]] | None:
    """Return the state to record, or None when it is not safe to advance."""
    if options.wait:
        return _waited_state(previous, options)
    return _queued_state(result, options)


def _apply_update(
    result: CheckResult,
    previous: dict[str, object],
    path: Path,
    options: UpdateOptions,
) -> int:
    """Advance the committed baseline, refusing an incomplete or busy read."""
    if result.template is None or result.languages is None:
        print("[FAIL] refusing to update the baseline: the state could not be read")
        for problem in result.problems:
            print(f"[FAIL] could not determine {problem}")
        return 1
    state = _settled_state(result, previous, options)
    if state is None:
        return 1
    template, languages = state
    baseline = _build_baseline(template, languages, options.now)
    uploaded = previous.get("uploaded_pot")
    if isinstance(uploaded, dict):
        baseline["uploaded_pot"] = uploaded
    if options.dry_run:
        print(f"Dry run: would write {path} from the current Launchpad state.")
        return 0
    return _write_baseline(path, baseline)


def _uploaded_pot_section(
    pot_text: str, now: dt.datetime, uploaded_at: str | None = None
) -> dict[str, object]:
    """Return the uploaded-pot record for the current template's message set."""
    state = _pot_state(pot_text)
    section: dict[str, object] = {
        "msgid_count": len(state.msgids),
        "digest": state.digest,
        "msgids": list(state.msgids),
        "recorded_at": now.isoformat(),
    }
    if uploaded_at is not None:
        section["uploaded_at"] = uploaded_at
    return section


def _pot_upload_time(imports_url: str, now: dt.datetime) -> str | None:
    """Return the pot's latest public upload moment, or None when unreadable."""
    queue, problem = _read_import_queue(imports_url)
    if queue is None:
        print(f"[info] pot upload time not recorded: {problem}")
        return None
    if queue.pot_uploaded_at is None:
        print("[info] pot upload time not recorded: the queue does not list the pot")
        return None
    stamp = now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    if queue.pot_uploaded_at > stamp:
        return None
    return queue.pot_uploaded_at


def _apply_record_pot(
    pot_text: str | None,
    pot_problem: str | None,
    previous: dict[str, object],
    path: Path,
    options: RecordOptions,
) -> int:
    """Record the current pot's fingerprint as the last uploaded pot."""
    if pot_text is None:
        print("[FAIL] refusing to record the pot: the template could not be read")
        if pot_problem is not None:
            print(f"[FAIL] could not determine {pot_problem}")
        return 1
    baseline = dict(previous)
    baseline["uploaded_pot"] = _uploaded_pot_section(
        pot_text, options.now, options.uploaded_at
    )
    if options.dry_run:
        print(f"Dry run: would record the current pot in {path}.")
        return 0
    return _write_baseline(path, baseline)


def _write_baseline(path: Path, baseline: dict[str, object]) -> int:
    """Write the baseline document, returning a process exit code."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(baseline, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as error:
        print(f"[FAIL] cannot write baseline {path}: {error}")
        return 1
    print(f"Updated {path} (captured {baseline.get('captured')}).")
    return 0


def main() -> int:
    """Run the Launchpad translation check."""
    parser = argparse.ArgumentParser(
        description="Report Launchpad translation changes against a baseline"
    )
    parser.add_argument(
        "--api-url",
        default=DEFAULT_API_URL,
        help="Template JSON API resource (default: the live scantpaper template)",
    )
    parser.add_argument(
        "--html-url",
        default=DEFAULT_HTML_URL,
        help="Series translation page (default: the live trunk page)",
    )
    parser.add_argument(
        "--imports-url",
        default=DEFAULT_IMPORTS_URL,
        help="Public import queue page (default: the live trunk queue)",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=DEFAULT_BASELINE,
        help="Committed baseline file (default: po/launchpad-state.json)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the report as JSON for the workflow to consume",
    )
    parser.add_argument(
        "--pot",
        type=Path,
        default=None,
        help="Read the local template from this file instead of generating it",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Advance the baseline to the current state instead of reporting",
    )
    parser.add_argument(
        "--record-pot",
        action="store_true",
        help="Record the current pot's fingerprint as the last uploaded pot",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="With --update, wait for the import queue to settle before advancing",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=DEFAULT_POLL_INTERVAL,
        help="Seconds between --wait polls (default: 60)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_WAIT_TIMEOUT,
        help="Seconds before --wait gives up (default: 21600)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --update or --record-pot, report without writing anything",
    )
    parser.add_argument(
        "--fail-on-change",
        action="store_true",
        help="Exit non-zero when a change is detected (default: advisory)",
    )
    args = parser.parse_args()

    if args.wait and not args.update:
        parser.error("--wait requires --update")
    if args.poll_interval < 0:
        parser.error("--poll-interval must not be negative")
    if args.timeout < 0:
        parser.error("--timeout must not be negative")

    try:
        baseline = load_baseline(args.baseline)
    except LaunchpadError as error:
        print(f"[FAIL] {error}")
        return 1

    pot_text, pot_problem = _read_local_pot(args.pot)
    result = run_check(
        baseline,
        api_url=args.api_url,
        html_url=args.html_url,
        pot_text=pot_text,
        pot_problem=pot_problem,
    )
    now = dt.datetime.now(tz=dt.timezone.utc)

    if args.record_pot:
        return _apply_record_pot(
            pot_text,
            pot_problem,
            baseline,
            args.baseline,
            RecordOptions(
                uploaded_at=_pot_upload_time(args.imports_url, now),
                now=now,
                dry_run=args.dry_run,
            ),
        )

    if args.update:
        options = UpdateOptions(
            api_url=args.api_url,
            html_url=args.html_url,
            imports_url=args.imports_url,
            wait=args.wait,
            timeout=args.timeout,
            interval=args.poll_interval,
            dry_run=args.dry_run,
            now=now,
        )
        return _apply_update(result, baseline, args.baseline, options)

    _emit(result, baseline, as_json=args.json)

    if not result.determined:
        return 1
    return 1 if result.changed and args.fail_on_change else 0


if __name__ == "__main__":
    sys.exit(main())
