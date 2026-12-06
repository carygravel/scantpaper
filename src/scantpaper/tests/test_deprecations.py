"""Tests for the deprecation allowlist and warning classifier."""

from __future__ import annotations

import warnings

import pytest

from scantpaper import conftest
from scantpaper.deprecations import (
    ALLOWED_DEPRECATIONS,
    _deferred,
    deprecated_symbol,
    is_allowed,
)

_FOLLOW_UPS = {
    "tree-view-to-list-view",
    "combo-box-to-drop-down",
    "dialog-to-window",
    "entry-completion-popover",
    "cairo-render-to-snapshot",
}


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Gtk.TreeView.set_model is deprecated", "Gtk.TreeView.set_model"),
        ("Page.images is deprecated and will be removed", "Page.images"),
        ("Gtk.Widget.show is deprecated", "Gtk.Widget.show"),
        ("not a deprecation", None),
    ],
)
def test_deprecated_symbol(message: str, expected: str | None) -> None:
    """The classifier reads the API name before ``is deprecated``."""
    assert deprecated_symbol(message) == expected


def test_allowlisted_symbol() -> None:
    """A tracked deprecation is allowed; an untracked one is not."""
    assert is_allowed("Gtk.Calendar.select_day")
    assert not is_allowed("Gtk.Widget.show")


def test_every_entry_has_exactly_one_resolution() -> None:
    """An entry is either floor-pinned or deferred, never both or neither."""
    for api, entry in ALLOWED_DEPRECATIONS.items():
        assert entry.api == api
        floor = entry.replacement is not None and entry.since is not None
        deferred = bool(entry.changes)
        assert floor != deferred, api


def test_deferred_entries_name_known_changes() -> None:
    """Every deferred entry names an existing follow-up change."""
    for entry in ALLOWED_DEPRECATIONS.values():
        assert set(entry.changes) <= _FOLLOW_UPS


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("/home/x/scantpaper/app.py", True),
        ("/usr/lib/python3/dist-packages/gi/overrides/Gtk.py", True),
        ("/home/x/scantpaper/tests/test_x.py", False),
        ("/home/x/scantpaper/conftest.py", False),
        ("/usr/lib/python3/dist-packages/requests/x.py", False),
    ],
)
def test_is_shipped_warning(filename: str, *, expected: bool) -> None:
    """Only shipped code and the overrides it triggers are in scope."""
    assert conftest._is_shipped_warning(filename) is expected


def _warning(
    message: str,
    *,
    category: type[Warning] = DeprecationWarning,
    filename: str = "/home/x/scantpaper/mod.py",
) -> warnings.WarningMessage:
    return warnings.WarningMessage(message, category, filename, 3, None, None)


def test_hook_ignores_non_deprecations() -> None:
    """A non-deprecation warning is out of scope."""
    saved = dict(conftest._VIOLATIONS)
    conftest._VIOLATIONS.clear()
    try:
        conftest.pytest_warning_recorded(
            _warning("boom", category=RuntimeWarning), "runtest", "", None
        )
        assert not conftest._VIOLATIONS
    finally:
        conftest._VIOLATIONS.clear()
        conftest._VIOLATIONS.update(saved)


def test_hook_ignores_allowlisted_and_test_warnings() -> None:
    """An allowlisted or test-only deprecation is not a violation."""
    saved = dict(conftest._VIOLATIONS)
    conftest._VIOLATIONS.clear()
    try:
        conftest.pytest_warning_recorded(
            _warning("Gtk.Calendar.select_day is deprecated"),
            "runtest",
            "",
            None,
        )
        conftest.pytest_warning_recorded(
            _warning(
                "Gtk.Widget.show is deprecated",
                filename="/home/x/scantpaper/tests/test_x.py",
            ),
            "runtest",
            "",
            None,
        )
        assert not conftest._VIOLATIONS
    finally:
        conftest._VIOLATIONS.clear()
        conftest._VIOLATIONS.update(saved)


def test_hook_records_an_unallowlisted_shipped_warning() -> None:
    """An untracked deprecation from shipped code is recorded."""
    saved = dict(conftest._VIOLATIONS)
    conftest._VIOLATIONS.clear()
    try:
        conftest.pytest_warning_recorded(
            _warning("Gtk.Widget.show is deprecated"), "runtest", "", None
        )
        expected = {"Gtk.Widget.show": {"/home/x/scantpaper/mod.py:3"}}
        assert expected == conftest._VIOLATIONS
    finally:
        conftest._VIOLATIONS.clear()
        conftest._VIOLATIONS.update(saved)


class _Reporter:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write_line(self, text: str, **_markup: object) -> None:
        self.lines.append(text)


class _PluginManager:
    def __init__(self, reporter: _Reporter | None) -> None:
        self._reporter = reporter

    def get_plugin(self, name: str) -> _Reporter | None:
        del name
        return self._reporter


class _Config:
    def __init__(self, reporter: _Reporter | None) -> None:
        self.pluginmanager = _PluginManager(reporter)


class _Session:
    def __init__(self, reporter: _Reporter | None) -> None:
        self.config = _Config(reporter)
        self.exitstatus = 0


def test_sessionfinish_without_violations_returns() -> None:
    """A clean run keeps the exit status unchanged."""
    saved = dict(conftest._VIOLATIONS)
    session = _Session(None)
    conftest._VIOLATIONS.clear()
    try:
        conftest.pytest_sessionfinish(session, 0)
    finally:
        conftest._VIOLATIONS.clear()
        conftest._VIOLATIONS.update(saved)
    assert session.exitstatus == 0


def test_sessionfinish_reports_and_fails() -> None:
    """A violation is printed and turns the run into a failure."""
    saved = dict(conftest._VIOLATIONS)
    reporter = _Reporter()
    session = _Session(reporter)
    conftest._VIOLATIONS.clear()
    conftest._VIOLATIONS["Gtk.Widget.show"] = {"/home/x/scantpaper/mod.py:3"}
    try:
        conftest.pytest_sessionfinish(session, 0)
    finally:
        conftest._VIOLATIONS.clear()
        conftest._VIOLATIONS.update(saved)
    assert session.exitstatus == 1
    assert any("Gtk.Widget.show" in line for line in reporter.lines)


def test_sessionfinish_without_reporter_still_fails() -> None:
    """The exit status fails even when no terminal reporter is available."""
    saved = dict(conftest._VIOLATIONS)
    session = _Session(None)
    conftest._VIOLATIONS.clear()
    conftest._VIOLATIONS["Gtk.Widget.show"] = {"/home/x/scantpaper/mod.py:3"}
    try:
        conftest.pytest_sessionfinish(session, 0)
    finally:
        conftest._VIOLATIONS.clear()
        conftest._VIOLATIONS.update(saved)
    assert session.exitstatus == 1


def test_deferred_entry_names_its_change() -> None:
    """A deferred entry carries the change that will remove it."""
    entry = _deferred("Gtk.Widget.show", "example-change")
    assert entry.changes == ("example-change",)
    assert entry.replacement is None
    assert entry.since is None
