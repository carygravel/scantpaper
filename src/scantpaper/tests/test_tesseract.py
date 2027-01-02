"""Test tesseract helper functions."""

from __future__ import annotations

import dataclasses
import pathlib
import re
import subprocess
from typing import TYPE_CHECKING

import pytest
import tesserocr
from PIL import Image

from scantpaper import config
from scantpaper.const import REAL_TOOL_WAIT_MS
from scantpaper.document import Document
from scantpaper.helpers import Proc
from scantpaper.loop_helpers import safe_mainloop
from scantpaper.tesseract import (
    ENGINE_MODE_LSTM,
    PageOrientation,
    TesseractParameter,
    _contains_traineddata,
    _iso639_1to3,
    _nested_tessdata_dirs,
    code2name,
    detect_orientation,
    engine_mode_name,
    find_system_tessdata_dir,
    get_tesseract_codes,
    get_tesseract_parameters,
    get_tesseract_variables,
    join_language_spec,
    languages,
    locale_installed,
    orientation_correction,
    orientation_detector,
    osd_available,
    parse_variables,
    resolve_file_variables,
    resolve_tessdata_dir,
    split_language_spec,
    validate_file_variables,
    validate_language_spec,
    validate_tessdata_dir,
    validate_variable_names,
)
from scantpaper.tests.environment import requires_tool

if TYPE_CHECKING:
    from collections.abc import Callable


def _select_multiple_languages(codes: list[str]) -> str:
    """Pick a primary and an additional language for a multi-language test."""
    languages = [code for code in codes if code not in {"osd", "equ"}]
    if len(languages) < 2:
        pytest.skip("requires two installed OCR languages")
    if "eng" in languages:
        languages.remove("eng")
        return "+".join(["eng", languages[0]])
    return "+".join(languages[:2])


def test_select_multiple_languages_eng_first() -> None:
    """English is chosen as the primary when it is installed."""
    assert _select_multiple_languages(["deu", "eng", "fra"]) == "eng+deu"


def test_select_multiple_languages_no_eng() -> None:
    """The first two installed languages are used when English is absent."""
    assert _select_multiple_languages(["deu", "fra"]) == "deu+fra"


def test_select_multiple_languages_filters_osd_equ() -> None:
    """Osd and equ are not treated as OCR languages."""
    assert _select_multiple_languages(["osd", "eng", "equ", "deu"]) == "eng+deu"


def test_select_multiple_languages_too_few_skips() -> None:
    """A single installed language skips the multi-language test."""
    with pytest.raises(pytest.skip.Exception):
        _select_multiple_languages(["eng"])


def test_tesseract_code_conversions() -> None:
    """Test tesseract helper functions."""
    assert languages(["eng", "deu", "chi-sim-vert"]) == {
        "chi-sim-vert": "Chinese - Simplified (vertical)",
        "eng": "English",
        "deu": "German",
    }, "test languages()"
    assert _iso639_1to3("en") == "eng", "_iso639_1to3 en"
    assert _iso639_1to3("C") == "eng", "_iso639_1to3 C"
    assert _iso639_1to3("c") == "eng", "_iso639_1to3 c (lowercase)"
    assert _iso639_1to3("zh") == "chi-sim", "_iso639_1to3 zh"
    assert locale_installed("en_GB", ["eng"]) == "", "language installed"
    assert re.search(r"install", locale_installed("de_DE", ["eng"])), (
        "language installable"
    )
    assert re.search(r"developers", locale_installed("kw_KW", ["eng"])), (
        "language not installable"
    )
    assert re.search(r"necessary", locale_installed("zz_ZZ", ["eng"])), (
        "language unknown"
    )
    # Test C.UTF-8 locale - should map to en_US like C does
    assert locale_installed("C.UTF-8", ["eng"]) == "", (
        "C.UTF-8 locale should map to eng"
    )
    # Test uppercase C locale still works
    assert locale_installed("C", ["eng"]) == "", "C locale should map to eng"


@requires_tool("tesseract")
@pytest.mark.integration
def test_get_tesseract_codes() -> None:
    """Test get_tesseract_codes()."""
    assert isinstance(get_tesseract_codes(), list), "get_tesseract_codes() returns list"


def test_get_tesseract_codes_mocked(mocker: pytest.MockerFixture) -> None:
    """Test get_tesseract_codes() with mocked exec_command."""
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")

    # Case 1: stdout is None (tesseract not found)
    mock_exec.return_value = Proc(-1, None, "not found")
    assert get_tesseract_codes() == []

    # Case 2: stdout with header and trailing newline
    mock_exec.return_value = Proc(
        0, "List of available languages (3):\neng\ndeu\nosd\n", ""
    )
    assert get_tesseract_codes() == ["eng", "deu", "osd"]

    # Case 3: stdout without header, without trailing newline
    mock_exec.return_value = Proc(0, "eng\ndeu", "")
    assert get_tesseract_codes() == ["eng", "deu"]


def test_osd_available(mocker: pytest.MockerFixture) -> None:
    """OSD is available only when the language list contains osd."""
    resolve = mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=("/tessdata/", None),
    )
    codes = mocker.patch(
        "scantpaper.tesseract.get_tesseract_codes",
        return_value=["eng", "osd"],
    )
    assert osd_available("custom")
    resolve.assert_called_once_with("custom")
    codes.assert_called_once_with("/tessdata/")

    codes.return_value = ["eng"]
    assert not osd_available()


def test_osd_available_without_a_resolved_directory(
    mocker: pytest.MockerFixture,
) -> None:
    """An unusable tessdata directory makes OSD unavailable."""
    mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=(None, "bad tessdata"),
    )
    codes = mocker.patch("scantpaper.tesseract.get_tesseract_codes")
    assert osd_available() is False
    codes.assert_not_called()

    mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=(None, None),
    )
    assert osd_available() is False
    codes.assert_not_called()


def test_orientation_detector_uses_osd_only_api(
    mocker: pytest.MockerFixture,
) -> None:
    """The orientation API loads osd data and uses OSD-only segmentation."""
    mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=("/tessdata/", None),
    )
    mock_api = mocker.patch("scantpaper.tesseract.tesserocr.PyTessBaseAPI")
    instance = mock_api.return_value
    instance.__enter__.return_value = instance

    with orientation_detector("custom") as api:
        assert api is instance

    mock_api.assert_called_once_with(init=False)
    instance.InitFull.assert_called_once_with(path="/tessdata/", lang="osd")
    instance.SetPageSegMode.assert_called_once_with(tesserocr.PSM.OSD_ONLY)
    instance.__exit__.assert_called_once()


def test_orientation_detector_initialisation_failure(
    mocker: pytest.MockerFixture,
) -> None:
    """A failure to load osd data propagates without setting a mode."""
    mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=("/tessdata/", None),
    )
    mock_api = mocker.patch("scantpaper.tesseract.tesserocr.PyTessBaseAPI")
    instance = mock_api.return_value
    instance.__enter__.return_value = instance
    instance.InitFull.side_effect = RuntimeError("no osd")

    with pytest.raises(RuntimeError, match="no osd"):
        orientation_detector().__enter__()

    instance.SetPageSegMode.assert_not_called()
    instance.__exit__.assert_called_once()


def test_orientation_detector_rejects_a_bad_directory(
    mocker: pytest.MockerFixture,
) -> None:
    """An unresolvable tessdata directory is reported before tesseract starts."""
    mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=(None, "bad tessdata"),
    )
    mock_api = mocker.patch("scantpaper.tesseract.tesserocr.PyTessBaseAPI")

    with pytest.raises(RuntimeError, match="bad tessdata"):
        orientation_detector().__enter__()

    mock_api.assert_not_called()


def test_orientation_detector_rejects_a_missing_directory(
    mocker: pytest.MockerFixture,
) -> None:
    """A directory that resolves to nothing is reported before tesseract starts."""
    mocker.patch(
        "scantpaper.tesseract.resolve_tessdata_dir",
        return_value=(None, None),
    )
    mock_api = mocker.patch("scantpaper.tesseract.tesserocr.PyTessBaseAPI")

    with pytest.raises(RuntimeError, match="tessdata directory not found"):
        orientation_detector().__enter__()

    mock_api.assert_not_called()


def test_detect_orientation_uses_in_memory_pixels(
    mocker: pytest.MockerFixture,
) -> None:
    """Detection passes the image to tesseract and returns its result."""
    api = mocker.Mock()
    api.DetectOrientationScript.return_value = {
        "orient_deg": 90,
        "orient_conf": 21.5,
        "script_name": "Latin",
        "script_conf": 10.0,
    }
    image = Image.new("RGB", (4, 3), color=(255, 0, 0))

    assert detect_orientation(api, image) == PageOrientation(90, 21.5)
    passed = api.SetImage.call_args.args[0]
    assert passed.mode == "L"
    assert passed.size == image.size

    api.DetectOrientationScript.return_value = None
    assert detect_orientation(api, image) is None


def test_orientation_correction_skips_uncertain_results() -> None:
    """Only a detection with a clear margin yields a rotation to apply."""
    assert orientation_correction(None) is None
    assert orientation_correction(PageOrientation(90, 6.9)) is None
    assert orientation_correction(PageOrientation(180, 4.0)) is None
    assert orientation_correction(PageOrientation(90, 7.0)) == 90
    assert orientation_correction(PageOrientation(90, 13.28)) == 90
    assert orientation_correction(PageOrientation(0, 7.0)) == 0
    assert orientation_correction(PageOrientation(180, 20.0)) == 180
    assert orientation_correction(PageOrientation(270, 20.0)) == 270
    assert orientation_correction(PageOrientation(360, 20.0)) == 0


def test_orientation_correction_uses_pil_rotation() -> None:
    """A detected clockwise rotation is undone by PIL's positive angle."""
    original = Image.new("L", (8, 4))
    original.putpixel((1, 1), 255)
    clockwise = original.rotate(-90, expand=True)

    angle = orientation_correction(PageOrientation(90, 20.0))
    assert angle == 90
    corrected = clockwise.rotate(angle, expand=True)
    assert corrected.tobytes() == original.tobytes()


def test_page_orientation_is_immutable() -> None:
    """A detected orientation cannot be changed after construction."""
    orientation = PageOrientation(90, 20.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        orientation.__setattr__("angle", 180)


def test_split_language_spec() -> None:
    """Test splitting language specifications."""
    assert split_language_spec(None) == []
    assert split_language_spec("") == []
    assert split_language_spec("eng") == ["eng"]
    assert split_language_spec("deu+eng") == ["deu", "eng"]
    assert split_language_spec(" deu + eng + ") == ["deu", "eng"]
    assert split_language_spec("eng++fra") == ["eng", "fra"]
    assert split_language_spec("deu+deu+eng") == ["deu", "eng"]


def test_join_language_spec() -> None:
    """Test joining language specifications."""
    assert join_language_spec(None) == ""
    assert join_language_spec("eng") == "eng"
    assert join_language_spec("deu", ["eng"]) == "deu+eng"
    assert join_language_spec("deu", ["eng", "fra"]) == "deu+eng+fra"
    assert join_language_spec(" deu ", [" eng ", ""]) == "deu+eng"
    assert join_language_spec("deu", ["deu", "eng"]) == "deu+eng"
    assert join_language_spec(None, ["eng", "deu"]) == "eng+deu"
    assert join_language_spec("deu", split_language_spec("deu+eng")) == "deu+eng"


def test_parse_variables() -> None:
    """Test parsing tesseract variables."""
    assert parse_variables(None) == {}
    assert parse_variables("") == {}
    assert parse_variables("user_words_file=/tmp/words.txt") == {
        "user_words_file": "/tmp/words.txt"
    }
    assert parse_variables(
        "\n# comment\n user_words_file = /tmp/words.txt \n\n"
        " tessedit_char_whitelist = 0123 \n"
    ) == {
        "user_words_file": "/tmp/words.txt",
        "tessedit_char_whitelist": "0123",
    }
    assert parse_variables("some_variable=a=b") == {"some_variable": "a=b"}
    assert parse_variables("x=1\nx=2") == {"x": "2"}
    assert parse_variables("-c tessedit_char_whitelist=0123") == {
        "tessedit_char_whitelist": "0123"
    }
    with pytest.raises(ValueError, match="line 2"):
        parse_variables("good=1\nbad")
    with pytest.raises(ValueError, match="line 1"):
        parse_variables("=value")
    with pytest.raises(ValueError, match="line 1"):
        parse_variables("-c bad")


def test_parse_variables_command_line_flags() -> None:
    """Test that command-line options are rejected with the parameter to use."""
    with pytest.raises(ValueError, match="--user-words") as excinfo:
        parse_variables("--user-words /tmp/words.txt")
    assert "user_words_file" in str(excinfo.value)
    assert "/tmp/words.txt" in str(excinfo.value)

    with pytest.raises(ValueError, match="--user-patterns") as excinfo:
        parse_variables("--user-patterns /tmp/patterns")
    assert "user_patterns_file" in str(excinfo.value)

    with pytest.raises(ValueError, match="--dpi") as excinfo:
        parse_variables("--dpi 300")
    assert "user_defined_dpi" in str(excinfo.value)

    with pytest.raises(ValueError, match="--psm") as excinfo:
        parse_variables("--psm 6")
    assert "user_defined_dpi" not in str(excinfo.value)


def test_validate_file_variables(tmp_path: pathlib.Path) -> None:
    """Test checking file-valued engine parameters."""
    assert validate_file_variables({}) is None

    missing = tmp_path / "missing.txt"
    error = validate_file_variables({"user_words_file": str(missing)})
    assert error is not None
    assert "user_words_file" in error
    assert str(missing) in error

    words = tmp_path / "words.txt"
    words.write_text("fox\n")
    assert validate_file_variables({"user_words_file": str(words)}) is None

    # A tilde is not expanded, so a path under the home directory is used
    # literally and reported as resolved.
    error = validate_file_variables({"user_words_file": "~/words.txt"})
    assert error is not None
    assert "~" in error


def test_validate_file_variables_unreadable(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """Test that an unreadable word list is reported."""
    words = tmp_path / "words.txt"
    words.write_text("fox\n")
    mocker.patch("scantpaper.tesseract.os.access", return_value=False)
    error = validate_file_variables({"user_patterns_file": str(words)})
    assert error is not None
    assert "user_patterns_file" in error
    assert str(words) in error


def test_resolve_file_variables() -> None:
    """Test that file-valued parameters are resolved and others are left alone."""
    resolved = resolve_file_variables(
        {"user_words_file": "words.txt", "tessedit_char_whitelist": "0123"}
    )
    assert resolved["user_words_file"] == str(pathlib.Path("words.txt").resolve())
    assert resolved["tessedit_char_whitelist"] == "0123"


def test_validate_language_spec() -> None:
    """Test finding languages that are not installed."""
    assert validate_language_spec("eng", ["eng", "deu"]) == []
    assert validate_language_spec("deu+eng", ["eng"]) == ["deu"]
    assert validate_language_spec("deu+deu", ["eng"]) == ["deu"]
    assert validate_language_spec(None, ["eng"]) == []


def test_validate_variable_names() -> None:
    """Test finding unknown tesseract variables."""
    known = {"user_words_file", "tessedit_char_whitelist"}
    assert validate_variable_names({"user_words_file": "x"}, known) == []
    assert validate_variable_names({"bad": "x", "user_words_file": "x"}, known) == [
        "bad"
    ]
    assert validate_variable_names({"bad": "x"}, None) == []


def test_get_tesseract_variables(mocker: pytest.MockerFixture) -> None:
    """Test querying the tesseract variable names."""
    get_tesseract_parameters.cache_clear()
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(
        0,
        "Tesseract parameters:\n"
        "user_words_file\tSTRING\tUser words file\n"
        "preserve_interword_spaces\tINT\t0\n",
        "",
    )
    assert get_tesseract_variables() == {
        "user_words_file",
        "preserve_interword_spaces",
    }
    # Cached: the command is only called once.
    assert get_tesseract_variables() == {
        "user_words_file",
        "preserve_interword_spaces",
    }
    mock_exec.assert_called_once()

    get_tesseract_parameters.cache_clear()
    mock_exec.return_value = Proc(-1, None, "not found")
    assert get_tesseract_variables() is None

    get_tesseract_parameters.cache_clear()
    mock_exec.return_value = Proc(0, "Tesseract parameters:\n", "")
    assert get_tesseract_variables() is None

    get_tesseract_parameters.cache_clear()
    mock_exec.return_value = Proc(0, "unexpected output\n", "")
    assert get_tesseract_variables() is None


def test_get_tesseract_parameters(mocker: pytest.MockerFixture) -> None:
    """Test parsing parameter names, defaults and descriptions."""
    get_tesseract_parameters.cache_clear()
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(
        0,
        "Tesseract parameters:\n"
        "user_defined_dpi\t70\tUser defined image DPI\n"
        "tessedit_char_whitelist\t\tWhitelist of characters\n"
        "some_parameter\t\tA description\twith a tab\n",
        "",
    )
    assert get_tesseract_parameters() == (
        TesseractParameter("user_defined_dpi", "70", "User defined image DPI"),
        TesseractParameter("tessedit_char_whitelist", "", "Whitelist of characters"),
        TesseractParameter("some_parameter", "", "A description\twith a tab"),
    )
    # Both views share the one cached shell-out.
    assert get_tesseract_variables() == {
        "user_defined_dpi",
        "tessedit_char_whitelist",
        "some_parameter",
    }
    mock_exec.assert_called_once()


def test_get_tesseract_parameters_ignores_malformed_rows(
    mocker: pytest.MockerFixture,
) -> None:
    """Test that rows without three fields are ignored."""
    get_tesseract_parameters.cache_clear()
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(
        0,
        "Tesseract parameters:\n"
        "not a parameter row\n"
        "two_fields\tvalue\n"
        "\t\tmissing name\n",
        "",
    )
    assert get_tesseract_parameters() is None
    assert get_tesseract_variables() is None
    mock_exec.assert_called_once()


@pytest.mark.integration
def test_tesseract_in_thread(
    temp_png: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test importing PDF."""
    args = [
        config.CONVERT_COMMAND,
        "-density",
        "300",
        "label:The quick brown fox",
        "-alpha",
        "Off",
        "-depth",
        "1",
        "-colorspace",
        "Gray",
        "-family",
        "DejaVu Sans",
        "-pointsize",
        "12",
        temp_png.name,
    ]
    subprocess.run(args, check=True)

    slist = Document(db=temp_db.name)

    import_in_mainloop(slist, [temp_png.name])

    image_id_before = get_page_sync(slist.thread, id=1).image_id

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.tesseract(
        page=slist.data[0][2],
        language="eng",
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    assert page.image_id == image_id_before, "OCR does not change the stored image"
    hocr = page.export_hocr()
    assert re.search(r"T[hn]e", hocr), 'Tesseract returned "The"'
    assert re.search(r"quick", hocr), 'Tesseract returned "quick"'
    assert re.search(r"brown", hocr), 'Tesseract returned "brown"'
    assert re.search(r"f(o|0)x", hocr), 'Tesseract returned "fox"'


@requires_tool("tesseract")
@pytest.mark.integration
def test_tesseract_with_multiple_languages(
    temp_png: object,
    temp_db: object,
    import_in_mainloop: Callable[[object, list[str]], None],
    get_page_sync: Callable[..., object],
) -> None:
    """Test OCR with an ordered multi-language specification."""
    language = _select_multiple_languages(get_tesseract_codes())

    args = [
        config.CONVERT_COMMAND,
        "-density",
        "300",
        "label:The quick brown fox",
        "-alpha",
        "Off",
        "-depth",
        "1",
        "-colorspace",
        "Gray",
        "-family",
        "DejaVu Sans",
        "-pointsize",
        "12",
        temp_png.name,
    ]
    subprocess.run(args, check=True)

    slist = Document(db=temp_db.name)
    import_in_mainloop(slist, [temp_png.name])

    mlp = safe_mainloop(REAL_TOOL_WAIT_MS)
    slist.tesseract(
        page=slist.data[0][2],
        language=language,
        finished_callback=lambda _response: mlp.quit(),
    )
    mlp.run()

    page = get_page_sync(slist.thread, id=1)
    hocr = page.export_hocr()
    assert re.search(r"quick", hocr), 'Tesseract returned "quick"'


def _make_tessdata(path: pathlib.Path) -> pathlib.Path:
    """Create a directory that looks like a tessdata directory."""
    path.mkdir(parents=True, exist_ok=True)
    (path / "eng.traineddata").write_bytes(b"")
    return path


def test_validate_tessdata_dir_accepts_direct_traineddata(
    tmp_path: pathlib.Path,
) -> None:
    """A directory directly containing traineddata is valid."""
    _make_tessdata(tmp_path)
    assert validate_tessdata_dir(str(tmp_path)) is None


def test_validate_tessdata_dir_rejects_missing(tmp_path: pathlib.Path) -> None:
    """A missing directory is reported."""
    error = validate_tessdata_dir(str(tmp_path / "missing"))
    assert error is not None
    assert "does not exist" in error
    assert "missing" in error


def test_validate_tessdata_dir_rejects_file(tmp_path: pathlib.Path) -> None:
    """A file is not a tessdata directory."""
    path = tmp_path / "eng.traineddata"
    path.write_bytes(b"")
    error = validate_tessdata_dir(str(path))
    assert error is not None
    assert "not a directory" in error


def test_validate_tessdata_dir_rejects_unreadable(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """An unreadable directory is reported."""
    path = tmp_path / "unreadable"
    path.mkdir()
    mocker.patch("scantpaper.tesseract.os.access", return_value=False)
    error = validate_tessdata_dir(str(path))
    assert error is not None
    assert "cannot be read" in error


def test_validate_tessdata_dir_rejects_nested_data(tmp_path: pathlib.Path) -> None:
    """Only traineddata directly in the directory counts."""
    _make_tessdata(tmp_path / "tessdata")
    error = validate_tessdata_dir(str(tmp_path))
    assert error is not None
    assert "No Tesseract language data" in error
    assert str((tmp_path / "tessdata").resolve()) + "/" in error


def test_find_system_tessdata_dir_from_glob(mocker: pytest.MockerFixture) -> None:
    """The distribution layout is found with a glob."""
    mock_glob = mocker.patch.object(
        pathlib.Path,
        "glob",
        return_value=["/usr/share/tesseract-ocr/4.00/tessdata"],
    )
    assert find_system_tessdata_dir() == "/usr/share/tesseract-ocr/4.00/tessdata"
    mock_glob.assert_called_with("*/tessdata")


def test_find_system_tessdata_dir_flat_layout(mocker: pytest.MockerFixture) -> None:
    """The SUSE flat layout is found when no versioned directory exists."""
    mocker.patch.object(pathlib.Path, "glob", return_value=[])
    mocker.patch.object(
        pathlib.Path,
        "is_dir",
        autospec=True,
        side_effect=lambda self: (
            self == pathlib.Path("/usr/share/tesseract-ocr/tessdata")
        ),
    )
    assert find_system_tessdata_dir() == "/usr/share/tesseract-ocr/tessdata"


def test_find_system_tessdata_dir_none(mocker: pytest.MockerFixture) -> None:
    """No guess is returned when no layout matches."""
    mocker.patch.object(pathlib.Path, "glob", return_value=[])
    mocker.patch.object(pathlib.Path, "is_dir", return_value=False)
    mocker.patch("scantpaper.tesseract.shutil.which", return_value=None)
    assert find_system_tessdata_dir() is None


def test_resolve_tessdata_dir_explicit_wins(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit selection wins over TESSDATA_PREFIX."""
    explicit = _make_tessdata(tmp_path / "best")
    environment = _make_tessdata(tmp_path / "system")
    monkeypatch.setenv("TESSDATA_PREFIX", str(environment))
    path, error = resolve_tessdata_dir(str(explicit))
    assert error is None
    assert path == str(explicit.resolve()) + "/"


def test_resolve_tessdata_dir_uses_environment(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TESSDATA_PREFIX is used when nothing is selected."""
    environment = _make_tessdata(tmp_path / "system")
    monkeypatch.setenv("TESSDATA_PREFIX", str(environment))
    path, error = resolve_tessdata_dir("")
    assert error is None
    assert path == str(environment.resolve()) + "/"


def test_resolve_tessdata_dir_uses_system_default(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest.MockerFixture,
) -> None:
    """The system default is used without a selection or environment."""
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    system = _make_tessdata(tmp_path / "system")
    mocker.patch(
        "scantpaper.tesseract.tesserocr.get_languages",
        return_value=(str(system), ["eng"]),
    )
    path, error = resolve_tessdata_dir("")
    assert error is None
    assert path == str(system.resolve()) + "/"


def test_resolve_tessdata_dir_does_not_fall_back(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An invalid explicit selection is not replaced by the environment."""
    environment = _make_tessdata(tmp_path / "system")
    monkeypatch.setenv("TESSDATA_PREFIX", str(environment))
    path, error = resolve_tessdata_dir(str(tmp_path / "missing"))
    assert path is None
    assert error is not None
    assert "does not exist" in error


def test_resolve_tessdata_dir_rejects_broad_environment(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest.MockerFixture,
) -> None:
    """A broad TESSDATA_PREFIX is rejected without asking tesseract."""
    _make_tessdata(tmp_path / "tessdata")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    mock_languages = mocker.patch("scantpaper.tesseract.tesserocr.get_languages")
    path, error = resolve_tessdata_dir("")
    assert path is None
    assert error is not None
    assert "No Tesseract language data" in error
    mock_languages.assert_not_called()


def test_resolve_tessdata_dir_falls_back_from_dot_slash(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest.MockerFixture,
) -> None:
    """The distribution fallback is used when tesseract reports ./."""
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    system = _make_tessdata(tmp_path / "system")
    mocker.patch(
        "scantpaper.tesseract.tesserocr.get_languages",
        return_value=("./", []),
    )
    mocker.patch(
        "scantpaper.tesseract.find_system_tessdata_dir",
        return_value=str(system),
    )
    path, error = resolve_tessdata_dir("")
    assert error is None
    assert path == str(system.resolve()) + "/"


def test_get_tesseract_codes_uses_tessdata_dir(
    mocker: pytest.MockerFixture,
) -> None:
    """A known directory is passed to tesseract."""
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(0, "eng\ndeu\n", "")
    assert get_tesseract_codes("/models/tessdata/") == ["eng", "deu"]
    mock_exec.assert_called_once_with(
        ["tesseract", "--list-langs", "--tessdata-dir", "/models/tessdata/"]
    )


def test_get_tesseract_codes_guards_broad_environment(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest.MockerFixture,
) -> None:
    """A broad TESSDATA_PREFIX is rejected before tesseract runs."""
    _make_tessdata(tmp_path / "tessdata")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    assert get_tesseract_codes() == []
    mock_exec.assert_not_called()


def test_get_tesseract_codes_uses_valid_environment(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest.MockerFixture,
) -> None:
    """A valid TESSDATA_PREFIX is passed to tesseract."""
    environment = _make_tessdata(tmp_path / "system")
    monkeypatch.setenv("TESSDATA_PREFIX", str(environment))
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(0, "eng\n", "")
    assert get_tesseract_codes() == ["eng"]
    mock_exec.assert_called_once_with(
        [
            "tesseract",
            "--list-langs",
            "--tessdata-dir",
            str(environment.resolve()) + "/",
        ]
    )


def test_validate_tessdata_dir_without_suggestion(tmp_path: pathlib.Path) -> None:
    """An empty directory with no tessdata child reports no suggestion."""
    error = validate_tessdata_dir(str(tmp_path))
    assert error is not None
    assert "No Tesseract language data" in error
    assert "Did you mean" not in error


def test_validate_tessdata_dir_handles_unreadable_listing(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """A directory whose listing fails is reported as unreadable."""
    mocker.patch("scantpaper.tesseract.os.access", return_value=True)
    mocker.patch.object(pathlib.Path, "iterdir", side_effect=OSError("denied"))
    error = validate_tessdata_dir(str(tmp_path))
    assert error is not None
    assert "No Tesseract language data" in error


def test_resolve_tessdata_dir_default_not_found(
    monkeypatch: pytest.MonkeyPatch, mocker: pytest.MockerFixture
) -> None:
    """Tesseract reporting ./ with no guess is an error."""
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    mocker.patch(
        "scantpaper.tesseract.tesserocr.get_languages",
        return_value=("./", []),
    )
    mocker.patch("scantpaper.tesseract.find_system_tessdata_dir", return_value=None)
    path, error = resolve_tessdata_dir("")
    assert path is None
    assert error is not None
    assert "not found" in error


def test_resolve_tessdata_dir_validates_system_default(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: pytest.MockerFixture,
) -> None:
    """An invalid system default is reported rather than used."""
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    mocker.patch(
        "scantpaper.tesseract.tesserocr.get_languages",
        return_value=(str(tmp_path), []),
    )
    path, error = resolve_tessdata_dir("")
    assert path is None
    assert error is not None
    assert "No Tesseract language data" in error


def test_find_system_tessdata_dir_symlink(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """The homebrew-style symlink layout is found."""
    real = tmp_path / "real"
    (real / "bin").mkdir(parents=True)
    (real / "share" / "tessdata").mkdir(parents=True)
    exe = real / "bin" / "tesseract"
    exe.write_text("")
    link = tmp_path / "tesseract-link"
    link.symlink_to(exe)

    mocker.patch.object(pathlib.Path, "glob", return_value=[])
    mocker.patch.object(pathlib.Path, "is_dir", return_value=False)
    mocker.patch("scantpaper.tesseract.shutil.which", return_value=str(link))

    assert find_system_tessdata_dir() == str(real / "share" / "tessdata")


def test_engine_mode_name_known_and_unknown() -> None:
    """A known mode gets its label and an unknown one the default label."""
    assert engine_mode_name(ENGINE_MODE_LSTM) == "LSTM only"
    assert engine_mode_name("no-such-mode") == "Default"


def test_code2name_returns_unknown_code_unchanged() -> None:
    """A code that ISO 639 does not know is returned as-is."""
    assert code2name("zzz") == "zzz"


def test_contains_traineddata_handles_unreadable_directory(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """An unreadable directory is treated as containing no traineddata."""
    mocker.patch.object(pathlib.Path, "iterdir", side_effect=OSError("denied"))

    assert _contains_traineddata(tmp_path) is False


def test_nested_tessdata_dirs_handles_unreadable_directory(
    tmp_path: pathlib.Path, mocker: pytest.MockerFixture
) -> None:
    """An unreadable directory has no nested tessdata directories."""
    mocker.patch.object(pathlib.Path, "iterdir", side_effect=OSError("denied"))

    assert _nested_tessdata_dirs(tmp_path) == []


def test_get_tesseract_codes_explicit_path_ignores_environment(
    monkeypatch: pytest.MonkeyPatch, mocker: pytest.MockerFixture
) -> None:
    """An explicit tessdata path is not overridden by TESSDATA_PREFIX."""
    monkeypatch.setenv("TESSDATA_PREFIX", "/not/a/tessdata/dir")
    mock_resolve = mocker.patch("scantpaper.tesseract.resolve_tessdata_dir")
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(0, "eng\n", "")

    assert get_tesseract_codes("/chosen/tessdata") == ["eng"]

    mock_resolve.assert_not_called()
    mock_exec.assert_called_once_with(
        ["tesseract", "--list-langs", "--tessdata-dir", "/chosen/tessdata"]
    )


def test_tesseract_parameter_is_frozen() -> None:
    """The parameter record cannot be changed after construction."""
    parameter = TesseractParameter("name", "default", "description")

    with pytest.raises(dataclasses.FrozenInstanceError):
        parameter.__setattr__("name", "other")


def test_get_tesseract_parameters_without_stdout(
    mocker: pytest.MockerFixture,
) -> None:
    """A successful command with no stdout yields no parameters."""
    get_tesseract_parameters.cache_clear()
    mock_exec = mocker.patch("scantpaper.tesseract.exec_command")
    mock_exec.return_value = Proc(0, None, "not found")

    assert get_tesseract_parameters() is None
