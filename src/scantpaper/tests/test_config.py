"""test config helper functions."""

from __future__ import annotations

import json
import logging
import pathlib
import tempfile
from datetime import datetime, timedelta, tzinfo
from types import SimpleNamespace
from typing import cast

import pytest
from gi.repository import Gdk
from typing_extensions import override

from scantpaper.config import (
    DEFAULTS,
    ConfigDict,
    _coerce_bool,
    _coerce_float,
    _coerce_int,
    _coerce_str,
    _coerce_to_type,
    _get_convert_command,
    add_defaults,
    read_config,
    remove_invalid_paper,
    reset_document_metadata,
    update_config_from_imported_metadata,
    write_config,
)
from scantpaper.const import DEFAULT_FOCUS_ZOOM, DEFAULT_PALETTE_COLOURS
from scantpaper.helpers import slurp

_LOCAL_TZ = datetime.now().astimezone().tzinfo


class MockedDateTime(datetime):
    """mock now."""

    @classmethod
    @override
    def now(cls, tz: tzinfo | None = None) -> MockedDateTime:
        """Now."""
        return cls(2018, 1, 1, 0, 0, 0, tzinfo=tz)


def test_quantize_colours_default_and_preserved() -> None:
    """The Reduce Colours setting defaults to 16 and keeps a stored value."""
    config = ConfigDict({})
    add_defaults(config)
    assert config["quantize colours"] == DEFAULT_PALETTE_COLOURS

    stored = ConfigDict({"quantize colours": 4})
    add_defaults(stored)
    assert stored["quantize colours"] == 4


def test_message_dialog_height_is_not_stored() -> None:
    """The message dialog height follows content instead of the config."""
    assert "message_window_height" not in DEFAULTS
    assert DEFAULTS["message_window_width"] == 600

    output = ConfigDict({"message_window_height": 200, "message_window_width": 450})
    add_defaults(output)
    assert "message_window_height" not in output
    assert output["message_window_width"] == 450


def test_config() -> None:
    """Test config helper functions."""
    rc = "test"

    #########################

    config = """{
    "version": "1.3.3"
}"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)
    example = {"version": "1.3.3"}
    output = read_config(str(rc))
    assert output == example, "Read JSON"
    assert output.load_warnings == [], "clean load reports no warnings"

    #########################

    write_config(rc, cast("dict[str, object]", cast("object", example)))

    example = config.split("\n")
    output = slurp(rc).split("\n")

    assert output == example, "Write JSON"

    #########################

    output = {"version": "1.3.3"}
    output["non-existant-option"] = None
    add_defaults(cast("ConfigDict", cast("object", output)))
    example = DEFAULTS.copy()
    example["version"] = "1.3.3"
    example["viewer_tools"] = "tabbed"
    assert output == example, "add_defaults"

    #########################

    output = {"Paper": {1: ["stuff"]}}
    remove_invalid_paper(cast("dict[str, object]", cast("object", output["Paper"])))
    example = {"Paper": {}}
    assert output == example, "remove_invalid_paper (contents)"

    #########################

    output = {
        "Paper": {
            "<>": {
                "x": 210,
                "y": 297,
                "l": 0,
                "t": 0,
            }
        }
    }
    remove_invalid_paper(cast("dict[str, object]", cast("object", output["Paper"])))
    example = {"Paper": {}}
    assert output == example, "remove_invalid_paper (name)"

    #########################

    config = """{
   "user_defined_tools" : "gimp %i"
}"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)

    example = {"user_defined_tools": ["gimp %i"]}
    output = read_config(str(rc))

    assert output == example, "force user_defined_tools to be an array"

    #########################

    config = """{
   "profile" : {
      "crash" : null
   },
   "version" : "1.7.3"
}
"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)

    example = {"profile": {}, "version": "1.7.3"}
    output = read_config(str(rc))

    assert output == example, "remove undefined profiles"


def test_legacy_profile_gains_frontend_key() -> None:
    """Legacy pre-v3 profiles missing a frontend key are normalised on load."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"profile": {"default": {"backend": [{"resolution": 300}]}}}',
            encoding="utf-8",
        )

        output = read_config(str(rc))
        profile = cast("dict[str, dict[str, object]]", output["profile"])["default"]
        assert "frontend" in profile, "legacy profile gains a frontend key"
        assert "backend" in profile, "legacy profile keeps its backend key"
        assert profile["frontend"] == {}, "frontend defaults to empty dict"
        assert profile["backend"] == [{"resolution": 300}], (
            "backend options are unchanged"
        )


def test_well_formed_profile_unaffected_by_migration() -> None:
    """A profile with both keys is left unchanged by the migration."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"profile": {"default": '
            '{"frontend": {"num_pages": 1}, "backend": [{"mode": "Color"}]}}}',
            encoding="utf-8",
        )

        output = read_config(str(rc))
        profile = cast("dict[str, dict[str, object]]", output["profile"])["default"]
        assert profile == {
            "frontend": {"num_pages": 1},
            "backend": [{"mode": "Color"}],
        }, "well-formed profile is untouched"


def test_legacy_default_scan_options_gain_frontend_key() -> None:
    """Legacy default scan options missing a frontend key are normalised."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"default-scan-options": '
            '{"backend": [{"mode": "Binary"}, {"resolution": 600}]}}',
            encoding="utf-8",
        )

        output = read_config(str(rc))
        scan_options = cast("dict[str, object]", output["default-scan-options"])
        assert "frontend" in scan_options, "legacy scan options gain a frontend key"
        assert "backend" in scan_options, "legacy scan options keep their backend key"
        assert scan_options["frontend"] == {}, "frontend defaults to empty dict"
        assert scan_options["backend"] == [
            {"mode": "Binary"},
            {"resolution": 600},
        ], "backend options are unchanged"


def test_corrupted_default_scan_options_repaired() -> None:
    """A misparsed legacy default-scan-options serialisation is repaired."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"default-scan-options": '
            '{"frontend": {"backend": [{"mode": "Binary"}]}, "backend": []}}',
            encoding="utf-8",
        )

        output = read_config(str(rc))
        assert output["default-scan-options"] == {
            "frontend": {},
            "backend": [{"mode": "Binary"}],
        }, "trapped backend options are hoisted into the outer backend"


def test_well_formed_default_scan_options_unaffected() -> None:
    """A default-scan-options block with both keys is left unchanged."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"default-scan-options": '
            '{"frontend": {"num_pages": 1}, "backend": [{"mode": "Color"}]}}',
            encoding="utf-8",
        )

        output = read_config(str(rc))
        assert output["default-scan-options"] == {
            "frontend": {"num_pages": 1},
            "backend": [{"mode": "Color"}],
        }, "well-formed default scan options are untouched"


def test_non_dict_default_scan_options_ignored() -> None:
    """A non-dict default-scan-options value is left unchanged."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"default-scan-options": "broken"}', encoding="utf-8")

        output = read_config(str(rc))
        assert output["default-scan-options"] == "broken"


def test_config_string_conversion() -> None:
    """Test that old integer-based settings are converted to strings."""
    rc = "test_string_conversion"

    config = """{
    "image_control_tool": 1,
    "viewer_tools": 2
}"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)

    output = read_config(str(rc))
    add_defaults(output)

    assert isinstance(output["image_control_tool"], str), (
        "image_control_tool should be a string"
    )
    assert isinstance(output["viewer_tools"], str), "viewer_tools should be a string"

    pathlib.Path(rc).unlink()


@pytest.mark.integration
def test_config2(mocker: pytest.MockerFixture) -> None:
    """Test config helper functions."""
    rc = "test"

    #########################

    config = """{
    "device list": [
        {
            "label": "test_label",
            "model": "test_model",
            "name": "test_name",
            "vendor": "test_vendor"
        }
    ],
    "version": "1.7.3"
}"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)

    example = {
        "device list": [
            SimpleNamespace(
                name="test_name",
                vendor="test_vendor",
                model="test_model",
                label="test_label",
            )
        ],
        "version": "1.7.3",
    }
    output = read_config(str(rc))

    assert output == example, "Deserialise device list"

    #########################

    write_config(rc, cast("dict[str, object]", cast("object", example)))
    output = slurp(rc)
    assert output == config, "Serialise device list"

    #########################

    config = """{
    "datetime offset": [
        0,
        0,
        0,
        0
    ],
    "version": "1.7.3"
}"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)
    example = {"version": "1.7.3", "datetime offset": timedelta(seconds=0)}
    output = read_config(str(rc))
    assert output == example, "Deserialise datetime offset"

    #########################

    write_config(rc, cast("dict[str, object]", cast("object", example)))

    example = config.split("\n")
    output = slurp(rc).split("\n")

    assert output == example, "Serialise datetime offset"

    #########################

    mocker.patch("scantpaper.config.dt.datetime", MockedDateTime)
    config = {"version": "1.7.3", "datetime offset": timedelta(seconds=0)}
    metadata = {
        "title": "title",
        "datetime": datetime(2017, 12, 31, 0, 0, 0, tzinfo=_LOCAL_TZ),
    }
    update_config_from_imported_metadata(
        cast("ConfigDict", cast("object", config)),
        cast("dict[str, object]", cast("object", metadata)),
    )
    example = {
        "datetime offset": timedelta(days=-1),
        "title": "title",
        "version": "1.7.3",
    }
    assert config == example, "update_config_from_imported_metadata"

    #########################

    config = """{
    "selection": {
        "height": 4,
        "width": 3,
        "x": 1,
        "y": 2
    },
    "version": "1.7.3"
}"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)
    output = read_config(str(rc))
    assert "selection" not in output, "Selection is not restored from config"

    #########################

    selection = Gdk.Rectangle()
    selection.x, selection.y, selection.width, selection.height = 1, 2, 3, 4
    example = {"version": "1.7.3", "selection": selection}
    write_config(rc, example)

    output = json.loads(slurp(rc))

    assert "selection" not in output, "Selection is not written to config"

    #########################

    config = """{
   "version" : "
}
"""
    with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
        fh.write(config)

    output = read_config(str(rc))

    assert output == {}, "deal with corrupt config"

    #########################

    pathlib.Path(f"{rc}.old").unlink()  # rc doesn't exist because it was corrupt


def test_threshold_tool_migration() -> None:
    """Test migration of threshold tool to the ink-strength scale."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "config"

        # config predating the change: value migrated to 100 - v
        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"version": "3.0.15", "threshold tool": 80}')
        output = read_config(str(rc))
        assert output["threshold tool"] == 20, "legacy value migrated"

        # config written by the change version is not migrated again
        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"version": "3.0.16", "threshold tool": 20}')
        output = read_config(str(rc))
        assert output["threshold tool"] == 20, "current version not migrated"

        # an unknown version is treated as current, not as legacy
        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"version": "unknown", "threshold tool": 20}')
        output = read_config(str(rc))
        assert output["threshold tool"] == 20, "unknown version not migrated"

        # config without a version is treated as legacy
        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"threshold tool": 60}')
        output = read_config(str(rc))
        assert output["threshold tool"] == 40, "absent version treated as legacy"


def test_threshold_tool_default() -> None:
    """Test that the default threshold tool value is 20."""
    assert DEFAULTS["threshold tool"] == 20
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "config"
        output = read_config(str(rc))
        add_defaults(output)
        assert output["threshold tool"] == 20, "default threshold tool is 20"


def test_tesseract_variables_default_and_round_trip() -> None:
    """The tesseract variables setting defaults to empty and persists on write."""
    assert DEFAULTS["tesseract variables"] == ""

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "tesseract variables" not in output, (
            "the raw config does not invent the key"
        )
        add_defaults(output)
        assert output["tesseract variables"] == "", (
            "add_defaults fills the empty default"
        )

        output["tesseract variables"] = "user_words_file=/tmp/words.txt"
        write_config(str(rc), cast("dict[str, object]", cast("object", output)))
        persisted = json.loads(slurp(rc))
        assert persisted["tesseract variables"] == "user_words_file=/tmp/words.txt", (
            "the saved value is written back"
        )


def test_ocr_modes_default_and_round_trip() -> None:
    """The OCR mode settings default to current behaviour and persist on write."""
    assert DEFAULTS["ocr psm"] == ""
    assert DEFAULTS["ocr engine mode"] == "default"

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "ocr psm" not in output, "the raw config does not invent the key"
        assert "ocr engine mode" not in output, (
            "the raw config does not invent the engine mode key"
        )
        add_defaults(output)
        assert output["ocr psm"] == "", "add_defaults fills the empty default"
        assert output["ocr engine mode"] == "default", (
            "add_defaults fills the engine mode default"
        )

        output["ocr psm"] = "6"
        output["ocr engine mode"] = "lstm"
        write_config(str(rc), cast("dict[str, object]", cast("object", output)))
        persisted = json.loads(slurp(rc))
        assert persisted["ocr psm"] == "6", "the segmentation mode is written back"
        assert persisted["ocr engine mode"] == "lstm", "the engine mode is written back"


def test_ocr_modes_round_trip_without_coercion(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A stored mode string is re-read unchanged, with no conversion logged."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"ocr psm": "6", "ocr engine mode": "legacy"}', encoding="utf-8")

        with caplog.at_level(logging.INFO):
            output = read_config(str(rc))

        assert output["ocr psm"] == "6", "the string mode is preserved"
        assert output["ocr engine mode"] == "legacy", "the engine mode is preserved"
        assert not any("ocr psm" in r.message for r in caplog.records), (
            "no type conversion is logged for the segmentation mode"
        )


def test_pdf_compression_removed_options_migrated() -> None:
    """LZW/G3/None PDF compression settings migrate to equivalent options."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "config"

        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"pdf compression": "lzw"}')
        output = read_config(str(rc))
        assert output["pdf compression"] == "png", "lzw maps to Flate option"

        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"pdf compression": "g3"}')
        output = read_config(str(rc))
        assert output["pdf compression"] == "g4", "g3 maps to Group 4 option"

        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"pdf compression": "none"}')
        output = read_config(str(rc))
        assert output["pdf compression"] == "png", "none maps to Flate option"


def test_pdf_compression_valid_value_unchanged() -> None:
    """A still-valid PDF compression setting is left alone by migration."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "config"
        with pathlib.Path(rc).open("w", encoding="utf-8") as fh:
            fh.write('{"pdf compression": "auto"}')
        output = read_config(str(rc))
        assert output["pdf compression"] == "auto", "valid value unchanged"


def test_get_convert_command(mocker: pytest.MockerFixture) -> None:
    """Test _get_convert_command."""
    mock_which = mocker.patch("scantpaper.config.shutil.which")

    # Test when 'magick' is available
    mock_which.side_effect = lambda x: "/usr/bin/magick" if x == "magick" else None
    assert _get_convert_command() == "magick"

    # Test when 'magick' is not available
    mock_which.side_effect = lambda _x: None
    assert _get_convert_command() == "convert"


def test_read_non_existent_config() -> None:
    """Test reading a config file that doesn't exist."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "non_existent_config"
        output = read_config(str(rc))
        assert output == {}, (
            "read_config should return empty dict for non-existent file"
        )
        assert pathlib.Path(rc).exists(), (
            "read_config should create the file if it doesn't exist"
        )
        assert output.load_warnings == [], "no warnings for a missing file"


def test_rescue_config_from_unparseable_file(caplog: pytest.LogCaptureFixture) -> None:
    """An unparseable file rescues intact settings and keeps a backup."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            "{\n"
            '  "rotate facing": 90,\n'
            '  "rotate reverse": 270,\n'
            '  "rotate facing": 180,\n'
            "  junk,\n"
            '  "not-a-settings-key": true,\n'
            '  "thumb panel": 100\n'
            "}\n",
            encoding="utf-8",
        )

        with caplog.at_level(logging.WARNING):
            output = read_config(str(rc))

        assert output["rotate facing"] == 90, "first intact key rescued"
        assert output["rotate reverse"] == 270, "intact key rescued"
        assert output["thumb panel"] == 100, "keys after the junk line rescued"
        assert not rc.exists(), "broken file was renamed"
        assert pathlib.Path(f"{rc}.old").exists(), "backup kept"
        assert output.load_warnings, "a warning is reported"
        assert "rotate facing" in output.load_warnings[0], (
            "warning lists the rescued keys"
        )
        assert any(
            "could not be read" in record.message
            for record in caplog.records
            if record.levelno == logging.WARNING
        ), "rescue notice is logged at WARNING"


def test_coerce_helpers() -> None:
    """The lossless coercion helpers cover every scalar type branch."""
    assert _coerce_bool(value=True) is True
    assert _coerce_bool(1) is True
    assert _coerce_bool(0) is False
    assert _coerce_bool("TRUE") is True
    assert _coerce_bool("0") is False
    assert _coerce_bool("") is False, "legacy Perl false is an empty string"
    assert _coerce_bool(" ") is None, "whitespace is not a legacy bool spelling"
    assert _coerce_bool("yes") is None
    assert _coerce_bool(2) is None

    assert _coerce_int(value=True) == 1
    assert _coerce_int(90.0) == 90
    assert _coerce_int(90.5) is None
    assert _coerce_int("7") == 7
    assert _coerce_int([1]) is None

    assert _coerce_float("0.05") == 0.05
    assert _coerce_float([1]) is None

    assert _coerce_str("x") == "x"
    assert _coerce_str(35) == "35"
    assert _coerce_str(0.5) == "0.5"
    assert _coerce_str(value=True) == "True"
    assert _coerce_str([1]) is None

    assert _coerce_to_type("5", int) == 5
    assert _coerce_to_type("0.05", float) == 0.05
    assert _coerce_to_type("none", str) == "none"
    assert _coerce_to_type("1", bool) is True
    assert _coerce_to_type(0, bool) is False
    assert _coerce_to_type(1, timedelta) is None, "unknown target type"


def test_wrong_typed_structural_settings_preserved() -> None:
    """Non-deserialisable structural values are kept raw with a warning."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            "{"
            '"device list": "broken", "profile": "broken", '
            '"datetime offset": "broken"}',
            encoding="utf-8",
        )

        output = read_config(str(rc))

        assert output["device list"] == "broken"
        assert output["profile"] == "broken"
        assert output["datetime offset"] == "broken"
        assert output.load_warnings, "wrong types record warnings"


def test_threshold_tool_wrong_type_not_migrated() -> None:
    """A non-integer threshold tool is left for normalisation, not migrated."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"version": "3.0.15", "threshold tool": "80"}')
        output = read_config(str(rc))
        assert output["threshold tool"] == 80, "string coerced but not migrated"


def test_normalise_wrong_typed_scalar_settings(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Lossless conversions are logged; unusable values warn the user."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"rotate facing": "270", "thumb panel": "garbage"}',
            encoding="utf-8",
        )

        with caplog.at_level(logging.INFO):
            output = read_config(str(rc))

        assert output["rotate facing"] == 270, "lossless coercion applied"
        assert output["thumb panel"] == "garbage", "unusable value kept raw"
        assert not any(
            "rotate facing" in message for message in output.load_warnings
        ), "lossless conversion is not a user warning"
        assert any("thumb panel" in message for message in output.load_warnings), (
            "unusable value keeps its user warning"
        )
        assert any(
            "converted to 270" in record.message
            for record in caplog.records
            if record.levelno == logging.INFO
        ), "conversion is logged at INFO"
        assert any(
            "thumb panel" in record.message
            for record in caplog.records
            if record.levelno == logging.WARNING
        ), "unusable value is logged at WARNING"


def test_legacy_empty_string_bool_normalised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A gscan2pdf 2.x empty-string boolean is corrected to false."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"post_save_hook": ""}', encoding="utf-8")

        with caplog.at_level(logging.INFO):
            output = read_config(str(rc))

        assert output["post_save_hook"] is False, "legacy empty string is false"
        assert not output.load_warnings, "no start-up warning is raised"
        assert any(
            "post_save_hook" in record.message and "converted" in record.message
            for record in caplog.records
            if record.levelno == logging.INFO
        ), "the correction is logged at INFO"

        write_config(str(rc), output)
        persisted = json.loads(slurp(rc))
        assert persisted["post_save_hook"] is False, "the boolean is written back"


def test_stringified_booleans_normalised_for_every_key() -> None:
    """Every boolean setting accepts the legacy string spellings."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text(
            '{"close_dialog_on_save": "", "cache options": "1"}',
            encoding="utf-8",
        )

        output = read_config(str(rc))

        assert output["close_dialog_on_save"] is False, "empty string is false"
        assert output["cache options"] is True, "legacy true is still accepted"
        assert not output.load_warnings, "no start-up warning is raised"


def test_unrecognised_bool_string_still_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A non-empty string that is not a bool spelling is still reported."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"post_save_hook": "evince %i"}', encoding="utf-8")

        with caplog.at_level(logging.WARNING):
            output = read_config(str(rc))

        assert output["post_save_hook"] == "evince %i", "the raw value is kept"
        assert any("post_save_hook" in message for message in output.load_warnings), (
            "the unusable value is reported to the user"
        )
        assert any(
            "post_save_hook" in record.message
            for record in caplog.records
            if record.levelno == logging.WARNING
        ), "the unusable value is logged at WARNING"


def test_write_config_is_copied_and_never_writes_old() -> None:
    """write_config serialises on a copy and never writes to *.old."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        settings = {
            "device list": [
                SimpleNamespace(
                    name="name", vendor="vendor", model="model", label="label"
                )
            ],
            "datetime offset": timedelta(seconds=60),
            "version": "1.7.3",
        }

        write_config(str(rc), cast("dict[str, object]", cast("object", settings)))

        assert isinstance(settings["device list"][0], SimpleNamespace), (
            "caller's device list left deserialised"
        )
        assert isinstance(settings["datetime offset"], timedelta), (
            "caller's datetime offset left deserialised"
        )
        assert not pathlib.Path(f"{rc}.old").exists(), "never writes to *.old"

        output = read_config(str(rc))
        assert output["version"] == "1.7.3", "written file is still readable"
        device_list = cast("list[SimpleNamespace]", output["device list"])
        assert device_list[0].name == "name", "device list round-trips"
        assert output["datetime offset"] == timedelta(seconds=60), (
            "datetime offset round-trips"
        )


def test_missing_custom_config_created_without_backup(
    tmp_path: pathlib.Path,
) -> None:
    """A missing custom config file is created empty without a backup."""
    rc = tmp_path / "customrc"

    output = read_config(str(rc))

    assert output == {}, "missing file starts from an empty config"
    assert rc.exists(), "missing file is created"
    assert rc.read_text(encoding="utf-8") == "", "created file is empty"
    assert not pathlib.Path(f"{rc}.old").exists(), "no backup for an absent file"


def test_unparseable_custom_config_backed_up_beside_it(
    tmp_path: pathlib.Path,
) -> None:
    """An unparseable custom config is backed up next to itself."""
    rc = tmp_path / "customrc"
    rc.write_text("{broken", encoding="utf-8")
    backup = pathlib.Path(f"{rc}.old")

    output = read_config(str(rc))

    assert backup.exists(), "the unreadable file is preserved beside itself"
    assert not rc.exists(), "the unreadable file is moved to the backup"
    assert any(str(backup) in message for message in output.load_warnings), (
        "the message names the actual backup path"
    )


def test_legacy_null_image_type_migrated_to_default() -> None:
    """A legacy null image type is migrated to the application default."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"image type": null}', encoding="utf-8")

        output = read_config(str(rc))

        assert output["image type"] == DEFAULTS["image type"], (
            "null image type is migrated to the default"
        )
        assert not output.load_warnings, "no warning is raised for the migrated value"


def test_null_image_type_round_trips_as_default() -> None:
    """The migrated value is written back as the default, not null."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"image type": null}', encoding="utf-8")

        output = read_config(str(rc))
        write_config(str(rc), output)
        persisted = json.loads(slurp(rc))

        assert persisted["image type"] == "pdf", "migrated value is stored, not null"


def test_null_image_type_migration_logged_at_info(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The migration is logged at INFO with no warning for the migrated value."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"image type": null}', encoding="utf-8")

        with caplog.at_level(logging.INFO):
            read_config(str(rc))

        info_messages = [r.message for r in caplog.records if r.levelno == logging.INFO]
        assert any(
            "image type" in message and "migrated" in message
            for message in info_messages
        ), "migration is logged at INFO"
        assert not any(
            "image type" in r.message
            for r in caplog.records
            if r.levelno == logging.WARNING
        ), "no warning is logged for the migrated image type"


def test_libusb_cache_warning_defaults_on_and_round_trips() -> None:
    """The libusb caching warning defaults on and persists when suppressed."""
    assert DEFAULTS["warn-libusb-cache"] is True, "defaults to warning"

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "warn-libusb-cache" not in output, (
            "the raw config does not invent the key"
        )
        add_defaults(output)
        assert output["warn-libusb-cache"] is True, "add_defaults fills the default"

        output["warn-libusb-cache"] = False
        write_config(str(rc), cast("dict[str, object]", cast("object", output)))
        persisted = json.loads(slurp(rc))
        assert persisted["warn-libusb-cache"] is False, (
            "the suppressed warning is written back"
        )


def test_alternate_rotation_defaults_off_and_round_trips() -> None:
    """The alternate rotation setting defaults to off and persists on write."""
    config = dict(DEFAULTS)
    assert config["alternate rotation"] is False, "defaults to off"

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "alternate rotation" not in output, (
            "the raw config does not invent the key"
        )
        add_defaults(output)
        assert output["alternate rotation"] is False, "add_defaults fills the default"

        config["alternate rotation"] = True
        write_config(str(rc), cast("dict[str, object]", cast("object", config)))
        persisted = json.loads(slurp(rc))
        assert persisted["alternate rotation"] is True, (
            "the enabled toggle is written back"
        )


def test_editmode_defaults_to_text_and_round_trips() -> None:
    """The active layer defaults to the text layer and persists on write."""
    assert DEFAULTS["editmode"] == "text", "defaults to the text layer"

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "editmode" not in output, "the raw config does not invent the key"
        add_defaults(output)
        assert output["editmode"] == "text", "add_defaults fills the default"

        output["editmode"] = "annotation"
        write_config(str(rc), cast("dict[str, object]", cast("object", output)))
        persisted = json.loads(slurp(rc))
        assert persisted["editmode"] == "annotation", "the active layer is written"

        restored = read_config(str(rc))
        assert restored["editmode"] == "annotation", "and read back on the next launch"


def test_focus_zoom_defaults_to_full_size_and_round_trips() -> None:
    """The focus level defaults to 100% and persists on write."""
    assert DEFAULTS["focus zoom"] == DEFAULT_FOCUS_ZOOM, "defaults to 100%"
    assert DEFAULT_FOCUS_ZOOM == 1.0

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "focus zoom" not in output, "the raw config does not invent the key"
        add_defaults(output)
        assert output["focus zoom"] == DEFAULT_FOCUS_ZOOM, (
            "add_defaults fills the default"
        )

        output["focus zoom"] = 1.25
        write_config(str(rc), cast("dict[str, object]", cast("object", output)))
        persisted = json.loads(slurp(rc))
        assert persisted["focus zoom"] == 1.25, "the level is written back"

        restored = read_config(str(rc))
        assert restored["focus zoom"] == 1.25, "and read back on the next launch"


def test_unrecognised_editmode_resets_to_default() -> None:
    """An unknown active layer is reset to the text layer."""
    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text('{"editmode": "sideways"}', encoding="utf-8")

        output = read_config(str(rc))

        assert output["editmode"] == "text", "an unknown layer falls back to text"
        assert not output.load_warnings, "the reset value raises no user warning"


def test_tessdata_directory_defaults_to_empty() -> None:
    """The tessdata directory defaults to the automatic setting."""
    assert DEFAULTS["tessdata directory"] == ""

    with tempfile.TemporaryDirectory() as tmpdirname:
        rc = pathlib.Path(tmpdirname) / "scantpaperrc"
        rc.write_text("{}", encoding="utf-8")

        output = read_config(str(rc))
        assert "tessdata directory" not in output, (
            "the raw config does not invent the key"
        )
        add_defaults(output)
        assert output["tessdata directory"] == "", "add_defaults fills the default"

        output["tessdata directory"] = "/models/tessdata_best"
        write_config(str(rc), cast("dict[str, object]", cast("object", output)))
        persisted = json.loads(slurp(rc))
        assert persisted["tessdata directory"] == "/models/tessdata_best", (
            "the selection is written"
        )

        restored = read_config(str(rc))
        assert restored["tessdata directory"] == "/models/tessdata_best", (
            "and read back on the next launch"
        )


def test_boolean_defaults_keep_their_explicit_values() -> None:
    """Every boolean setting has a deliberate default value."""
    expected = {
        "window_maximize": True,
        "downsample": False,
        "cache options": True,
        "restore window": True,
        "set_timestamp": True,
        "use_time": False,
        "use_timezone": True,
        "cache-device-list": True,
        "warn-libusb-cache": True,
        "unpaper on scan": False,
        "auto-rotate on scan": False,
        "allow-batch-flatbed": False,
        "cancel-between-pages": False,
        "adf-defaults-scan-all-pages": True,
        "cycle sane handle": False,
        "ignore-duplex-capabilities": False,
        "alternate rotation": False,
        "convert whitespace to underscores": False,
        "view files toggle": True,
        "threshold-before-ocr": False,
        "OCR on scan": True,
        "udt_on_scan": False,
        "post_save_hook": False,
        "auto-open-scan-dialog": True,
        "close_dialog_on_save": True,
    }

    for key, value in expected.items():
        assert DEFAULTS[key] is value, f"{key} defaults to {value}"


def test_single_character_config_is_treated_as_corrupt(
    tmp_path: pathlib.Path,
) -> None:
    """A one-character settings file is still backed up, not ignored."""
    rc = tmp_path / "scantpaperrc"
    rc.write_text("{", encoding="utf-8")

    output = read_config(str(rc))

    assert pathlib.Path(f"{rc}.old").exists(), "the corrupt file is backed up"
    assert output.load_warnings, "the reset is reported to the user"


def test_remove_invalid_paper_rejects_non_dict_with_known_keys() -> None:
    """A non-dict paper entry is removed even if it names every edge key."""
    paper: dict[str, object] = {"bad": ["x", "y", "t", "l"]}

    remove_invalid_paper(paper)

    assert paper == {}, "a list that happens to name the keys is not a paper entry"


def test_import_metadata_without_datetime_keeps_other_fields() -> None:
    """Metadata without a datetime still updates the text fields."""
    config = ConfigDict({"version": "1.7.3"})

    update_config_from_imported_metadata(config, {"title": "title"})

    assert config == {"version": "1.7.3", "title": "title"}


def test_import_metadata_with_use_time_keeps_the_time_of_day(
    mocker: pytest.MockerFixture,
) -> None:
    """With use_time enabled the imported offset keeps hours and minutes."""
    mocker.patch("scantpaper.config.dt.datetime", MockedDateTime)
    config = ConfigDict({"use_time": True, "datetime offset": timedelta(seconds=0)})
    metadata: dict[str, object] = {
        "datetime": datetime(2017, 12, 31, 12, 30, 15, tzinfo=_LOCAL_TZ),
    }

    update_config_from_imported_metadata(config, metadata)

    assert config["datetime offset"] == timedelta(days=-1, seconds=45015)


def test_flatbed_delay_defaults_off_and_round_trips(
    tmp_path: pathlib.Path,
) -> None:
    """Old configs gain the off default and an integer delay round-trips."""
    assert DEFAULTS["delay-between-flatbed-scans"] == 0
    legacy = ConfigDict({"version": "1.7.3"})
    add_defaults(legacy)
    assert legacy["delay-between-flatbed-scans"] == 0

    rc = tmp_path / "scantpaperrc"
    write_config(str(rc), ConfigDict({"delay-between-flatbed-scans": 5}))
    output = read_config(str(rc))
    assert output["delay-between-flatbed-scans"] == 5


def test_clear_metadata_preference_defaults_off_and_round_trips(
    tmp_path: pathlib.Path,
) -> None:
    """Old configs gain the off default and an enabled value persists."""
    assert DEFAULTS["clear-metadata-on-new-document"] is False
    legacy = ConfigDict({"version": "1.7.3"})
    add_defaults(legacy)
    assert legacy["clear-metadata-on-new-document"] is False

    rc = tmp_path / "scantpaperrc"
    enabled = ConfigDict({"clear-metadata-on-new-document": True})
    write_config(str(rc), enabled)
    output = read_config(str(rc))
    assert output["clear-metadata-on-new-document"] is True


def test_reset_document_metadata_keeps_suggestions_and_other_settings() -> None:
    """Resetting metadata clears defaults and date but keeps history."""
    settings: dict[str, object] = {
        "title": "Old title",
        "author": "Old author",
        "subject": "Old subject",
        "keywords": "old, keywords",
        "datetime offset": timedelta(days=2, hours=3),
        "title-suggestions": ["Old title", "Another title"],
        "author-suggestions": ["Old author"],
        "subject-suggestions": ["Old subject"],
        "keywords-suggestions": ["old, keywords"],
        "unrelated": "keep",
    }

    reset_document_metadata(settings)

    assert settings["title"] is None
    assert settings["author"] is None
    assert settings["subject"] is None
    assert settings["keywords"] is None
    assert settings["datetime offset"] == timedelta(seconds=0)
    assert settings["title-suggestions"] == ["Old title", "Another title"]
    assert settings["author-suggestions"] == ["Old author"]
    assert settings["subject-suggestions"] == ["Old subject"]
    assert settings["keywords-suggestions"] == ["old, keywords"]
    assert settings["unrelated"] == "keep"
