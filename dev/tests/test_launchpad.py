"""Tests for the Launchpad translation check dev/check_launchpad.py."""

from __future__ import annotations

import ast
import contextlib
import copy
import datetime as dt
import importlib.util
import io
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

import pytest

if TYPE_CHECKING:
    from types import ModuleType


class LanguageJson(TypedDict):
    """A language's entry in the JSON report."""

    changed: bool
    new: bool
    last_changed: str
    untranslated: int
    suggestions: int


class TemplateJson(TypedDict):
    """The template's entry in the JSON report."""

    changed: bool
    date_last_updated: str
    etag: str
    message_count: int | None


class ImportFalloutLanguageJson(TypedDict):
    """One language's entry in the import-fallout section."""

    new: bool
    last_changed: str
    untranslated: int
    suggestions: int


class ImportFalloutWindowJson(TypedDict):
    """The settle window bounding the recorded upload's fallout."""

    start: str
    end: str


class ImportFalloutJson(TypedDict):
    """The import-fallout section of the JSON report."""

    template: bool
    window: ImportFalloutWindowJson | None
    languages: dict[str, ImportFalloutLanguageJson]


class LocalPotJson(TypedDict):
    """The local-pot entry in the JSON report."""

    determined: bool
    changed: bool | None
    added: list[str]
    removed: list[str]
    msgid_count: int | None
    reason: str | None


class PayloadJson(TypedDict):
    """The JSON report the tool emits with --json."""

    determined: bool
    problems: list[str]
    changed: bool
    local_pot_changed: bool | None
    baseline_captured: str | None
    template: TemplateJson | None
    import_fallout: ImportFalloutJson
    languages: dict[str, LanguageJson]
    local_pot: LocalPotJson


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CHECK = REPO_ROOT / "dev" / "check_launchpad.py"
GENERATOR = REPO_ROOT / "dev" / "generate_pot.py"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "translations-check.yml"

_ETAG = '"fixture-etag"'
_DATE = "2026-09-27T14:19:54.066364+00:00"

# A trimmed but verbatim rendering of the rows on the real series page
# (fetched 2026-10-10): the per-language anchors, the optional
# ?show=untranslated / ?show=new_suggestions links, and the <time> elements.
_PAGE = """<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>Translations</title></head>
<body>
<table>
<tr class="stats language-af not-preferred-language">
  <td><a href="/scantpaper/trunk/+pots/scantpaper/af/+translate">Afrikaans</a></td>
  <td><span class="sortkey">000.00</span></td>
  <td>
    <span class="sortkey">549</span>
    <a href="/scantpaper/trunk/+pots/scantpaper/af/+translate?show=untranslated">549</a>
  </td>
  <td><span class="sortkey">0</span> 0</td>
  <td>
    <span class="sortkey">2026-09-27 15:24:49 UTC</span>
    <time title="2026-09-27 15:24:49 UTC" datetime="2026-09-27T15:24:49.094757+00:00">2026-09-27</time>
  </td>
</tr>
<tr class="stats language-de preferred-language">
  <td><a href="/scantpaper/trunk/+pots/scantpaper/de/+translate">German</a></td>
  <td><span class="sortkey">100.00</span></td>
  <td><span class="sortkey">0</span> 0</td>
  <td><span class="sortkey">0</span> 0</td>
  <td>
    <span class="sortkey">2026-09-27 14:13:16 UTC</span>
    <time title="2026-09-27 14:13:16 UTC" datetime="2026-09-27T14:13:16.839623+00:00">2026-09-27</time>
  </td>
</tr>
<tr class="stats language-it not-preferred-language">
  <td><a href="/scantpaper/trunk/+pots/scantpaper/it/+translate">Italian</a></td>
  <td><span class="sortkey">98.72</span></td>
  <td>
    <span class="sortkey">7</span>
    <a href="/scantpaper/trunk/+pots/scantpaper/it/+translate?show=untranslated">7</a>
  </td>
  <td>
    <span class="sortkey">14</span>
    <a href="/scantpaper/trunk/+pots/scantpaper/it/+translate?show=new_suggestions">14</a>
  </td>
  <td>
    <span class="sortkey">2026-09-27 16:07:54 UTC</span>
    <time title="2026-09-27 16:07:54 UTC" datetime="2026-09-27T16:07:54.872024+00:00">2026-09-27</time>
  </td>
</tr>
</table>
</body>
</html>
"""

_FR_ROW = """<tr class="stats language-fr not-preferred-language">
  <td><a href="/scantpaper/trunk/+pots/scantpaper/fr/+translate">French</a></td>
  <td><span class="sortkey">100.00</span></td>
  <td><span class="sortkey">0</span> 0</td>
  <td><span class="sortkey">0</span> 0</td>
  <td>
    <span class="sortkey">2026-09-27 15:00:00 UTC</span>
    <time title="2026-09-27 15:00:00 UTC" datetime="2026-09-27T15:00:00+00:00">2026-09-27</time>
  </td>
</tr>
</table>
"""

_PAGE_WITH_FR = _PAGE.replace("</table>", _FR_ROW)

_LANGUAGES = {
    "af": {
        "last_changed": "2026-09-27 15:24:49",
        "untranslated": 549,
        "suggestions": 0,
    },
    "de": {"last_changed": "2026-09-27 14:13:16", "untranslated": 0, "suggestions": 0},
    "it": {"last_changed": "2026-09-27 16:07:54", "untranslated": 7, "suggestions": 14},
}


def _api_text(
    *,
    message_count: int = 549,
    date_last_updated: str = _DATE,
    etag: str = _ETAG,
) -> str:
    """Return the template-resource JSON the tool consumes."""
    return json.dumps(
        {
            "message_count": message_count,
            "language_count": 36,
            "date_last_updated": date_last_updated,
            "http_etag": etag,
        }
    )


_EMPTY_IMPORTS = (
    "<html><body>There are no entries that match this filtering.</body></html>"
)
_IMPORT_CAPTURED = "2026-11-27T18:28:42.472960+00:00"
_IMPORT_API_DATE = "2026-11-27T21:03:41.455888+00:00"


def _language_row(
    code: str,
    name: str,
    last_changed: str,
    *,
    untranslated: int = 0,
    suggestions: int = 0,
) -> str:
    """Build one series-page language row for a fixture."""
    moment = last_changed.replace(" ", "T")
    return f"""<tr class="stats language-{code}">
  <td><a href="/scantpaper/trunk/+pots/scantpaper/{code}/+translate">{name}</a></td>
  <td><span class="sortkey">0.0</span></td>
  <td>
    <span class="sortkey">{untranslated}</span>
    <a href="/scantpaper/trunk/+pots/scantpaper/{code}/+translate?show=untranslated">{untranslated}</a>
  </td>
  <td>
    <span class="sortkey">{suggestions}</span>
    <a href="/scantpaper/trunk/+pots/scantpaper/{code}/+translate?show=new_suggestions">{suggestions}</a>
  </td>
  <td>
    <span class="sortkey">{last_changed} UTC</span>
    <time title="{last_changed} UTC" datetime="{moment}+00:00">{last_changed[:10]}</time>
  </td>
</tr>"""


def _page(*rows: str) -> str:
    """Build a series-page fixture from language rows."""
    return "<html><body><table>" + "".join(rows) + "</table></body></html>"


def _import_row(status: str) -> str:
    """Build one import-queue entry with the given status class suffix."""
    label = status.replace("_", " ").title()
    return (
        '<tr class="import_entry_row"><td class="import_source">po/x.po</td>'
        f'<td class="import_status"><span class="translationimportstatus{status}">'
        f"{label}</span></td></tr>"
    )


def _queued_upload(source: str, status: str, uploaded_at: str) -> str:
    """Build one import entry with its source name and upload moment."""
    label = status.replace("_", " ").title()
    return (
        '<tr class="import_entry_row">'
        f'<td class="import_source">'
        f'<a href="https://launchpadlibrarian.net/1/x">{source}</a> in '
        '<a href="/scantpaper/trunk">scantpaper trunk series</a></td>'
        f'<td class="import_status"><span class="translationimportstatus{status}">'
        f"{label}</span></td></tr>"
        '<tr class="lesser secondary"><td colspan="3">Uploaded by '
        '<a href="https://launchpad.net/~x">X</a> on '
        f"<span>{uploaded_at} UTC</span></td></tr>"
    )


# A template exercising the message-set parsing: a header entry, a multi-line
# msgid, a plural entry, and `#:` reference comments that must be ignored.
_POT = """\
# messages.pot
msgid ""
msgstr ""
"Project-Id-Version: scantpaper\\n"
"POT-Creation-Date: 2026-10-10\\n"

#: app_window.py:480
msgid "Save image"
msgstr ""

#: app_window.py:481
msgid ""
"Save and "
"rescan"
msgstr ""

#: app_window.py:482
msgid "%dMb free in %s."
msgid_plural "%dMb free in %s."
msgstr[0] ""
msgstr[1] ""
"""


def _pot_with(msgids: list[str]) -> str:
    """Build a template whose non-empty msgids are exactly ``msgids``."""
    blocks = []
    for i, msgid in enumerate(msgids):
        blocks.append(f'#: a.py:{i}\nmsgid {json.dumps(msgid)}\nmsgstr ""\n')
    return 'msgid ""\nmsgstr ""\n\n' + "\n".join(blocks)


def _baseline(languages: dict[str, object] | None = None) -> dict[str, object]:
    """Return a baseline matching the page and API fixtures."""
    return {
        "series": "trunk",
        "pot": "scantpaper",
        "captured": "2026-09-27T16:10:00+00:00",
        "template": {
            "date_last_updated": _DATE,
            "etag": _ETAG,
            "message_count": 549,
        },
        "languages": copy.deepcopy(_LANGUAGES) if languages is None else languages,
    }


def _import_baseline(
    *, recorded_at: str | None = None, uploaded_at: str | None = None
) -> dict[str, object]:
    """Return the 2026-11-27 stale-baseline fixture."""
    baseline = _baseline()
    languages = baseline["languages"]
    assert isinstance(languages, dict)
    languages["ru"] = {
        "last_changed": "2026-09-27 14:19:37",
        "untranslated": 26,
        "suggestions": 0,
    }
    baseline["captured"] = _IMPORT_CAPTURED
    baseline["template"] = {
        "date_last_updated": "2026-10-11T09:45:21.437164+00:00",
        "etag": '"old-etag"',
        "message_count": 550,
    }
    uploaded: dict[str, object] = {
        "msgid_count": 3,
        "digest": "x",
        "msgids": ["%dMb free in %s.", "Save and rescan", "Save image"],
    }
    if recorded_at is not None:
        uploaded["recorded_at"] = recorded_at
    if uploaded_at is not None:
        uploaded["uploaded_at"] = uploaded_at
    baseline["uploaded_pot"] = uploaded
    return baseline


def _import_api(*, message_count: int = 3) -> str:
    """Return the template resource for the 2026-11-27 import fixture."""
    return _api_text(
        message_count=message_count,
        date_last_updated=_IMPORT_API_DATE,
        etag='"new-etag"',
    )


def _run(
    tmp_path: Path,
    *flags: str,
    baseline: dict[str, object] | str | None = None,
    page: str | None = None,
    api: str | None = None,
    pot: str | Path | None = _POT,
    imports: str | Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run dev/check_launchpad.py over file:// fixtures in ``tmp_path``.

    ``baseline`` is written to launchpad-state.json-style file; ``None`` writes
    the default matching baseline, a dict writes those contents, a raw string
    is written verbatim (for malformed files), and the sentinel string
    ``"keep"`` leaves whatever is already there untouched. ``pot`` is written
    to a template file and passed via ``--pot``; a ``Path`` is passed directly
    without writing it, and ``None`` omits the option so the tool falls back to
    generating the template on demand. ``imports`` is written to an import-queue
    fixture and passed via ``--imports-url``; a ``Path`` is passed directly
    without writing it.
    """
    baseline_path = tmp_path / "launchpad-state.json"
    if baseline != "keep":
        to_write = _baseline() if baseline is None else baseline
        if isinstance(to_write, dict):
            baseline_path.write_text(json.dumps(to_write, indent=2), encoding="utf-8")
        else:
            baseline_path.write_text(to_write, encoding="utf-8")

    (tmp_path / "api.json").write_text(
        api if api is not None else _api_text(), encoding="utf-8"
    )
    (tmp_path / "page.html").write_text(
        page if page is not None else _PAGE, encoding="utf-8"
    )
    if isinstance(imports, Path):
        imports_url = imports.as_uri()
    else:
        (tmp_path / "imports.html").write_text(
            imports if imports is not None else _EMPTY_IMPORTS,
            encoding="utf-8",
        )
        imports_url = (tmp_path / "imports.html").as_uri()

    args = [
        "--baseline",
        str(baseline_path),
        "--api-url",
        (tmp_path / "api.json").as_uri(),
        "--html-url",
        (tmp_path / "page.html").as_uri(),
        "--imports-url",
        imports_url,
    ]
    if isinstance(pot, str):
        pot_path = tmp_path / "pot.pot"
        pot_path.write_text(pot, encoding="utf-8")
        args += ["--pot", str(pot_path)]
    elif isinstance(pot, Path):
        args += ["--pot", str(pot)]
    args += list(flags)

    check = _load_check()
    out = io.StringIO()
    err = io.StringIO()
    old_argv = sys.argv
    sys.argv = ["check_launchpad.py", *args]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                returncode = check.main()
            except SystemExit as exc:
                returncode = int(exc.code or 0)
    finally:
        sys.argv = old_argv
    return subprocess.CompletedProcess(args, returncode, out.getvalue(), err.getvalue())


def _payload(result: subprocess.CompletedProcess[str]) -> PayloadJson:
    """Return the --json report as a typed dict."""
    return cast("PayloadJson", json.loads(result.stdout))


@pytest.mark.integration
def test_unchanged_reports_no_changes(tmp_path: Path) -> None:
    """A run whose template and languages match the baseline reports nothing."""
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "No Launchpad translation changes since" in result.stdout

    payload = _payload(_run(tmp_path, "--json"))
    assert payload["determined"] is True
    assert payload["changed"] is False
    assert payload["template"] is not None
    assert payload["template"]["changed"] is False
    assert all(lang["changed"] is False for lang in payload["languages"].values())


@pytest.mark.integration
def test_template_change_is_reported(tmp_path: Path) -> None:
    """A moved template is reported as a change, exiting successfully."""
    baseline = _baseline()
    baseline["template"] = {"date_last_updated": _DATE, "etag": '"stale-etag"'}
    result = _run(tmp_path, "--json", baseline=baseline)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["changed"] is True
    assert payload["template"] is not None
    assert payload["template"]["changed"] is True
    assert payload["template"]["etag"] == _ETAG


@pytest.mark.integration
def test_translation_change_is_reported_with_template_unchanged(tmp_path: Path) -> None:
    """A language that moved while the template did not is still reported."""
    baseline = _baseline()
    assert isinstance(baseline["languages"], dict)
    it = baseline["languages"]["it"]
    assert isinstance(it, dict)
    it["last_changed"] = "2026-09-27 12:00:00"
    result = _run(tmp_path, baseline=baseline)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "it (changed): 2026-09-27 16:07:54" in result.stdout

    payload = _payload(_run(tmp_path, "--json", baseline=baseline))
    assert payload["changed"] is True
    assert payload["template"] is not None
    assert payload["template"]["changed"] is False
    assert payload["languages"]["it"]["changed"] is True
    assert payload["languages"]["it"]["last_changed"] == "2026-09-27 16:07:54"


@pytest.mark.integration
def test_new_language_is_reported(tmp_path: Path) -> None:
    """A locale absent from the baseline is reported as new."""
    result = _run(tmp_path, "--json", page=_PAGE_WITH_FR)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["changed"] is True
    assert payload["languages"]["fr"]["new"] is True


@pytest.mark.integration
def test_unparseable_page_is_not_determined(tmp_path: Path) -> None:
    """A page with no language rows is reported as not determined, non-zero."""
    result = _run(tmp_path, page="<html><body>broken</body></html>")
    assert result.returncode != 0
    assert "could not determine the languages" in result.stdout

    payload = _payload(
        _run(tmp_path, "--json", page="<html><body>broken</body></html>")
    )
    assert payload["determined"] is False
    assert payload["template"] is not None
    assert payload["languages"] == {}


@pytest.mark.integration
def test_api_failure_still_reports_languages(tmp_path: Path) -> None:
    """An unreadable template does not hide the per-language result."""
    result = _run(tmp_path, "--json", api="not json")
    assert result.returncode != 0
    payload = _payload(result)
    assert payload["determined"] is False
    assert payload["problems"]
    assert set(payload["languages"]) == {"af", "de", "it"}


@pytest.mark.integration
def test_template_change_is_reported_when_languages_fail(tmp_path: Path) -> None:
    """A readable template change survives an unreadable series page."""
    baseline = _baseline()
    baseline["template"] = {
        "date_last_updated": _DATE,
        "etag": '"stale-etag"',
        "message_count": 549,
    }
    result = _run(
        tmp_path,
        "--json",
        baseline=baseline,
        page="<html><body>broken</body></html>",
    )
    assert result.returncode != 0
    payload = _payload(result)
    assert payload["template"] is not None
    assert payload["template"]["changed"] is True
    assert payload["languages"] == {}


@pytest.mark.integration
def test_fail_on_change_exit_codes(tmp_path: Path) -> None:
    """--fail-on-change is the only way a detected change fails the run."""
    baseline = _baseline()
    assert isinstance(baseline["languages"], dict)
    it = baseline["languages"]["it"]
    assert isinstance(it, dict)
    it["last_changed"] = "2026-09-27 12:00:00"
    assert _run(tmp_path, "--fail-on-change", baseline=baseline).returncode == 1
    assert _run(tmp_path, "--fail-on-change").returncode == 0


@pytest.mark.integration
def test_update_advances_baseline_then_reports_unchanged(tmp_path: Path) -> None:
    """--update absorbs the current state; the next run is then quiet."""
    result = _run(tmp_path, "--update", baseline={})
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert updated["template"]["etag"] == _ETAG
    assert set(updated["languages"]) == {"af", "de", "it"}

    quiet = _run(tmp_path, "--json", baseline="keep")
    assert quiet.returncode == 0, quiet.stdout + quiet.stderr
    assert _payload(quiet)["changed"] is False


@pytest.mark.integration
def test_update_refused_when_not_determined(tmp_path: Path) -> None:
    """A partial read can never silently advance the baseline."""
    baseline_path = tmp_path / "launchpad-state.json"
    baseline_path.write_text(json.dumps(_baseline(), indent=2), encoding="utf-8")
    before = baseline_path.read_text(encoding="utf-8")
    result = _run(
        tmp_path,
        "--update",
        baseline="keep",
        page="<html><body>broken</body></html>",
    )
    assert result.returncode == 1
    assert "refusing to update the baseline" in result.stdout
    assert baseline_path.read_text(encoding="utf-8") == before


@pytest.mark.integration
def test_update_dry_run_writes_nothing(tmp_path: Path) -> None:
    """--dry-run reports without touching the baseline."""
    baseline_path = tmp_path / "launchpad-state.json"
    result = _run(tmp_path, "--update", "--dry-run", baseline={})
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Dry run" in result.stdout
    assert baseline_path.read_text(encoding="utf-8") == "{}"


def _load_check() -> ModuleType:
    """Import dev/check_launchpad.py directly, bypassing the dev namespace."""
    cached = sys.modules.get("cl")
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location("cl", str(CHECK))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["cl"] = module
    spec.loader.exec_module(module)
    return module


def test_http_headers_ask_caches_to_revalidate() -> None:
    """A read carries the no-cache directive so a stale snapshot is not reused."""
    check = _load_check()
    headers = check._request_headers(None)
    assert headers["Cache-Control"] == "no-cache"
    assert headers["User-Agent"]
    assert "If-None-Match" not in headers


def test_conditional_headers_keep_no_cache() -> None:
    """A conditional read keeps its entity tag alongside the no-cache directive."""
    check = _load_check()
    headers = check._request_headers(_ETAG)
    assert headers["If-None-Match"] == _ETAG
    assert headers["Cache-Control"] == "no-cache"


def test_fingerprint_pot_parses_the_message_set() -> None:
    """A template's fingerprint is its sorted, unique, decoded msgids."""
    check = _load_check()
    assert check.fingerprint_pot(_POT) == [
        "%dMb free in %s.",
        "Save and rescan",
        "Save image",
    ]


@pytest.mark.integration
def test_local_pot_new_string_is_stale(tmp_path: Path) -> None:
    """A new msgid absent from the last upload makes the local pot stale."""
    baseline = _baseline()
    baseline["uploaded_pot"] = {
        "msgid_count": 2,
        "digest": "x",
        "msgids": ["Save image", "Save and rescan"],
    }
    result = _run(tmp_path, "--json", baseline=baseline)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["local_pot_changed"] is True
    assert payload["local_pot"]["changed"] is True
    assert payload["local_pot"]["added"] == ["%dMb free in %s."]
    assert payload["local_pot"]["removed"] == []
    assert payload["local_pot"]["msgid_count"] == 3
    assert payload["changed"] is False


@pytest.mark.integration
def test_local_pot_reordering_and_refs_are_ignored(tmp_path: Path) -> None:
    """Moving strings between files or reordering does not signal a change."""
    baseline = _baseline()
    baseline["uploaded_pot"] = {
        "msgid_count": 3,
        "digest": "x",
        "msgids": ["%dMb free in %s.", "Save and rescan", "Save image"],
    }
    reordered = _pot_with(["Save image", "%dMb free in %s.", "Save and rescan"])
    result = _run(tmp_path, "--json", baseline=baseline, pot=reordered)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["local_pot_changed"] is False
    assert payload["local_pot"]["changed"] is False
    assert payload["local_pot"]["added"] == []
    assert payload["local_pot"]["removed"] == []


@pytest.mark.integration
def test_local_pot_header_only_change_is_unchanged(tmp_path: Path) -> None:
    """A regenerated template whose msgid set matches the last upload is clean."""
    baseline = _baseline()
    baseline["uploaded_pot"] = {
        "msgid_count": 3,
        "digest": "x",
        "msgids": ["%dMb free in %s.", "Save and rescan", "Save image"],
    }
    header_tweaked = _POT.replace(
        "POT-Creation-Date: 2026-10-10", "POT-Creation-Date: 2026-10-11"
    )
    result = _run(tmp_path, "--json", baseline=baseline, pot=header_tweaked)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _payload(result)["local_pot_changed"] is False


@pytest.mark.integration
def test_record_pot_stamps_then_reports_unchanged(tmp_path: Path) -> None:
    """--record-pot records the current pot; the next run is then clean."""
    baseline = _baseline()
    result = _run(tmp_path, "--record-pot", baseline=baseline)
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert set(updated["uploaded_pot"]["msgids"]) == {
        "%dMb free in %s.",
        "Save and rescan",
        "Save image",
    }
    assert updated["uploaded_pot"]["msgid_count"] == 3
    recorded = dt.datetime.fromisoformat(updated["uploaded_pot"]["recorded_at"])
    assert recorded.tzinfo is not None
    assert recorded.utcoffset() == dt.timedelta(0)
    assert updated["template"]["etag"] == _ETAG

    quiet = _run(tmp_path, "--json", baseline="keep")
    assert quiet.returncode == 0, quiet.stdout + quiet.stderr
    assert _payload(quiet)["local_pot_changed"] is False


@pytest.mark.integration
def test_record_pot_records_the_public_upload_time(tmp_path: Path) -> None:
    """The queue's pot timestamp is recorded with the fingerprint."""
    baseline = _baseline()
    imports = _page(
        _queued_upload("scantpaper/scantpaper.pot", "IMPORTED", "2026-12-13 07:09:33")
    )
    result = _run(tmp_path, "--record-pot", baseline=baseline, imports=imports)
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert updated["uploaded_pot"]["uploaded_at"] == "2026-12-13 07:09:33"


@pytest.mark.integration
def test_record_pot_without_a_pot_entry_omits_the_upload_time(
    tmp_path: Path,
) -> None:
    """A queue without the pot leaves the upload time absent."""
    baseline = _baseline()
    imports = _page(
        _queued_upload("scantpaper/de.po", "IMPORTED", "2026-12-13 07:09:33")
    )
    result = _run(tmp_path, "--record-pot", baseline=baseline, imports=imports)
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert "uploaded_at" not in updated["uploaded_pot"]


@pytest.mark.integration
def test_record_pot_ignores_a_future_pot_upload(tmp_path: Path) -> None:
    """A pot timestamp after the stamp is not recorded."""
    baseline = _baseline()
    imports = _page(
        _queued_upload("scantpaper/scantpaper.pot", "IMPORTED", "2099-01-01 00:00:00")
    )
    result = _run(tmp_path, "--record-pot", baseline=baseline, imports=imports)
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert "uploaded_at" not in updated["uploaded_pot"]


@pytest.mark.integration
def test_record_pot_with_an_unreadable_queue_still_records(
    tmp_path: Path,
) -> None:
    """A missing queue does not block recording the fingerprint."""
    baseline = _baseline()
    missing = tmp_path / "missing-imports.html"
    result = _run(tmp_path, "--record-pot", baseline=baseline, imports=missing)
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert updated["uploaded_pot"]["msgid_count"] == 3
    assert "uploaded_at" not in updated["uploaded_pot"]
    assert "pot upload time not recorded" in result.stdout


@pytest.mark.integration
def test_local_pot_without_record_is_not_unchanged(tmp_path: Path) -> None:
    """No recorded upload is reported as not determined, not as unchanged."""
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "local pot not determined" in result.stdout

    payload = _payload(_run(tmp_path, "--json"))
    assert payload["local_pot"]["determined"] is False
    assert payload["local_pot"]["changed"] is None
    reason = payload["local_pot"]["reason"]
    assert reason is not None
    assert "no pot upload is recorded" in reason
    assert payload["local_pot_changed"] is None
    assert payload["changed"] is False


@pytest.mark.integration
def test_record_pot_refused_when_pot_unreadable(tmp_path: Path) -> None:
    """An unreadable pot can never be recorded into the baseline."""
    baseline_path = tmp_path / "launchpad-state.json"
    baseline_path.write_text(json.dumps(_baseline(), indent=2), encoding="utf-8")
    before = baseline_path.read_text(encoding="utf-8")
    missing = tmp_path / "missing.pot"
    result = _run(tmp_path, "--record-pot", baseline="keep", pot=missing)
    assert result.returncode == 1
    assert "refusing to record the pot" in result.stdout
    assert baseline_path.read_text(encoding="utf-8") == before


@pytest.mark.integration
def test_malformed_baseline_fails(tmp_path: Path) -> None:
    """An unparsable baseline is a hard failure, not a silent reset."""
    result = _run(tmp_path, baseline="not json")
    assert result.returncode != 0
    assert "cannot read baseline" in result.stdout


@pytest.mark.integration
def test_baseline_that_is_not_an_object_fails(tmp_path: Path) -> None:
    """A JSON baseline that is not an object is a hard failure."""
    result = _run(tmp_path, baseline="[1, 2]")
    assert result.returncode != 0
    assert "not a JSON object" in result.stdout


@pytest.mark.integration
def test_saved_page_snippet_parses_italian(tmp_path: Path) -> None:
    """The saved page snippet yields Italian's real last-changed and counts."""
    result = _run(tmp_path, "--json")
    assert result.returncode == 0, result.stdout + result.stderr
    it = _payload(result)["languages"]["it"]
    assert it["last_changed"] == "2026-09-27 16:07:54"
    assert it["untranslated"] == 7
    assert it["suggestions"] == 14
    de = _payload(result)["languages"]["de"]
    assert de["last_changed"] == "2026-09-27 14:13:16"
    assert de["untranslated"] == 0
    assert de["suggestions"] == 0


def test_upload_lower_bound_prefers_recorded_at() -> None:
    """A recorded upload time is the start of the settle window."""
    check = _load_check()
    template = check.TemplateState(
        date_last_updated=_IMPORT_API_DATE, etag='"new"', message_count=3
    )
    baseline = {
        "captured": _IMPORT_CAPTURED,
        "uploaded_pot": {
            "msgid_count": 3,
            "recorded_at": "2026-11-27T19:00:00+00:00",
        },
    }
    assert check._upload_lower_bound(baseline, template) == dt.datetime(
        2026, 11, 27, 19, 0, tzinfo=dt.timezone.utc
    )


def test_upload_lower_bound_falls_back_to_captured() -> None:
    """An older baseline uses captured when the live template is its pot."""
    check = _load_check()
    template = check.TemplateState(
        date_last_updated=_IMPORT_API_DATE, etag='"new"', message_count=3
    )
    baseline = {"captured": _IMPORT_CAPTURED, "uploaded_pot": {"msgid_count": 3}}
    assert check._upload_lower_bound(baseline, template) == dt.datetime.fromisoformat(
        _IMPORT_CAPTURED
    )


def test_upload_lower_bound_requires_a_matching_template() -> None:
    """No fallback is invented when the live template is a different pot."""
    check = _load_check()
    template = check.TemplateState(
        date_last_updated=_IMPORT_API_DATE, etag='"new"', message_count=4
    )
    baseline = {"captured": _IMPORT_CAPTURED, "uploaded_pot": {"msgid_count": 3}}
    assert check._upload_lower_bound(baseline, template) is None


def test_upload_lower_bound_prefers_the_upload_time() -> None:
    """The public upload time wins over the later recording stamp."""
    check = _load_check()
    template = check.TemplateState(
        date_last_updated=_IMPORT_API_DATE, etag='"new"', message_count=3
    )
    baseline = {
        "captured": _IMPORT_CAPTURED,
        "uploaded_pot": {
            "msgid_count": 3,
            "recorded_at": "2026-11-27 21:05:00",
            "uploaded_at": "2026-11-27 20:45:00",
        },
    }
    assert check._upload_lower_bound(baseline, template) == dt.datetime.fromisoformat(
        "2026-11-27T20:45:00+00:00"
    )


@pytest.mark.integration
def test_slow_import_is_expected_fallout(tmp_path: Path) -> None:
    """An import inside the window is fallout; later work stays upstream."""
    baseline = _import_baseline(recorded_at=_IMPORT_CAPTURED)
    page = _page(
        _language_row("af", "Afrikaans", "2026-11-27 20:51:55", untranslated=676),
        _language_row("ru", "Russian", "2026-11-30 09:47:19", suggestions=27),
        _language_row("ie", "Interlingue", "2026-11-30 09:38:47", untranslated=422),
    )
    result = _run(tmp_path, "--json", baseline=baseline, page=page, api=_import_api())
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["changed"] is True
    assert payload["template"] is not None
    assert payload["template"]["changed"] is False
    assert payload["import_fallout"]["template"] is True
    window = payload["import_fallout"]["window"]
    assert window is not None
    assert window["start"] == _IMPORT_CAPTURED
    assert set(payload["import_fallout"]["languages"]) == {"af"}
    assert payload["languages"]["af"]["changed"] is False
    assert payload["languages"]["ru"]["changed"] is True
    assert payload["languages"]["ie"]["new"] is True

    text = _run(tmp_path, baseline=baseline, page=page, api=_import_api())
    assert "af (expected): 2026-11-27 20:51:55" in text.stdout
    assert "ru (changed): 2026-11-30 09:47:19" in text.stdout


@pytest.mark.integration
def test_settle_window_starts_at_the_pot_upload_time(tmp_path: Path) -> None:
    """A late stamp no longer hides an import that finished before it."""
    baseline = _import_baseline(
        recorded_at="2026-11-27 21:05:00",
        uploaded_at="2026-11-27 20:45:00",
    )
    page = _page(
        _language_row("af", "Afrikaans", "2026-11-27 20:51:55", untranslated=676)
    )
    result = _run(tmp_path, "--json", baseline=baseline, page=page, api=_import_api())
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    window = payload["import_fallout"]["window"]
    assert window is not None
    assert window["start"] == "2026-11-27T20:45:00+00:00"
    assert set(payload["import_fallout"]["languages"]) == {"af"}
    assert payload["languages"]["af"]["changed"] is False
    assert payload["changed"] is False


@pytest.mark.integration
def test_expected_fallout_alone_reports_no_upstream_change(tmp_path: Path) -> None:
    """Fallout without later work is not an upstream change."""
    baseline = _import_baseline()
    page = _page(
        _language_row("af", "Afrikaans", "2026-11-27 20:51:55", untranslated=676)
    )
    result = _run(tmp_path, "--json", baseline=baseline, page=page, api=_import_api())
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["changed"] is False
    assert payload["template"] is not None
    assert payload["template"]["changed"] is False
    assert payload["import_fallout"]["template"] is True
    assert set(payload["import_fallout"]["languages"]) == {"af"}
    assert payload["languages"]["af"]["changed"] is False

    text = _run(tmp_path, baseline=baseline, page=page, api=_import_api())
    assert "No Launchpad translation changes since" in text.stdout
    assert "Expected upload import (no action):" in text.stdout
    failed = _run(
        tmp_path,
        "--fail-on-change",
        baseline=baseline,
        page=page,
        api=_import_api(),
    )
    assert failed.returncode == 0


@pytest.mark.integration
def test_template_with_a_different_message_count_is_upstream(
    tmp_path: Path,
) -> None:
    """A different message set is not our uploaded pot."""
    baseline = _import_baseline()
    page = _page(
        _language_row("af", "Afrikaans", "2026-11-27 20:51:55", untranslated=676)
    )
    result = _run(
        tmp_path,
        "--json",
        baseline=baseline,
        page=page,
        api=_import_api(message_count=4),
    )
    payload = _payload(result)
    assert payload["changed"] is True
    assert payload["template"] is not None
    assert payload["template"]["changed"] is True
    assert payload["import_fallout"]["template"] is False
    assert payload["import_fallout"]["window"] is None
    assert payload["import_fallout"]["languages"] == {}
    assert payload["languages"]["af"]["changed"] is True


@pytest.mark.integration
def test_new_language_inside_the_window_is_expected_fallout(
    tmp_path: Path,
) -> None:
    """A language the upload adds is fallout, not a new upstream language."""
    baseline = _import_baseline()
    page = _page(
        _language_row("af", "Afrikaans", "2026-11-27 20:51:55", untranslated=676),
        _language_row("fr", "French", "2026-11-27 20:55:00"),
    )
    result = _run(tmp_path, "--json", baseline=baseline, page=page, api=_import_api())
    payload = _payload(result)
    assert payload["changed"] is False
    assert payload["import_fallout"]["languages"]["fr"]["new"] is True
    assert payload["languages"]["fr"]["new"] is False


@pytest.mark.integration
def test_real_change_after_the_window_is_reported(tmp_path: Path) -> None:
    """A language moved after the settle window remains upstream work."""
    baseline = _import_baseline()
    page = _page(_language_row("de", "German", "2026-11-30 10:00:00"))
    result = _run(tmp_path, "--json", baseline=baseline, page=page, api=_import_api())
    payload = _payload(result)
    assert payload["changed"] is True
    assert payload["languages"]["de"]["changed"] is True
    assert payload["import_fallout"]["languages"] == {}


def test_parse_import_queue_empty() -> None:
    """The empty queue is a clean, settled state."""
    check = _load_check()
    state = check.parse_import_queue(_EMPTY_IMPORTS)
    assert state.pending == 0
    assert state.settled == 0
    assert state.unsuccessful == {}
    assert state.clean is True


def test_parse_import_queue_classifies_every_status() -> None:
    """Approved waits, Imported/Deleted are done, the rest need a human."""
    check = _load_check()
    statuses = [
        "APPROVED",
        "IMPORTED",
        "DELETED",
        "FAILED",
        "BLOCKED",
        "NEEDS_REVIEW",
        "NEEDS_INFORMATION",
    ]
    html = (
        "<html><body><table>"
        + "".join(_import_row(status) for status in statuses)
        + "</table></body></html>"
    )
    state = check.parse_import_queue(html)
    assert state.pending == 1
    assert state.settled == 2
    assert state.unsuccessful == {
        "FAILED": 1,
        "BLOCKED": 1,
        "NEEDS_REVIEW": 1,
        "NEEDS_INFORMATION": 1,
    }
    assert state.clean is False


def test_parse_import_queue_unknown_status_is_not_determined() -> None:
    """An unrecognised status class is a hard parse failure."""
    check = _load_check()
    with pytest.raises(check.LaunchpadError):
        check.parse_import_queue(_import_row("SOMETHING_ELSE"))


def test_parse_import_queue_unrecognised_page_is_not_determined() -> None:
    """A page with neither entries nor the empty marker cannot be read."""
    check = _load_check()
    with pytest.raises(check.LaunchpadError):
        check.parse_import_queue("<html><body>broken</body></html>")


def test_parse_import_queue_row_without_status_is_not_determined() -> None:
    """Every entry row must carry a readable status."""
    check = _load_check()
    html = (
        '<html><body><table><tr class="import_entry_row">'
        "<td>no status</td></tr></table></body></html>"
    )
    with pytest.raises(check.LaunchpadError):
        check.parse_import_queue(html)


def test_parse_import_queue_text_status_fallback() -> None:
    """The visible status text is used when the class is absent."""
    check = _load_check()
    html = (
        '<html><body><table><tr class="import_entry_row">'
        '<td class="import_status">Approved</td></tr></table></body></html>'
    )
    assert check.parse_import_queue(html).pending == 1


def test_parse_import_queue_records_pot_upload_time() -> None:
    """The queue exposes the latest pot upload and ignores catalog uploads."""
    check = _load_check()
    html = _page(
        _queued_upload("scantpaper/scantpaper.pot", "IMPORTED", "2026-12-13 07:09:33"),
        _queued_upload("scantpaper/de.po", "IMPORTED", "2026-12-13 07:09:34"),
        _queued_upload("scantpaper/scantpaper.pot", "IMPORTED", "2026-12-13 07:09:35"),
    )
    state = check.parse_import_queue(html)
    assert state.pot_uploaded_at == "2026-12-13 07:09:35"
    assert state.pending == 0
    assert state.settled == 3


def test_parse_import_queue_without_pot_has_no_upload_time() -> None:
    """Catalog uploads alone do not supply the pot's upload time."""
    check = _load_check()
    html = _page(_queued_upload("scantpaper/de.po", "IMPORTED", "2026-12-13 07:09:33"))
    assert check.parse_import_queue(html).pot_uploaded_at is None


@pytest.mark.integration
def test_update_refuses_while_an_import_is_pending(tmp_path: Path) -> None:
    """A pending import blocks an explicit baseline advance."""
    baseline_path = tmp_path / "launchpad-state.json"
    baseline_path.write_text(json.dumps(_baseline(), indent=2), encoding="utf-8")
    before = baseline_path.read_text(encoding="utf-8")
    result = _run(
        tmp_path,
        "--update",
        baseline="keep",
        imports=_import_row("APPROVED"),
    )
    assert result.returncode == 1
    assert "pending entries" in result.stdout
    assert baseline_path.read_text(encoding="utf-8") == before


@pytest.mark.integration
def test_update_refuses_an_unsuccessful_import(tmp_path: Path) -> None:
    """A failed import must not be advanced over."""
    result = _run(
        tmp_path,
        "--update",
        baseline="keep",
        imports=_import_row("FAILED"),
    )
    assert result.returncode == 1
    assert "FAILED x1" in result.stdout
    assert "field.filter_status=FAILED" in result.stdout
    assert "rerun --update --wait" in result.stdout


@pytest.mark.integration
def test_update_wait_advances_when_the_queue_is_settled(tmp_path: Path) -> None:
    """A settled queue lets the wait mode write the baseline."""
    result = _run(
        tmp_path,
        "--update",
        "--wait",
        "--timeout",
        "0",
        baseline=_import_baseline(),
        api=_import_api(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert updated["template"]["message_count"] == 3
    assert set(updated["languages"]) == {"af", "de", "it"}


@pytest.mark.integration
def test_update_preserves_the_recorded_upload_time(tmp_path: Path) -> None:
    """Advancing the baseline keeps the last upload's recorded time."""
    baseline = _import_baseline(recorded_at=_IMPORT_CAPTURED)
    result = _run(tmp_path, "--update", baseline=baseline, api=_import_api())
    assert result.returncode == 0, result.stdout + result.stderr
    updated = json.loads(
        (tmp_path / "launchpad-state.json").read_text(encoding="utf-8")
    )
    assert updated["uploaded_pot"]["recorded_at"] == _IMPORT_CAPTURED


@pytest.mark.integration
def test_update_wait_times_out_without_writing(tmp_path: Path) -> None:
    """A pending queue that never drains leaves the baseline alone."""
    baseline_path = tmp_path / "launchpad-state.json"
    baseline_path.write_text(json.dumps(_import_baseline(), indent=2), encoding="utf-8")
    before = baseline_path.read_text(encoding="utf-8")
    result = _run(
        tmp_path,
        "--update",
        "--wait",
        "--timeout",
        "0",
        "--poll-interval",
        "0",
        baseline="keep",
        api=_import_api(),
        imports=_import_row("APPROVED"),
    )
    assert result.returncode == 1
    assert "did not settle" in result.stdout
    assert baseline_path.read_text(encoding="utf-8") == before


@pytest.mark.integration
def test_update_wait_refuses_an_unsuccessful_import(tmp_path: Path) -> None:
    """A failed import is named and not advanced over."""
    result = _run(
        tmp_path,
        "--update",
        "--wait",
        "--timeout",
        "0",
        baseline=_import_baseline(),
        api=_import_api(),
        imports=_import_row("BLOCKED"),
    )
    assert result.returncode == 1
    assert "BLOCKED x1" in result.stdout
    assert "field.filter_status=BLOCKED" in result.stdout
    assert "rerun --update --wait" in result.stdout


@pytest.mark.integration
def test_update_wait_reports_the_needs_review_queue_url(tmp_path: Path) -> None:
    """A needs-review upload prints the filtered queue and the next step."""
    result = _run(
        tmp_path,
        "--update",
        "--wait",
        "--timeout",
        "0",
        baseline=_import_baseline(),
        api=_import_api(),
        imports=_import_row("NEEDS_REVIEW"),
    )
    assert result.returncode == 1
    assert "NEEDS_REVIEW x1" in result.stdout
    assert "field.filter_status=NEEDS_REVIEW" in result.stdout
    assert "rerun --update --wait" in result.stdout


@pytest.mark.integration
def test_update_wait_refuses_an_unreadable_queue(tmp_path: Path) -> None:
    """An unparseable queue leaves the baseline unchanged."""
    result = _run(
        tmp_path,
        "--update",
        "--wait",
        "--timeout",
        "0",
        baseline=_import_baseline(),
        api=_import_api(),
        imports="<html><body>broken</body></html>",
    )
    assert result.returncode == 1
    assert "import queue" in result.stdout


@pytest.mark.integration
def test_update_wait_requires_a_recorded_pot(tmp_path: Path) -> None:
    """Without a recorded pot there is no expected message count."""
    result = _run(
        tmp_path,
        "--update",
        "--wait",
        baseline=_baseline(),
        api=_import_api(),
    )
    assert result.returncode == 1
    assert "no uploaded pot" in result.stdout


@pytest.mark.integration
def test_wait_requires_update(tmp_path: Path) -> None:
    """--wait is a modifier of --update."""
    result = _run(tmp_path, "--wait")
    assert result.returncode == 2
    assert "--wait requires --update" in result.stderr


@pytest.mark.integration
def test_reporting_mode_does_not_read_the_import_queue(tmp_path: Path) -> None:
    """The daily report stays at two requests and never reads the queue."""
    missing = tmp_path / "missing-imports.html"
    result = _run(tmp_path, "--json", imports=missing)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = _payload(result)
    assert payload["determined"] is True
    assert payload["problems"] == []

    read = _run(tmp_path, "--update", baseline={}, imports=missing)
    assert read.returncode == 1
    assert "import queue" in read.stdout


def test_wait_for_settle_polls_until_the_template_matches() -> None:
    """The wait loop tolerates a pending queue and a short template."""
    check = _load_check()
    pending = check.ImportQueueState(pending=1, settled=0, unsuccessful={})
    settled = check.ImportQueueState(pending=0, settled=1, unsuccessful={})
    queues = iter([(pending, None)])
    templates = iter(
        [
            (
                check.TemplateState(
                    date_last_updated=_IMPORT_API_DATE,
                    etag='"new"',
                    message_count=2,
                ),
                None,
            ),
            (
                check.TemplateState(
                    date_last_updated=_IMPORT_API_DATE,
                    etag='"new"',
                    message_count=3,
                ),
                None,
            ),
        ]
    )
    template, problem = check._wait_for_settle(
        read_queue=lambda: next(queues, (settled, None)),
        read_template=lambda: next(templates),
        expected_count=3,
        timeout=10,
        interval=0,
    )
    assert problem is None
    assert template is not None
    assert template.message_count == 3


def test_wait_for_settle_reports_a_queue_problem() -> None:
    """A queue read problem stops the wait without a template guess."""
    check = _load_check()
    template, problem = check._wait_for_settle(
        read_queue=lambda: (None, "queue broke"),
        read_template=lambda: (None, "unused"),
        expected_count=3,
        timeout=0,
        interval=0,
    )
    assert template is None
    assert problem == "queue broke"


def test_wait_for_settle_reports_a_missing_queue_state() -> None:
    """A None queue with no problem is still not determined."""
    check = _load_check()
    template, problem = check._wait_for_settle(
        read_queue=lambda: (None, None),
        read_template=lambda: (None, "unused"),
        expected_count=3,
        timeout=0,
        interval=0,
    )
    assert template is None
    assert problem is not None
    assert "not determined" in problem


def test_wait_for_settle_reports_a_template_problem() -> None:
    """A template read problem stops the wait."""
    check = _load_check()
    settled = check.ImportQueueState(pending=0, settled=1, unsuccessful={})
    template, problem = check._wait_for_settle(
        read_queue=lambda: (settled, None),
        read_template=lambda: (None, "template broke"),
        expected_count=3,
        timeout=0,
        interval=0,
    )
    assert template is None
    assert problem == "template broke"


def test_wait_for_settle_reports_a_missing_template_state() -> None:
    """A None template with no problem is still not determined."""
    check = _load_check()
    settled = check.ImportQueueState(pending=0, settled=1, unsuccessful={})
    template, problem = check._wait_for_settle(
        read_queue=lambda: (settled, None),
        read_template=lambda: (None, None),
        expected_count=3,
        timeout=0,
        interval=0,
    )
    assert template is None
    assert problem is not None
    assert "not determined" in problem


def test_wait_for_settle_times_out() -> None:
    """A queue that never settles reports the timeout."""
    check = _load_check()
    pending = check.ImportQueueState(pending=1, settled=0, unsuccessful={})
    template, problem = check._wait_for_settle(
        read_queue=lambda: (pending, None),
        read_template=lambda: (None, "unused"),
        expected_count=3,
        timeout=0,
        interval=0,
    )
    assert template is None
    assert problem is not None
    assert "did not settle" in problem


def test_workflow_files_the_upstream_issue_from_changed() -> None:
    """The workflow's issue condition stays the truthful top-level flag."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "json.load(open('report.json'))['changed']" in workflow


def _third_party_imports(path: Path) -> set[str]:
    """Return the non-stdlib, non-first-party modules a script imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module is not None
        ):
            modules.add(node.module.split(".")[0])
    return modules - set(sys.stdlib_module_names) - {"scantpaper"}


def test_workflow_installs_the_check_dependencies() -> None:
    """The daily check installs every module its two scripts import."""
    required = _third_party_imports(CHECK) | _third_party_imports(GENERATOR)
    assert {"polib", "typing_extensions"} <= required
    workflow = WORKFLOW.read_text(encoding="utf-8")
    for module in sorted(required):
        pattern = rf"pip install[^\n]*\b{re.escape(module)}\b"
        assert re.search(pattern, workflow), (
            f"the translations-check workflow does not install {module}"
        )


def test_workflow_does_not_mask_a_failed_check() -> None:
    """The `tee` that shows the report keeps the tool's exit status."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "set -o pipefail" in workflow
