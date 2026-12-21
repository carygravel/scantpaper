"""Tests for postprocess_controls.py."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import gi
import pytest

from scantpaper.const import DIALOG_ROW_SPACING
from scantpaper.helpers import Proc
from scantpaper.postprocess_controls import (
    MANAGED_VARIABLES,
    OCRControls,
    RotateControlRow,
    RotateControls,
)
from scantpaper.session_mixins import SessionMixins
from scantpaper.tesseract import TesseractParameter, get_tesseract_parameters

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

if TYPE_CHECKING:
    import pathlib
    from collections.abc import Callable


# Mock tesseract functions

pytestmark = pytest.mark.integration


def mock_get_tesseract_codes(_path: object = None) -> list[str]:
    """Mock get_tesseract_codes."""
    return ["eng", "deu", "fra"]


def mock_languages(_codes: list[str]) -> dict[str, str]:
    """Mock languages."""
    return {"eng": "English", "deu": "German", "fra": "French"}


def mock_get_tesseract_variables() -> set[str]:
    """Mock get_tesseract_variables."""
    return {"user_words_file", "tessedit_char_whitelist"}


@pytest.fixture
def mock_ocr_setup(mocker: pytest.MockerFixture) -> None:
    """Fixture for ocr setup."""
    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/usr/share/tesseract-ocr/5/tessdata/", None),
    )
    mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        side_effect=mock_get_tesseract_codes,
    )
    mocker.patch(
        "scantpaper.postprocess_controls.languages", side_effect=mock_languages
    )
    mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_variables",
        side_effect=mock_get_tesseract_variables,
    )


@pytest.mark.usefixtures("mock_ocr_setup")
def test_ocr_controls_default_language() -> None:
    """Test that OCRControls defaults to the first language if none provided."""
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "desc"]],
        engine="tesseract",
        language=None,  # Explicitly None
        active=False,
        threshold=False,
        threshold_value=50,
    )

    # If language is None, we expect language to be set to index of first
    # language (sorted).
    assert controls.language is not None


def test_error_callback_crash(mocker: pytest.MockerFixture) -> None:
    """Test that _error_callback does not crash with int page."""

    # Mocking SessionMixins which contains _error_callback
    class MockApp(SessionMixins):
        """Mock App."""

        def __init__(self) -> None:
            self.slist = mocker.Mock()
            self.post_process_progress = mocker.Mock()
            self.settings = {"message": {}}

    app = MockApp()

    # Setup mock response
    mock_response = mocker.Mock()
    mock_response.request.args = [{"page": 2}]  # int page
    mock_response.request.process = "tesseract"
    mock_response.type.name = "ERROR"
    mock_response.status = "Some error"

    # Mock slist behavior
    # find_page_by_uuid is called.
    app.slist.find_page_by_uuid.return_value = 0
    app.slist.data = [[1, None, 2]]  # [page_num, thumb, page_id]

    app._error_callback(mock_response)  # Should not raise an exception


def test_rotate_control_row_init() -> None:
    """Test RotateControlRow initialization."""
    row = RotateControlRow()
    assert isinstance(row.cbutton, Gtk.CheckButton)
    assert isinstance(row.side_cmbx, Gtk.DropDown)
    assert isinstance(row.angle_cmbx, Gtk.DropDown)
    assert row.get_spacing() == DIALOG_ROW_SPACING, "row widgets are spaced"


def test_rotate_controls_keep_natural_height_in_tall_page(
    wait_until: Callable[[Callable[[], bool]], None],
) -> None:
    """A tall scrolled page does not stretch the rotate rows."""
    window = Gtk.Window()
    scwin = Gtk.ScrolledWindow()
    scwin.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=DIALOG_ROW_SPACING)
    scwin.set_child(vbox)
    window.set_child(scwin)
    window.set_default_size(450, 1000)
    rotate_controls = RotateControls()
    vbox.append(rotate_controls)
    window.present()
    natural_height = rotate_controls.measure(Gtk.Orientation.VERTICAL, -1)[1]

    wait_until(lambda: window.get_mapped() and rotate_controls.get_height() > 0)

    assert rotate_controls.get_height() <= natural_height + 2, (
        "the rotate controls absorbed the surplus page height"
    )
    window.destroy()


class TestRotateControls:
    """Tests for RotateControls class."""

    @pytest.fixture
    def rotate_controls(self) -> RotateControls:
        """Fixture to create RotateControls instance."""
        return RotateControls()

    def test_init(self, rotate_controls: RotateControls) -> None:
        """Test initialization."""
        assert isinstance(rotate_controls, Gtk.Box)
        assert rotate_controls.get_orientation() == Gtk.Orientation.VERTICAL
        assert rotate_controls.get_spacing() == DIALOG_ROW_SPACING, "rows are spaced"
        assert rotate_controls.rotate_facing == 0
        assert rotate_controls.rotate_reverse == 0
        assert rotate_controls.can_duplex is True

    def test_does_not_expand_vertically(self, rotate_controls: RotateControls) -> None:
        """The rotate rows keep their natural height."""
        assert not rotate_controls.compute_expand(Gtk.Orientation.VERTICAL), (
            "rotate controls claim surplus height"
        )
        assert not rotate_controls._side1.get_vexpand(), (
            "first rotate row requests vertical expansion"
        )

    def test_init_with_properties(self) -> None:
        """Test initialization with properties (prevents AttributeError regression)."""
        controls = RotateControls(
            rotate_facing=90, rotate_reverse=180, can_duplex=False
        )
        assert controls.rotate_facing == 90
        assert controls.rotate_reverse == 180
        assert controls.can_duplex is False
        assert not controls._side1.side_cmbx.get_visible()

    def test_init_preserves_loaded_rotation(self) -> None:
        """Loaded config values (e.g. 270) must not be clobbered by defaults."""
        controls = RotateControls(rotate_facing=270, rotate_reverse=270)
        assert controls.rotate_facing == 270
        assert controls.rotate_reverse == 270
        assert controls._side1.side_cmbx.get_active_index() == "both"
        assert controls._side1.angle_cmbx.get_active_index() == 270

    def test_rotate_facing_property(self, rotate_controls: RotateControls) -> None:
        """Test rotate_facing property."""
        rotate_controls.rotate_facing = 90
        assert rotate_controls.rotate_facing == 90

        # Set same value, should return early (coverage check)
        rotate_controls.rotate_facing = 90

    def test_rotate_reverse_property(self, rotate_controls: RotateControls) -> None:
        """Test rotate_reverse property."""
        rotate_controls.rotate_reverse = 180
        assert rotate_controls.rotate_reverse == 180

        # Set same value
        rotate_controls.rotate_reverse = 180

    def test_can_duplex_property(self, rotate_controls: RotateControls) -> None:
        """Test can_duplex property."""
        rotate_controls.can_duplex = False
        assert rotate_controls.can_duplex is False
        assert not rotate_controls._side1.side_cmbx.get_visible()
        assert not rotate_controls._side2.side_cmbx.get_visible()

        rotate_controls.can_duplex = True
        assert rotate_controls.can_duplex is True
        assert rotate_controls._side1.side_cmbx.get_visible()
        assert rotate_controls._side2.side_cmbx.get_visible()

        # Set same value
        rotate_controls.can_duplex = True

    def test_toggled_rotate_callback(self, rotate_controls: RotateControls) -> None:
        """Test _toggled_rotate_callback."""
        # Initially disabled
        assert not rotate_controls._side2.get_sensitive()

        # Enable rotation
        rotate_controls._side1.cbutton.set_active(True)
        # Side 1 defaults to 'both', so side 2 should remain disabled
        # Default index is usually 0 ('both')
        rotate_controls._side1.side_cmbx.set_active(0)

        # Manually trigger callback if not triggered by set_active/set_active_index mock
        # But here we use real Gtk objects, so signals might fire if in main loop,
        # but unit tests often need manual triggering or ensuring main loop runs.
        # Let's call the handler directly to test logic.
        rotate_controls._toggled_rotate_callback(None)
        assert not rotate_controls._side2.get_sensitive()

        # Change to 'facing' (index 1)
        rotate_controls._side1.side_cmbx.set_active(1)
        rotate_controls._toggled_rotate_callback(None)
        assert rotate_controls._side2.get_sensitive()

        # Disable rotation again
        rotate_controls._side1.cbutton.set_active(False)
        rotate_controls._toggled_rotate_callback(None)
        assert not rotate_controls._side2.get_sensitive()

    def test_toggled_rotate_side_callback(
        self, rotate_controls: RotateControls
    ) -> None:
        """Test _toggled_rotate_side_callback."""
        # Enable rotation first
        rotate_controls._side1.cbutton.set_active(True)

        # Select 'both' (index 0)
        rotate_controls._side1.side_cmbx.set_active(0)
        rotate_controls._toggled_rotate_side_callback(rotate_controls._side1.side_cmbx)
        assert not rotate_controls._side2.get_sensitive()
        assert not rotate_controls._side2.cbutton.get_active()

        # Select 'facing' (index 1)
        rotate_controls._side1.side_cmbx.set_active(1)
        rotate_controls._toggled_rotate_side_callback(rotate_controls._side1.side_cmbx)
        assert rotate_controls._side2.get_sensitive()
        # Verify side2 combobox content logic (should exclude 'both' and 'facing')
        # It essentially sets it to remaining option, usually 'reverse'

        # Select 'reverse' (index 2)
        rotate_controls._side1.side_cmbx.set_active(2)
        rotate_controls._toggled_rotate_side_callback(rotate_controls._side1.side_cmbx)
        assert rotate_controls._side2.get_sensitive()

    def test_update_attributes(self, rotate_controls: RotateControls) -> None:
        """Test _update_attributes logic."""
        rotate_controls._side1.cbutton.set_active(True)
        rotate_controls._side1.angle_cmbx.set_active_index(90)
        rotate_controls._side1.side_cmbx.set_active_index("facing")
        assert rotate_controls.rotate_facing == 90
        assert rotate_controls.rotate_reverse == 0

        rotate_controls._side1.side_cmbx.set_active_index("reverse")
        assert rotate_controls.rotate_facing == 0
        assert rotate_controls.rotate_reverse == 90

        rotate_controls._side1.side_cmbx.set_active_index("both")
        assert rotate_controls.rotate_facing == 90
        assert rotate_controls.rotate_reverse == 90

        rotate_controls._side2.cbutton.set_active(True)
        rotate_controls._side2.angle_cmbx.set_active_index(180)
        rotate_controls._side2.side_cmbx.set_active_index("facing")
        assert rotate_controls.rotate_facing == 180
        assert rotate_controls.rotate_reverse == 90

    def test_update_attributes_side2_reverse(
        self, rotate_controls: RotateControls
    ) -> None:
        """Test more _update_attributes logic."""
        rotate_controls._side1.cbutton.set_active(True)
        rotate_controls._side2.cbutton.set_active(True)
        rotate_controls._side1.angle_cmbx.set_active_index(90)
        rotate_controls._side2.angle_cmbx.set_active_index(180)
        rotate_controls._side2.side_cmbx.set_active_index("reverse")
        rotate_controls._update_attributes(None)
        assert rotate_controls.rotate_facing == 90
        assert rotate_controls.rotate_reverse == 180

    def test_update_gui(self, rotate_controls: RotateControls) -> None:
        """Test _update_gui logic."""
        # Case 1: Both 90
        rotate_controls.rotate_facing = 90
        rotate_controls.rotate_reverse = 90
        assert rotate_controls._side1.cbutton.get_active()
        assert rotate_controls._side1.side_cmbx.get_active_index() == "both"
        assert rotate_controls._side1.angle_cmbx.get_active_index() == 90

        # Case 2: Facing 90, Reverse 0
        rotate_controls.rotate_facing = 90
        rotate_controls.rotate_reverse = 0
        assert rotate_controls._side1.side_cmbx.get_active_index() == "facing"
        assert not rotate_controls._side2.cbutton.get_active()

        # Case 3: Facing 90, Reverse 180
        rotate_controls.rotate_facing = 90
        rotate_controls.rotate_reverse = 180
        assert rotate_controls._side1.side_cmbx.get_active_index() == "facing"
        assert rotate_controls._side2.cbutton.get_active()
        assert rotate_controls._side2.side_cmbx.get_active_index() == "reverse"
        assert rotate_controls._side2.angle_cmbx.get_active_index() == 180

        # Case 4: Facing 0, Reverse 270
        rotate_controls.rotate_facing = 0
        rotate_controls.rotate_reverse = 270
        assert rotate_controls._side1.side_cmbx.get_active_index() == "reverse"
        assert rotate_controls._side1.angle_cmbx.get_active_index() == 270


class TestOCRControls:
    """Tests for OCRControls class."""

    def test_init_no_engines(self) -> None:
        """Test initialization with no engines."""
        controls = OCRControls(available_engines=[])
        assert not controls._active_button.get_active()
        assert not next(iter(controls.observe_children())).get_sensitive()

    def test_init_without_tesseract(self) -> None:
        """Test initialization with a non-tesseract engine only."""
        controls = OCRControls(
            available_engines=[["gocr", "GOCR", "desc"]], variables="a=b"
        )
        # The advanced options field is only built for tesseract, so the
        # raw variables value is read and written without a widget.
        assert controls.variables == "a=b"
        controls.variables = "c=d"
        assert controls.variables == "c=d"
        assert not hasattr(controls, "_variables_view")
        # Likewise the mode selectors are not built, so their raw values are
        # read and written without a widget.
        assert controls.psm == ""
        assert controls.engine_mode == "default"
        controls.psm = "7"
        controls.engine_mode = "lstm"
        assert controls.psm == "7"
        assert controls.engine_mode == "lstm"

    def test_init_with_tesseract(self) -> None:
        """Test initialization with tesseract."""
        controls = OCRControls(available_engines=[["tesseract", "Tesseract", "Desc"]])
        assert isinstance(controls, Gtk.Box)
        # Check if active button is present
        assert controls._active_button.get_label() == "OCR scanned pages"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_advanced_expander_with_tesseract(self) -> None:
        """The Tesseract controls expose their advanced expander."""
        controls = OCRControls(available_engines=[["tesseract", "Tesseract", "Desc"]])
        assert isinstance(controls.advanced_expander, Gtk.Expander)

    def test_advanced_expander_without_tesseract(self) -> None:
        """Controls for another engine have no advanced expander."""
        controls = OCRControls(available_engines=[["gocr", "GOCR", "desc"]])
        assert controls.advanced_expander is None

    def test_properties(self) -> None:
        """Test properties."""
        controls = OCRControls(available_engines=[["tesseract", "Tesseract", "Desc"]])

        # active
        controls.active = True
        assert controls._active_button.get_active()

        # threshold
        controls.threshold = True

        # threshold_value
        controls.threshold_value = 60
        assert controls.threshold_value == 60

        controls = OCRControls(available_engines=[["tesseract", "Tesseract", "Desc"]])
        assert controls.threshold_value == 20.0

        # engines + active
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]], active=True
        )
        assert controls._active_button.get_active()

    def test_callbacks(self) -> None:
        """Test callback methods."""
        controls = OCRControls(available_engines=[["tesseract", "Tesseract", "Desc"]])

        # on_toggled_active
        mock_hbox = MagicMock()
        controls.on_toggled_active(MagicMock(get_active=lambda: True), mock_hbox)
        assert controls.active
        mock_hbox.set_sensitive.assert_called_with(sensitive=True)

        # on_toggled_threshold
        mock_spin = MagicMock()
        controls.on_toggled_threshold(MagicMock(get_active=lambda: True), mock_spin)
        assert controls.threshold
        mock_spin.set_sensitive.assert_called_with(sensitive=True)

        # on_threshold_changed
        controls.on_threshold_changed(None, 75)
        assert controls.threshold_value == 75

        # on_language_changed
        mock_combo = MagicMock()
        mock_combo.get_active_index.return_value = "deu"
        controls.on_language_changed(mock_combo)
        assert controls.language == "deu"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_multiple_languages(self) -> None:
        """Test adding and removing additional languages."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu+eng",
            active=True,
        )
        assert controls.language == "deu+eng"
        assert controls._additional_checks["eng"].get_active()

        controls._additional_checks["fra"].set_active(True)
        assert controls.language == "deu+eng+fra"

        controls._additional_checks["eng"].set_active(False)
        assert controls.language == "deu+fra"

        controls._additional_checks["fra"].set_active(False)
        assert controls.language == "deu"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_additional_language_order(self) -> None:
        """Test that additional languages keep the selection order."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu",
            active=True,
        )
        controls._additional_checks["fra"].set_active(True)
        controls._additional_checks["eng"].set_active(True)
        assert controls.language == "deu+fra+eng"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_primary_change_removes_additional(self) -> None:
        """Test changing the primary language."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu+eng+fra",
            active=True,
        )
        controls._primary_cmbx.set_active_index("eng")
        assert controls.language == "eng+fra"
        assert not controls._additional_checks["deu"].get_active()

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_primary_not_offered_as_additional(self) -> None:
        """Test that the primary language is not in the additional list."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu+eng",
            active=True,
        )
        assert "deu" not in controls._additional_checks
        assert "eng" in controls._additional_checks
        controls._additional_checks["eng"].set_active(True)
        assert controls.language == "deu+eng"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_language_setter_reloads_ui(self) -> None:
        """Test that assigning language after construction reloads the combo."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        controls.language = "deu"
        assert controls._primary_cmbx.get_active_index() == "deu"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_primary_change_to_non_additional(self) -> None:
        """Test changing the primary to a language not in the additional list."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu+eng",
            active=True,
        )
        controls._primary_cmbx.set_active_index("fra")
        assert controls.language == "fra+eng"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_missing_additional_language(self) -> None:
        """Test that a stored additional language no longer installed is kept."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng+zzz",
            active=True,
        )
        assert "zzz" in controls._additional_checks
        assert "not installed" in controls._additional_checks["zzz"].get_label()
        assert controls.language == "eng+zzz"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_additional_toggled_edges(self) -> None:
        """Test the additional-language toggle edge branches."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        # Toggling the primary on does not add it as additional.
        controls._on_additional_language_toggled(
            MagicMock(get_active=lambda: True), "eng"
        )
        assert controls.language == "eng"
        # Untoggling a code that is not in the additional list is a no-op.
        controls._on_additional_language_toggled(
            MagicMock(get_active=lambda: False), "fra"
        )
        assert controls.language == "eng"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_additional_toggled_while_syncing(self) -> None:
        """Test that toggles are ignored while the UI is being rebuilt."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        controls._syncing = True
        controls._on_additional_language_toggled(
            MagicMock(get_active=lambda: True), "fra"
        )
        assert controls.language == "eng"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_missing_language(self, mocker: pytest.MockerFixture) -> None:
        """Test that a stored language that is no longer installed is kept."""
        mocker.patch(
            "scantpaper.postprocess_controls.get_tesseract_codes",
            return_value=["eng"],
        )
        mocker.patch(
            "scantpaper.postprocess_controls.languages",
            return_value={"eng": "English"},
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu+eng",
            active=True,
        )
        assert controls.language == "deu+eng"
        assert controls._primary_cmbx.get_active_index() == "deu"
        assert "not installed" in controls._primary_cmbx.get_active_text()
        assert controls._additional_checks["eng"].get_active()
        error = controls.validation_error
        assert error is not None
        assert "deu" in error

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_variables(self) -> None:
        """Test the advanced options field and its sensitivity."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            variables="user_words_file=/tmp/words.txt",
            active=False,
        )
        assert controls.variables == "user_words_file=/tmp/words.txt"
        assert not controls._options_box.get_sensitive()

        controls.active = True
        assert controls._options_box.get_sensitive()

        controls.variables = "tessedit_char_whitelist=0123"
        buffer = controls._variables_view.get_buffer()
        text = buffer.get_text(
            buffer.get_start_iter(), buffer.get_end_iter(), include_hidden_chars=True
        )
        assert text == "tessedit_char_whitelist=0123"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_advanced_options_wording(self) -> None:
        """Test the field describes engine parameters, not command-line options."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        assert "engine parameters" in controls._advanced_expander.get_label()
        hint = controls._advanced_hint.get_label()
        assert "name=value" in hint
        assert "--user-words" in hint

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_advanced_options_releases_tab(self) -> None:
        """The advanced parameters field lets Tab move focus out."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        assert not controls._variables_view.get_accepts_tab()

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_available_parameters_button_only_for_tesseract(self) -> None:
        """The parameter browser is offered for Tesseract only."""
        controls = OCRControls(available_engines=[["tesseract", "Tesseract", "Desc"]])
        assert controls._browse_button.get_label() == "_Available parameters"
        assert controls._browse_button.get_use_underline() is True

        other = OCRControls(available_engines=[["gocr", "GOCR", "desc"]])
        assert not hasattr(other, "_browse_button")

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_browse_parameters_inserts_the_selected_name(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """Choosing a row in the browser writes its name into the field."""
        parameters = (
            TesseractParameter("user_defined_dpi", "70", "User defined image DPI"),
        )
        mocker.patch(
            "scantpaper.postprocess_controls.get_tesseract_parameters",
            return_value=parameters,
        )
        dialog = MagicMock()
        dialog.selected_name = "user_defined_dpi"
        dialog_class = mocker.patch(
            "scantpaper.postprocess_controls.TesseractParametersDialog",
            return_value=dialog,
        )
        mocker.patch(
            "scantpaper.postprocess_controls.run_dialog",
            return_value=Gtk.ResponseType.OK,
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )

        controls._browse_parameters()

        dialog_class.assert_called_once_with(
            parameters=parameters,
            managed=MANAGED_VARIABLES,
            transient_for=controls.get_root(),
        )
        dialog.destroy.assert_called_once()
        assert controls.variables == "user_defined_dpi="

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_browse_parameters_close_writes_nothing(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """Closing the browser leaves the field untouched."""
        dialog = MagicMock()
        dialog.selected_name = None
        mocker.patch(
            "scantpaper.postprocess_controls.TesseractParametersDialog",
            return_value=dialog,
        )
        mocker.patch(
            "scantpaper.postprocess_controls.run_dialog",
            return_value=Gtk.ResponseType.CLOSE,
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            variables="user_words_file=/tmp/words.txt",
            active=True,
        )

        controls._browse_parameters()

        dialog.destroy.assert_called_once()
        assert controls.variables == "user_words_file=/tmp/words.txt"

    def test_browse_parameters_ok_without_a_name_writes_nothing(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """An OK response with no selected name leaves the field untouched."""
        dialog = MagicMock()
        dialog.selected_name = None
        mocker.patch(
            "scantpaper.postprocess_controls.TesseractParametersDialog",
            return_value=dialog,
        )
        mocker.patch(
            "scantpaper.postprocess_controls.run_dialog",
            return_value=Gtk.ResponseType.OK,
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            variables="user_words_file=/tmp/words.txt",
            active=True,
        )

        controls._browse_parameters()

        dialog.destroy.assert_called_once()
        assert controls.variables == "user_words_file=/tmp/words.txt"

    def test_browse_parameters_reuses_the_cached_parse(
        self, mocker: pytest.MockerFixture
    ) -> None:
        """Opening the browser after validation does not shell out again."""
        get_tesseract_parameters.cache_clear()
        mocker.patch(
            "scantpaper.postprocess_controls.resolve_tessdata_dir",
            return_value=("/usr/share/tesseract-ocr/5/tessdata/", None),
        )
        mocker.patch(
            "scantpaper.postprocess_controls.get_tesseract_codes",
            return_value=["eng"],
        )
        mocker.patch(
            "scantpaper.postprocess_controls.languages",
            return_value={"eng": "English"},
        )
        exec_mock = mocker.patch("scantpaper.tesseract.exec_command")
        exec_mock.return_value = Proc(
            0,
            "Tesseract parameters:\nuser_words_file\tSTRING\tUser words file\n",
            "",
        )
        mocker.patch(
            "scantpaper.postprocess_controls.run_dialog",
            return_value=Gtk.ResponseType.CLOSE,
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        assert controls.validation_error is None

        controls._browse_parameters()

        parameter_calls = [
            call
            for call in exec_mock.call_args_list
            if call.args[0] == ["tesseract", "--print-parameters"]
        ]
        assert len(parameter_calls) == 1
        get_tesseract_parameters.cache_clear()

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_insert_variable_into_an_empty_field(self) -> None:
        """Inserting into an empty field writes the name and leaves the value."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )

        controls.insert_variable("user_defined_dpi")

        assert controls.variables == "user_defined_dpi="
        buffer = controls._variables_view.get_buffer()
        cursor = buffer.get_iter_at_mark(buffer.get_insert())
        assert cursor.get_offset() == len("user_defined_dpi=")

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_insert_variable_starts_a_new_line(self) -> None:
        """Text before the cursor without a trailing newline gets one."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            variables="user_words_file=/tmp/words.txt",
            active=True,
        )
        buffer = controls._variables_view.get_buffer()
        buffer.place_cursor(buffer.get_end_iter())

        controls.insert_variable("user_defined_dpi")

        assert controls.variables == (
            "user_words_file=/tmp/words.txt\nuser_defined_dpi="
        )

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_insert_variable_after_a_newline(self) -> None:
        """An entry after a trailing newline needs no extra one."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            variables="user_words_file=/tmp/words.txt\n",
            active=True,
        )
        buffer = controls._variables_view.get_buffer()
        buffer.place_cursor(buffer.get_end_iter())

        controls.insert_variable("user_defined_dpi")

        assert controls.variables == (
            "user_words_file=/tmp/words.txt\nuser_defined_dpi="
        )

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_page_segmentation_mode(self) -> None:
        """Test the page segmentation mode combo and its fallback."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        assert controls.psm == ""

        controls._psm_cmbx.set_active_index("7")
        assert controls.psm == "7"

        controls.psm = 999
        assert controls.psm == ""

        stored = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            psm="6",
            active=True,
        )
        assert stored.psm == "6"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_engine_mode(self) -> None:
        """Test the OCR engine mode combo, selection and reload."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        assert controls.engine_mode == "default"

        controls._engine_mode_cmbx.set_active_index("lstm")
        assert controls.engine_mode == "lstm"

        reloaded = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            engine_mode=controls.engine_mode,
            active=True,
        )
        assert reloaded.engine_mode == "lstm"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_unknown_engine_mode_falls_back(self) -> None:
        """Test an unrecognised stored engine mode falls back to the default."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            engine_mode="bogus",
            active=True,
        )
        assert controls.engine_mode == "default"

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_validation_error(
        self, mocker: pytest.MockerFixture, tmp_path: pathlib.Path
    ) -> None:
        """Test OCR option validation."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )
        assert controls.validation_error is None

        words = tmp_path / "words.txt"
        words.write_text("fox\n")
        controls.variables = f"user_words_file={words}"
        assert controls.validation_error is None

        controls.variables = "user_words_file=/nonexistent/words.txt"
        error = controls.validation_error
        assert error is not None
        assert "user_words_file" in error
        assert "/nonexistent/words.txt" in error

        controls.variables = "--user-words /tmp/words.txt"
        error = controls.validation_error
        assert error is not None
        assert "--user-words" in error
        assert "user_words_file" in error

        controls.variables = "--psm 6"
        error = controls.validation_error
        assert error is not None
        assert "command-line" in error

        controls.variables = "bad"
        error = controls.validation_error
        assert error is not None
        assert "line 1" in error

        controls.variables = "unknown_variable=x"
        error = controls.validation_error
        assert error is not None
        assert "unknown_variable" in error

        controls.variables = "unknown_variable=x\nother_unknown=y"
        error = controls.validation_error
        assert error is not None
        assert "unknown_variable" in error
        assert "other_unknown" in error

        mocker.patch(
            "scantpaper.postprocess_controls.get_tesseract_codes",
            return_value=["eng"],
        )
        mocker.patch(
            "scantpaper.postprocess_controls.languages",
            return_value={"eng": "English"},
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="deu+eng",
            active=True,
        )
        error = controls.validation_error
        assert error is not None
        assert "deu" in error

        mocker.patch(
            "scantpaper.postprocess_controls.get_tesseract_codes",
            return_value=[],
        )
        mocker.patch(
            "scantpaper.postprocess_controls.languages",
            return_value={},
        )
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language=None,
            active=True,
        )
        assert controls.language is None
        error = controls.validation_error
        assert error is not None
        assert "No OCR language selected" in error

    @pytest.mark.usefixtures("mock_ocr_setup")
    def test_validation_error_managed_variables(self) -> None:
        """The variables owned by a dedicated control are rejected."""
        controls = OCRControls(
            available_engines=[["tesseract", "Tesseract", "Desc"]],
            language="eng",
            active=True,
        )

        controls.variables = "tessedit_pageseg_mode=6"
        error = controls.validation_error
        assert error is not None
        assert "tessedit_pageseg_mode" in error
        assert "Page segmentation mode" in error

        controls.variables = "tessedit_ocr_engine_mode=1"
        error = controls.validation_error
        assert error is not None
        assert "tessedit_ocr_engine_mode" in error
        assert "OCR engine mode" in error


@pytest.mark.usefixtures("mock_ocr_setup")
def test_engine_property() -> None:
    """Test engine property."""
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]], engine="tesseract"
    )
    assert controls.get_property("engine") == "tesseract"


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_row() -> None:
    """The tessdata directory row shows the stored value and a placeholder."""
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        tessdata_dir="/models/tessdata_best",
        active=True,
    )
    assert controls.tessdata_dir == "/models/tessdata_best"
    assert controls._tessdata_entry.get_text() == "/models/tessdata_best"
    assert "Default" in (controls._tessdata_entry.get_placeholder_text() or "")


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_used_for_language_list(
    mocker: pytest.MockerFixture,
) -> None:
    """The resolved directory is used to list languages."""
    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/models/tessdata_best/", None),
    )
    codes = mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        return_value=["eng"],
    )
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        tessdata_dir="/models/tessdata_best",
        active=True,
    )
    assert controls.validation_error is None
    codes.assert_called_once_with("/models/tessdata_best/")


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_error_blocks(mocker: pytest.MockerFixture) -> None:
    """A directory error is reported and no language discovery runs."""
    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=(None, "not a tessdata directory"),
    )
    codes = mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        return_value=["eng"],
    )
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        tessdata_dir="/models/empty",
        active=True,
    )
    codes.assert_not_called()
    assert controls.validation_error == "not a tessdata directory"


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_change_rebuilds_languages(
    mocker: pytest.MockerFixture,
) -> None:
    """Changing the directory rebuilds the list and preserves the selection."""
    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/models/system/", None),
    )
    mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        return_value=["eng", "deu"],
    )
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="deu",
        active=True,
    )
    assert controls.language == "deu"

    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/models/best/", None),
    )
    codes = mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        return_value=["fra"],
    )
    controls._tessdata_entry.set_text("/models/best")
    controls.on_tessdata_dir_changed()

    codes.assert_called_once_with("/models/best/")
    assert controls.tessdata_dir == "/models/best"
    assert controls.language == "deu"
    assert "not installed" in controls._primary_cmbx.get_active_text()


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_reset_to_default(mocker: pytest.MockerFixture) -> None:
    """The Default button clears the entry and uses the system directory."""
    resolve = mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/models/best/", None),
    )
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        tessdata_dir="/models/best",
        active=True,
    )
    resolve.return_value = ("/usr/share/tesseract-ocr/5/tessdata/", None)
    codes = mocker.patch(
        "scantpaper.postprocess_controls.get_tesseract_codes",
        return_value=["eng"],
    )
    controls._reset_tessdata_dir(MagicMock())

    assert controls.tessdata_dir == ""
    codes.assert_called_once_with("/usr/share/tesseract-ocr/5/tessdata/")


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_setter_updates_entry() -> None:
    """Setting tessdata_dir updates the entry and clears it with None."""
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        active=True,
    )
    controls.tessdata_dir = "/models/best"
    assert controls.tessdata_dir == "/models/best"
    assert controls._tessdata_entry.get_text() == "/models/best"

    controls.tessdata_dir = None
    assert controls.tessdata_dir == ""
    assert controls._tessdata_entry.get_text() == ""


@pytest.mark.usefixtures("mock_ocr_setup")
def test_choose_tessdata_dir_ok(mocker: pytest.MockerFixture) -> None:
    """Browsing for a directory updates the entry and reloads languages."""
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        tessdata_dir="/models/best",
        active=True,
    )
    mock_dialog = mocker.Mock()
    mocker.patch(
        "scantpaper.postprocess_controls.Gtk.FileChooserDialog",
        return_value=mock_dialog,
    )
    mocker.patch(
        "scantpaper.postprocess_controls.run_dialog",
        return_value=Gtk.ResponseType.OK,
    )
    mocker.patch(
        "scantpaper.postprocess_controls.chooser_path",
        return_value="/models/best2",
    )
    resolve = mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=("/models/best2/", None),
    )
    controls._choose_tessdata_dir(MagicMock())

    mock_dialog.set_current_folder.assert_called_once()
    mock_dialog.destroy.assert_called_once()
    resolve.assert_called_once_with("/models/best2")
    assert controls.tessdata_dir == "/models/best2"


@pytest.mark.usefixtures("mock_ocr_setup")
def test_choose_tessdata_dir_cancel(mocker: pytest.MockerFixture) -> None:
    """Cancelling the chooser leaves the directory unchanged."""
    mocker.patch(
        "scantpaper.postprocess_controls.resolve_tessdata_dir",
        return_value=(None, None),
    )
    controls = OCRControls(
        available_engines=[["tesseract", "Tesseract", "Desc"]],
        language="eng",
        active=True,
    )
    mock_dialog = mocker.Mock()
    mocker.patch(
        "scantpaper.postprocess_controls.Gtk.FileChooserDialog",
        return_value=mock_dialog,
    )
    mocker.patch(
        "scantpaper.postprocess_controls.run_dialog",
        return_value=Gtk.ResponseType.CANCEL,
    )
    chooser_path = mocker.patch("scantpaper.postprocess_controls.chooser_path")
    controls._choose_tessdata_dir(MagicMock())

    mock_dialog.set_current_folder.assert_not_called()
    mock_dialog.destroy.assert_called_once()
    chooser_path.assert_not_called()
    assert controls.tessdata_dir == ""


@pytest.mark.usefixtures("mock_ocr_setup")
def test_tessdata_dir_without_tesseract() -> None:
    """The tessdata directory works without a language control."""
    controls = OCRControls(
        available_engines=[],
        language=None,
        active=False,
        tessdata_dir="/models/best",
    )
    assert controls.tessdata_dir == "/models/best"
    controls.tessdata_dir = "/models/best2"
    assert controls.tessdata_dir == "/models/best2"
