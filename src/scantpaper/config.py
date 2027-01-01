"""helper functions to read and write config."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import pathlib
import re
import shutil
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import MutableMapping

from scantpaper.const import (
    _LOCAL_TZ,
    DEFAULT_FOCUS_ZOOM,
    DEFAULT_PALETTE_COLOURS,
    SELECTORDRAGGER_TOOL,
)
from scantpaper.helpers import slurp
from scantpaper.i18n import _

DEFAULTS = {
    "window_width": 800,
    "window_height": 600,
    "window_maximize": True,
    "window_x": 0,
    "window_y": 0,
    "thumb panel": 100,
    "split panel h": None,
    "split panel v": None,
    "viewer_tools": "tabbed",
    "editmode": "text",
    "image_control_tool": SELECTORDRAGGER_TOOL,
    "focus zoom": DEFAULT_FOCUS_ZOOM,
    "scan_window_width": None,
    "scan_window_height": None,
    "message_window_width": 600,
    "message_window_height": 200,
    "TMPDIR": None,
    "Page range": "all",
    "version": None,
    "SANE version": None,
    "selection": None,
    "cwd": None,
    "title": None,
    "title-suggestions": None,
    "author": None,
    "author-suggestions": None,
    "subject": None,
    "subject-suggestions": None,
    "keywords": None,
    "keywords-suggestions": None,
    "clear-metadata-on-new-document": False,
    "downsample": False,
    "downsample dpi": 150,
    "cache options": True,
    "cache": None,
    "restore window": True,
    "set_timestamp": True,
    "use_time": False,
    "use_timezone": True,
    "datetime offset": dt.timedelta(seconds=0),
    "pdf compression": "auto",
    "bilevel compression": "g4",
    "tiff compression": None,
    "quality": 75,
    "image type": "pdf",
    "device": None,
    "cache-device-list": True,
    "warn-libusb-cache": True,
    "device list": [],
    "device blacklist": None,
    "unpaper on scan": False,
    "auto-rotate on scan": False,
    "unpaper options": None,
    "unsharp radius": 0,
    "unsharp percentage": 50,
    "unsharp threshold": 0.05,
    "allow-batch-flatbed": False,
    "delay-between-flatbed-scans": 0,
    "cancel-between-pages": False,
    "adf-defaults-scan-all-pages": True,
    "cycle sane handle": False,
    "ignore-duplex-capabilities": False,
    "profile": {},
    "default profile": None,
    "default-scan-options": None,
    "rotate facing": 0,
    "rotate reverse": 0,
    "alternate rotation": False,
    "default filename": "%Da %DY-%Dm-%Dd.%De",
    "convert whitespace to underscores": False,
    "view files toggle": True,
    "threshold-before-ocr": False,
    "brightness tool": 65,
    "contrast tool": 65,
    "threshold tool": 20,
    "quantize colours": DEFAULT_PALETTE_COLOURS,
    "Blank threshold": 0.005,  # Blank page standard deviation threshold
    "Dark threshold": 0.12,  # Dark page mean threshold
    "OCR on scan": True,
    "ocr engine": "tesseract",
    "ocr language": None,
    "ocr psm": "",
    "ocr engine mode": "default",
    "tesseract variables": "",
    "tessdata directory": "",
    "OCR output": "replace",  # When a page is re-OCRed, replace old text with new text
    "ps_backend": "pdftops",
    "user_defined_tools": ["gimp %i"],
    "udt_on_scan": False,
    "current_udt": None,
    "post_save_hook": False,
    "current_psh": None,
    "auto-open-scan-dialog": True,
    "available-tmp-warning": 10,
    "close_dialog_on_save": True,
    "Paper": {
        _("A3"): {
            "x": 297,
            "y": 420,
            "l": 0,
            "t": 0,
        },
        _("A4"): {
            "x": 210,
            "y": 297,
            "l": 0,
            "t": 0,
        },
        _("US Letter"): {
            "x": 216,
            "y": 279,
            "l": 0,
            "t": 0,
        },
        _("US Legal"): {
            "x": 216,
            "y": 356,
            "l": 0,
            "t": 0,
        },
    },
    "message": {},
}


def _get_convert_command() -> str:
    """Determine the correct imagemagick command."""
    if shutil.which("magick") is not None:
        return "magick"
    return "convert"


CONVERT_COMMAND = _get_convert_command()
logger = logging.getLogger(__name__)


# Release version that introduced the colour-aware threshold. Configs written
# by older versions have their "threshold tool" value migrated to the new
# ink-strength scale (v -> 100 - v). Keep in sync with the release version.
THRESHOLD_MIGRATION_VERSION = (3, 0, 16)
TIMEDELTA_FIELDS = 4


def _version_tuple(version: str | None) -> tuple[int, ...]:
    """Parse a version string into a comparable tuple of integers.

    A missing version means an old config and sorts below every release.
    A present but unparseable version is unknown rather than old, so it
    sorts above every release and does not re-run version-keyed
    migrations.
    """
    if version is None:
        return (0,)
    parsed = tuple(int(x) for x in re.findall(r"\d+", str(version))[:3])
    return parsed or (sys.maxsize,)


class ConfigDict(dict[str, object]):
    """A dict that carries warnings raised while loading the configuration."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Initialise ConfigDict."""
        super().__init__(*args, **kwargs)
        self.load_warnings = []


_SALVAGE_PATTERN = re.compile(r'"([^"]+)"\s*:\s*')


def _salvage_config(configstr: str) -> ConfigDict:
    """Salvage ``"key": <value>`` fragments from an unparseable config file."""
    rescued = ConfigDict()
    decoder = json.JSONDecoder()
    for match in _SALVAGE_PATTERN.finditer(configstr):
        key = match.group(1)
        if key not in DEFAULTS or key in rescued:
            continue
        try:
            value, _end = decoder.raw_decode(configstr, match.end())
        except json.JSONDecodeError:
            continue
        rescued[key] = value
    return rescued


def _coerce_bool(value: object) -> bool | None:
    """Return a lossless bool coercion of value, or None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.lower() in ("", "true", "false", "0", "1"):
        return value.lower() in ("true", "1")
    return None


def _coerce_int(value: object) -> int | None:
    """Return a lossless int coercion of value, or None."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    try:
        return int(cast("str", value))
    except (TypeError, ValueError):
        return None


def _coerce_float(value: object) -> float | None:
    """Return a lossless float coercion of value, or None."""
    try:
        return float(cast("str", value))
    except (TypeError, ValueError):
        return None


def _coerce_str(value: object) -> str | None:
    """Return a lossless str coercion of value, or None."""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    return None


_COERCE_TO_TYPE = {
    bool: _coerce_bool,
    int: _coerce_int,
    float: _coerce_float,
    str: _coerce_str,
}


def _coerce_to_type(
    value: object, target_type: type
) -> bool | int | float | str | None:
    """Return a lossless coercion of value to target_type, or None."""
    coerce = _COERCE_TO_TYPE.get(target_type)
    if coerce is None:
        return None
    return coerce(value)


def _normalise_types(config: ConfigDict) -> None:
    """Coerce wrongly typed known settings to their default's type.

    Keys whose default is None are skipped, as are values that already match
    the default's type. A value that cannot be coerced is kept as it is.
    Successful conversions are logged; failed ones warn the user.
    """
    for key, default in DEFAULTS.items():
        if key not in config or default is None:
            continue
        if type(config[key]) is type(default):
            continue
        value = config[key]
        coerced = _coerce_to_type(value, type(default))
        if coerced is None:
            message = _(
                "The setting %(key)s is %(value)r and cannot be used as "
                "%(type)s, so it has been left unchanged."
            ) % {"key": key, "value": value, "type": type(default).__name__}
            config.load_warnings.append(message)
            logger.warning(message)
        else:
            config[key] = coerced
            logger.info(
                "The setting %s is %r and has been converted to %r.",
                key,
                value,
                coerced,
            )


def read_config(filename: str) -> ConfigDict:
    """Read the config."""
    config = ConfigDict()
    logger.info("Reading config from %s", filename)
    if not os.access(filename, os.R_OK):
        with pathlib.Path(filename).open("w", encoding="utf-8") as fh:
            fh.write("")

    configstr = slurp(filename)
    if len(configstr) > 0:
        try:
            config = ConfigDict(json.loads(configstr))
        except json.decoder.JSONDecodeError:
            logger.exception(
                "Error: unable to load settings.\nBacking up settings\nReverting to defaults"
            )
            backup = pathlib.Path(f"{filename}.old")
            pathlib.Path(filename).rename(backup)
            config = _salvage_config(configstr)
            if config:
                message = _(
                    "The settings file %(filename)s could not be read in "
                    "full. These settings were restored: %(settings)s. The "
                    "rest were reset to their defaults. A backup has been "
                    "saved as %(backup)s."
                ) % {
                    "filename": filename,
                    "settings": ", ".join(sorted(config)),
                    "backup": backup,
                }
            else:
                message = _(
                    "The settings file %(filename)s could not be read, so all "
                    "settings have been reset to their defaults. A backup of "
                    "the original file has been saved as %(backup)s."
                ) % {"filename": filename, "backup": backup}
            config.load_warnings.append(message)
            logger.warning(message)

    _deserialise_and_migrate(config)
    _normalise_types(config)

    logger.debug(config)
    return config


def _deserialise_and_migrate(config: ConfigDict) -> None:
    """Deserialise stored values and apply legacy migrations in place."""
    if "user_defined_tools" in config and not isinstance(
        config["user_defined_tools"], list
    ):
        config["user_defined_tools"] = [config["user_defined_tools"]]

    # deserialise device list
    device_list = config.get("device list")
    if (
        isinstance(device_list, list)
        and len(device_list) > 0
        and isinstance(device_list[0], dict)
    ):
        config["device list"] = [
            SimpleNamespace(**x) for x in cast("list[dict[str, object]]", device_list)
        ]

    _migrate_null_image_type(config)
    _normalise_profiles(config)
    _normalise_scan_options(config.get("default-scan-options"))

    # deserialise timedelta
    offset = config.get("datetime offset")
    if isinstance(offset, list) and len(offset) == TIMEDELTA_FIELDS:
        values = cast("list[int]", offset)
        config["datetime offset"] = dt.timedelta(
            days=values[0],
            hours=values[1],
            minutes=values[2],
            seconds=values[3],
        )

    _remove_legacy_int_tools(config)
    _normalise_editmode(config)
    _migrate_threshold_tool(config)
    _migrate_pdf_compression(config)

    # selection is transient per-session state; a stale key in the config
    # file is ignored so it is never re-applied to a fresh document.
    config.pop("selection", None)


def _normalise_scan_options(value: object) -> None:
    """Normalise one scan-options dict to the canonical profile shape.

    gscan2pdf 2.x wrote scan options without a frontend key, and a misparsed
    serialisation of such options can leave the backend list trapped inside
    frontend with an empty outer backend; repair both shapes so downstream
    consumers see {"frontend": ..., "backend": [...]}.
    """
    if not isinstance(value, dict):
        return
    frontend = value.get("frontend")
    if (
        isinstance(frontend, dict)
        and "backend" in frontend
        and not value.get("backend")
    ):
        value["backend"] = frontend.pop("backend")
    value.setdefault("frontend", {})
    value.setdefault("backend", [])


def _normalise_profiles(config: ConfigDict) -> None:
    """Remove undefined profiles and normalise legacy pre-v3 ones.

    Profiles written by gscan2pdf 2.x may be backend-only with no frontend
    key; give them both keys so downstream consumers never key-error.
    """
    profiles = config.get("profile")
    if not isinstance(profiles, dict):
        return

    # remove undefined profiles
    for name in list(profiles.keys()):
        if not profiles[name]:
            del profiles[name]

    # normalise legacy pre-v3 profiles that lack a frontend key
    for profile in profiles.values():
        _normalise_scan_options(profile)


def _remove_legacy_int_tools(config: ConfigDict) -> None:
    """Remove old int tool values - these are now strings."""
    for k in "image_control_tool", "viewer_tools":
        if k in config and isinstance(config[k], int):
            del config[k]


def _normalise_editmode(config: ConfigDict) -> None:
    """Reset an unrecognised active-layer setting to the default."""
    if "editmode" in config and config["editmode"] not in ("text", "annotation"):
        logger.info(
            "The setting editmode is %r and has been reset to %r.",
            config["editmode"],
            DEFAULTS["editmode"],
        )
        config["editmode"] = DEFAULTS["editmode"]


def _migrate_null_image_type(config: ConfigDict) -> None:
    """Migrate a legacy null image type to the application default.

    gscan2pdf 2.x wrote the document type as JSON ``null`` until it was first
    set. Treating it as an unusable str would warn on every startup and re-emit
    ``null`` on the next write; migrate it to the default instead.
    """
    if "image type" in config and config["image type"] is None:
        config["image type"] = DEFAULTS["image type"]
        logger.info(
            "The setting image type is null and has been migrated to %r.",
            config["image type"],
        )


def _migrate_threshold_tool(config: ConfigDict) -> None:
    """Migrate the threshold tool value from the pre-colour-aware scale.

    The old slider was a raw 0-255 cutoff despite its 0-100 range; 100 - v
    preserves the cut-off the user intended on the new ink-strength scale.
    """
    if (
        "threshold tool" in config
        and isinstance(config["threshold tool"], int)
        and _version_tuple(cast("str | None", config.get("version")))
        < THRESHOLD_MIGRATION_VERSION
    ):
        config["threshold tool"] = 100 - config["threshold tool"]


# Legacy PDF compression options that were aliases: ``lzw`` produced Flate
# and ``g3`` produced Group 4, exactly like the ``png``/``g4`` options that
# remain, and the removed ``none`` choice also resolved to Flate. Migrate a
# stored value to the option key that keeps the same output.
PDF_COMPRESSION_MIGRATIONS = {"lzw": "png", "g3": "g4", "none": "png"}


def _migrate_pdf_compression(config: ConfigDict) -> None:
    """Migrate removed PDF compression options to their equivalent codecs.

    The LZW and G3 PDF menu choices were aliases of the Flate (``png``) and
    Group 4 (``g4``) options, and the removed None choice also produced Flate,
    so a configuration that selected any of them is rewritten to the option
    key that produces the identical stream.
    """
    value = config.get("pdf compression")
    if value in PDF_COMPRESSION_MIGRATIONS:
        new = PDF_COMPRESSION_MIGRATIONS[cast("str", value)]
        config["pdf compression"] = new
        logger.info(
            "The setting pdf compression is %r and has been migrated to %r.",
            value,
            new,
        )


def add_defaults(config: ConfigDict) -> None:
    """Add defaults."""
    # remove unused settings
    for k in list(config.keys()):
        if k not in DEFAULTS:
            del config[k]

    # add default settings
    for k, v in DEFAULTS.items():
        if k not in config:
            config[k] = v


def remove_invalid_paper(hashref: dict[str, object]) -> None:
    """Remove invalid paper formats."""
    for paper in list(hashref.keys()):
        if paper in ["<>", "</>"]:
            del hashref[paper]
        else:
            for opt in ["x", "y", "t", "l"]:
                if not isinstance(hashref[paper], dict) or opt not in cast(
                    "dict[str, object]", hashref[paper]
                ):
                    del hashref[paper]
                    break


def write_config(rc: str, config: dict[str, object]) -> None:
    """Write config."""
    output = dict(config)
    # serialise device list
    if "device list" in output and isinstance(output["device list"], list):
        dl = []
        for dns in output["device list"]:
            d = {}
            for key in ["name", "vendor", "model", "label"]:
                if hasattr(dns, key):
                    d[key] = getattr(dns, key)
            dl.append(d)
        output["device list"] = dl

    # serialise timedelta
    if isinstance(output.get("datetime offset"), dt.timedelta):
        output["datetime offset"] = [
            output["datetime offset"].days,
            output["datetime offset"].seconds // 3600,
            (output["datetime offset"].seconds // 60) % 60,
            output["datetime offset"].seconds % 60,
        ]

    # selection is transient per-session state; never persist it
    output.pop("selection", None)

    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(output, sort_keys=True, indent=4))
    logger.info("Wrote config to %s", rc)


def reset_document_metadata(settings: MutableMapping[str, object]) -> None:
    """Reset pre-filled metadata defaults without touching suggestion history."""
    for name in ("title", "author", "subject", "keywords"):
        settings[name] = None
    settings["datetime offset"] = dt.timedelta(seconds=0)


def update_config_from_imported_metadata(
    config: ConfigDict, metadata: dict[str, object]
) -> None:
    """Update config from imported metadata."""
    for name in ["author", "title", "subject", "keywords"]:
        if name in metadata:
            config[name] = metadata[name]
    if "datetime" in metadata and metadata["datetime"] is not None:
        config["datetime offset"] = metadata["datetime"].replace(
            tzinfo=None
        ) - dt.datetime.now(_LOCAL_TZ).replace(tzinfo=None)
        if "use_time" not in config or not config["use_time"]:
            config["datetime offset"] = dt.timedelta(
                days=config["datetime offset"].days
            )
