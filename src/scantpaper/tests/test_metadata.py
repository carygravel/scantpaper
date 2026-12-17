"""Tests for deterministic metadata suggestions from OCR text layers."""

from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from scantpaper import metadata
from scantpaper.metadata import PageText, suggest_metadata

if TYPE_CHECKING:
    from pytest_mock import MockerFixture

WIDTH = 600
HEIGHT = 800


def _line(
    text: str,
    *,
    y: int = 20,
    size: int | None = 20,
    confidence: int | None = 95,
    kind: str = "line",
    x1: int = 40,
    x2: int = 560,
) -> list[dict[str, object]]:
    line_height = size if size is not None else 12
    words: list[dict[str, object]] = []
    x = x1
    for word in text.split():
        width = max(8, len(word) * (size or 12) // 2)
        word_box: dict[str, object] = {
            "type": "word",
            "depth": 2,
            "bbox": [x, y, min(x + width, x2), y + line_height],
            "text": word,
        }
        if size is not None:
            word_box["x_size"] = size
        if confidence is not None:
            word_box["confidence"] = confidence
        words.append(word_box)
        x += width + 5
    return [
        {
            "type": kind,
            "depth": 1,
            "bbox": [x1, y, max(x2, x), y + line_height],
        },
        *words,
    ]


def _layer(
    *lines: list[dict[str, object]],
    page_text: str | None = None,
    width: int = WIDTH,
    height: int = HEIGHT,
) -> str:
    page: dict[str, object] = {
        "type": "page",
        "depth": 0,
        "bbox": [0, 0, width, height],
    }
    if page_text is not None:
        page["text"] = page_text
    boxes: list[object] = [page]
    for line in lines:
        boxes.extend(line)
    return json.dumps(boxes)


def _suggest(
    *text_layers: str | None,
    language: str | None = "eng",
    suggestions: dict[str, list[str]] | None = None,
) -> metadata.MetadataSuggestions:
    pages = [
        PageText(layer, is_first=index == 0, is_last=index == len(text_layers) - 1)
        for index, layer in enumerate(text_layers)
    ]
    return suggest_metadata(pages, language=language, suggestions=suggestions)


@pytest.mark.parametrize("layer", [None, "", "   ", "[]", "{}", "null"])
def test_empty_text_layers_return_no_suggestions(layer: str | None) -> None:
    """Missing, blank, empty and non-list layers have no OCR text."""
    result = _suggest(layer)
    assert result == metadata.MetadataSuggestions()
    assert result.has_ocr_text is False


def test_plain_text_layer_is_used_as_fallback() -> None:
    """A layer that is not JSON is treated as plain text."""
    result = _suggest("Annual Report\nSome text here")
    assert result.title == "Annual Report"
    assert result.subject == "Some text here"
    assert result.author is None


def test_page_text_without_words_is_used_as_fallback() -> None:
    """A page box carrying text and no words still yields a title."""
    result = _suggest(_layer(page_text="Annual Report\nSome text here"))
    assert result.title == "Annual Report"
    assert result.has_ocr_text is True


def test_larger_top_line_becomes_the_title() -> None:
    """The larger line near the top outranks smaller body text."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("A body paragraph with ordinary text", y=120, size=10),
    )
    assert _suggest(layer).title == "Annual Report"


def test_wrapped_title_lines_are_joined() -> None:
    """Adjacent lines of matching size near the top are joined."""
    layer = _layer(
        _line("A very long annual", y=20, size=28),
        _line("financial report", y=55, size=28),
        _line("A body paragraph with ordinary text", y=130, size=10),
    )
    assert _suggest(layer).title == "A very long annual financial report"


def test_running_header_is_not_the_title() -> None:
    """Text repeated on every page is excluded as a running header."""
    first = _layer(
        _line("Company Confidential", y=5, size=10, kind="header"),
        _line("Annual Report", y=50, size=28),
        _line("Body text", y=130, size=10),
    )
    second = _layer(
        _line("Company Confidential", y=5, size=10, kind="header"),
        _line("More body text", y=50, size=10),
    )
    assert _suggest(first, second).title == "Annual Report"


def test_text_only_layer_still_yields_a_title() -> None:
    """A layer without font metrics falls back to the first short top line."""
    layer = _layer(
        _line("Annual Report", y=10, size=None),
        _line("A body paragraph", y=60, size=None),
    )
    assert _suggest(layer).title == "Annual Report"


def test_title_has_no_candidate_when_every_line_is_excluded() -> None:
    """Page numbers, dates, addresses and URLs are never titles."""
    layer = _layer(
        _line("Page 1 of 4", y=10, size=None),
        _line("2024-03-31", y=30, size=None),
        _line("12 Example Street", y=50, size=None),
        _line("https://example.com", y=70, size=None),
    )
    assert _suggest(layer).title is None


def test_stored_title_spelling_is_preferred() -> None:
    """A close stored title keeps the spelling from the suggestion list."""
    layer = _layer(_line("Annua1 Report 2024", y=20, size=30))
    result = _suggest(
        layer,
        suggestions={"title-suggestions": ["Annual Report 2024"]},
    )
    assert result.title == "Annual Report 2024"


@pytest.mark.parametrize(
    "ocr",
    ["By jane doe", "By J4ne Doe"],
)
def test_stored_author_matches_spelling_and_ocr_damage(ocr: str) -> None:
    """Stored authors match exact text and tolerate one damaged character."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line(ocr, y=80, size=12),
    )
    result = _suggest(
        layer,
        suggestions={"author-suggestions": ["Jane Doe"]},
    )
    assert result.author == "Jane Doe"


def test_byline_fallback_names_the_author() -> None:
    """Without stored authors, an explicit byline supplies the name."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("By Jane Doe", y=80, size=12),
    )
    assert _suggest(layer).author == "Jane Doe"


def test_copyright_fallback_names_the_author() -> None:
    """A copyright line supplies the author when no byline exists."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Copyright 2024 by Jane Doe", y=80, size=12),
    )
    assert _suggest(layer).author == "Jane Doe"


def test_signature_fallback_names_the_author() -> None:
    """A closing phrase on the last page is followed by the author name."""
    first = _layer(_line("Annual Report", y=20, size=30))
    second = _layer(
        _line("Sincerely,", y=600, size=12),
        _line("John Smith", y=640, size=12),
    )
    assert _suggest(first, second).author == "John Smith"


def test_title_adjacent_name_is_an_author() -> None:
    """A short name-shaped line below the title is used when nothing else is."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Jane Doe", y=80, size=12),
    )
    assert _suggest(layer).author == "Jane Doe"


def test_author_does_not_repeat_the_title() -> None:
    """A byline identical to the chosen title is not repeated as author."""
    layer = _layer(
        _line("Jane Doe", y=20, size=30),
        _line("By Jane Doe", y=80, size=12),
    )
    result = _suggest(layer)
    assert result.title == "Jane Doe"
    assert result.author is None


def test_explicit_subject_line() -> None:
    """An explicit subject label supplies the subject."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Subject: Annual Budget", y=80, size=12),
    )
    assert _suggest(layer).subject == "Annual Budget"


def test_document_type_heading_subject() -> None:
    """A document-type heading supplies the subject when no label exists."""
    layer = _layer(
        _line("Acme Corp", y=20, size=30),
        _line("Invoice", y=80, size=20),
    )
    result = _suggest(layer)
    assert result.title == "Acme Corp"
    assert result.subject == "Invoice"


def test_subtitle_below_title_is_subject() -> None:
    """A subtitle directly below the title becomes the subject."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Quarterly results", y=70, size=18),
        _line("A body paragraph", y=120, size=10),
    )
    result = _suggest(layer)
    assert result.title == "Annual Report"
    assert result.subject == "Quarterly results"


def test_duplicate_explicit_subject_is_dropped() -> None:
    """An explicit subject equal to the title does not become the subject."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Subject: Annual Report", y=80, size=12),
    )
    assert _suggest(layer).subject is None


def test_keywords_rank_repeated_terms_and_drop_common_words() -> None:
    """Repeated topic words become keywords and function words do not."""
    layer = _layer(
        _line("Invoice payment invoice payment", y=20, size=12),
        _line("The invoice payment is due and the payment", y=60, size=10),
    )
    result = _suggest(layer)
    assert result.keywords is not None
    terms = result.keywords.casefold().split(", ")
    assert "invoice" in terms
    assert "payment" in terms
    assert "the" not in terms
    assert "and" not in terms


def test_keywords_skip_stopwords_only_for_supported_languages() -> None:
    """An unsupported language keeps all long enough terms."""
    layer = _layer(_line("this this invoice invoice", y=20, size=12))
    supported = _suggest(layer, language="eng").keywords
    unsupported = _suggest(layer, language="xxx").keywords
    assert supported is not None
    assert unsupported is not None
    assert "this" not in supported.casefold()
    assert "this" in unsupported.casefold()


def test_keywords_use_stored_display_and_penalise_structure_words() -> None:
    """Stored spelling is used and a page-structure word is not a keyword."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Subject: Finance", y=55, size=12),
        _line("invoice invoice page page", y=90, size=12),
    )
    result = _suggest(
        layer,
        suggestions={"keywords-suggestions": ["Invoice, Payment"]},
    )
    assert result.keywords is not None
    terms = result.keywords.split(", ")
    assert "Invoice" in terms
    assert "page" not in result.keywords.casefold()


def test_keywords_return_none_when_no_term_qualifies() -> None:
    """Short function words alone produce no keyword candidate."""
    layer = _layer(_line("the and of a", y=20, size=12))
    assert _suggest(layer).keywords is None


def test_labelled_localized_date() -> None:
    """A German labelled date is parsed with the German OCR language."""
    layer = _layer(_line("Datum: 31. März 2024", y=20, size=12))
    assert _suggest(layer, language="deu").date == dt.date(2024, 3, 31)


def test_relative_date_is_ignored() -> None:
    """Relative expressions do not produce a date candidate."""
    layer = _layer(_line("Tomorrow", y=20, size=12))
    assert _suggest(layer).date is None


def test_implausible_year_is_ignored() -> None:
    """A year outside the plausible range is not used."""
    layer = _layer(_line("Date: 3999-01-01", y=20, size=12))
    assert _suggest(layer).date is None


def test_labelled_date_outranks_due_date() -> None:
    """A document date is preferred to a due date."""
    layer = _layer(
        _line("Date: 2024-03-31", y=20, size=12),
        _line("Due date: 2024-04-15", y=50, size=12),
    )
    assert _suggest(layer).date == dt.date(2024, 3, 31)


def test_signature_area_date_on_last_page() -> None:
    """The last page's signature area supplies a date when page one has none."""
    first = _layer(_line("Annual Report", y=20, size=30))
    second = _layer(_line("Date: 2024-03-31", y=700, size=12))
    assert _suggest(first, second).date == dt.date(2024, 3, 31)


def test_iso639_part2b_language_code_is_supported() -> None:
    """The bibliographic three-letter code maps to the same language."""
    layer = _layer(_line("Datum: 31. März 2024", y=20, size=12))
    assert _suggest(layer, language="ger").date == dt.date(2024, 3, 31)


def test_unknown_language_falls_back_to_english_parsing() -> None:
    """An unmapped OCR language still parses a plain English date."""
    layer = _layer(_line("Date: 15 April 2024", y=20, size=12))
    assert _suggest(layer, language="xxx").date == dt.date(2024, 4, 15)


def test_missing_dateparser_keeps_other_fields(
    mocker: MockerFixture,
) -> None:
    """An absent dateparser only disables date extraction."""

    def missing(name: str) -> object:
        raise ImportError(name)

    mocker.patch.object(metadata.importlib, "import_module", side_effect=missing)
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Date: 2024-03-31", y=80, size=12),
    )
    result = _suggest(layer)
    assert result.title == "Annual Report"
    assert result.date is None


def test_search_dates_without_callable_returns_nothing(
    mocker: MockerFixture,
) -> None:
    """A module without search_dates yields no dates."""
    mocker.patch.object(
        metadata.importlib, "import_module", return_value=SimpleNamespace()
    )
    assert metadata._extract_dates("2024-03-31", ["en"]) == []


def test_search_dates_falls_back_to_english(mocker: MockerFixture) -> None:
    """An unsupported language retries the search in English."""
    search = mocker.Mock(
        side_effect=[
            ValueError("unsupported"),
            [("15 April 2024", dt.datetime(2024, 4, 15, tzinfo=dt.timezone.utc))],
        ]
    )
    mocker.patch.object(
        metadata.importlib,
        "import_module",
        return_value=SimpleNamespace(search_dates=search),
    )
    assert metadata._extract_dates("15 April 2024", ["xx"]) == [dt.date(2024, 4, 15)]


def test_search_dates_english_failure_returns_nothing(
    mocker: MockerFixture,
) -> None:
    """English is not retried when it was already the requested language."""
    search = mocker.Mock(side_effect=ValueError("bad"))
    mocker.patch.object(
        metadata.importlib,
        "import_module",
        return_value=SimpleNamespace(search_dates=search),
    )
    assert metadata._extract_dates("2024-03-31", ["en"]) == []


def test_search_dates_second_failure_returns_nothing(
    mocker: MockerFixture,
) -> None:
    """A failing English retry yields no dates."""
    search = mocker.Mock(side_effect=ValueError("bad"))
    mocker.patch.object(
        metadata.importlib,
        "import_module",
        return_value=SimpleNamespace(search_dates=search),
    )
    assert metadata._extract_dates("2024-03-31", ["de"]) == []


def test_search_dates_empty_result_returns_nothing(
    mocker: MockerFixture,
) -> None:
    """A parser that finds nothing yields no dates."""
    search = mocker.Mock(return_value=None)
    mocker.patch.object(
        metadata.importlib,
        "import_module",
        return_value=SimpleNamespace(search_dates=search),
    )
    assert metadata._extract_dates("nothing", ["en"]) == []


def test_relative_result_from_parser_is_rejected(
    mocker: MockerFixture,
) -> None:
    """A parser result matching a relative expression is discarded."""
    mocker.patch.object(
        metadata,
        "_search_dates",
        return_value=[("tomorrow", dt.datetime(2024, 3, 31, tzinfo=dt.timezone.utc))],
    )
    assert metadata._extract_dates("tomorrow", ["en"]) == []


def test_word_boxes_without_lines_are_grouped() -> None:
    """Bare word boxes are grouped into rows for the title fallback."""
    boxes = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 600, 800]},
        {"type": "word", "depth": 1, "bbox": [40, 20, 120, 50], "text": "Annual"},
        {"type": "word", "depth": 1, "bbox": [130, 20, 260, 50], "text": "Report"},
        {"type": "word", "depth": 1, "bbox": [40, 100, 150, 120], "text": "Body"},
    ]
    assert _suggest(json.dumps(boxes)).title == "Annual Report"


def test_nested_contents_are_walked() -> None:
    """A nested hOCR-style tree is accepted as well as the flat form."""
    boxes = [
        {
            "type": "page",
            "bbox": [0, 0, 600, 800],
            "contents": [
                {
                    "type": "line",
                    "bbox": [40, 20, 560, 50],
                    "contents": [
                        {
                            "type": "word",
                            "bbox": [40, 20, 120, 50],
                            "text": "Annual",
                            "x_size": 30,
                        },
                        {
                            "type": "word",
                            "bbox": [130, 20, 260, 50],
                            "text": "Report",
                            "x_size": 30,
                        },
                    ],
                }
            ],
        }
    ]
    assert _suggest(json.dumps(boxes)).title == "Annual Report"


def test_missing_word_bbox_is_ignored() -> None:
    """A word without a bounding box cannot form a line."""
    boxes = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 600, 800]},
        {"type": "word", "depth": 1, "text": "orphan"},
    ]
    result = _suggest(json.dumps(boxes))
    assert result.has_ocr_text is False


def test_line_without_bbox_uses_word_bboxes() -> None:
    """A line box without its own bbox uses the union of its words."""
    boxes = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 600, 800]},
        {"type": "line", "depth": 1},
        {
            "type": "word",
            "depth": 2,
            "bbox": [40, 20, 260, 50],
            "text": "Annual",
        },
        {
            "type": "word",
            "depth": 2,
            "bbox": [270, 20, 400, 50],
            "text": "Report",
        },
    ]
    assert _suggest(json.dumps(boxes)).title == "Annual Report"


def test_empty_line_box_is_ignored() -> None:
    """A line with neither text nor words does not create a line."""
    boxes = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 600, 800]},
        {"type": "line", "depth": 1, "bbox": [40, 20, 260, 50]},
    ]
    assert _suggest(json.dumps(boxes)).has_ocr_text is False


def test_line_confidence_is_averaged_from_words() -> None:
    """A line without its own confidence uses its words' average."""
    line = _line("Annual Report", y=20, size=30, confidence=None)
    for box in line:
        if box["type"] == "word":
            box["confidence"] = 95
    layout = metadata._parse_layout(_layer(line), 0)
    assert layout.lines[0].confidence == 95.0


def test_page_without_page_box_uses_word_positions() -> None:
    """A layer without a page box still exposes its text."""
    boxes = [
        {"type": "word", "depth": 0, "bbox": [40, 20, 120, 50], "text": "Annual"},
        {"type": "word", "depth": 0, "bbox": [130, 20, 260, 50], "text": "Report"},
    ]
    result = _suggest(json.dumps(boxes))
    assert result.has_ocr_text is True
    assert result.title == "Annual Report"


def test_iso639_codes_cover_short_empty_and_fallback(
    mocker: MockerFixture,
) -> None:
    """Language resolution handles short codes, blanks and the locale."""
    mocker.patch.object(metadata.locale, "getlocale", return_value=("en_US", "UTF-8"))
    assert metadata._iso639_codes("de+") == ["de"]
    assert metadata._iso639_codes("") == ["en"]
    assert metadata._iso639_codes("xxx", fallback=False) == []


def test_stopwords_exist_for_each_supported_language() -> None:
    """Every bundled stopword table is reachable by its ISO code."""
    for language in ("en", "de", "fr", "es", "it", "pt", "nl", "deu"):
        assert metadata._stopwords(language)


def test_store_keyword_display_keeps_first_spelling() -> None:
    """Repeated stored keyword terms keep the first display spelling."""
    display = metadata._stored_keyword_display(["Invoice, Invoice", "Payment"])
    assert display == {"invoice": "Invoice", "payment": "Payment"}


def test_line_confidence_from_line_node() -> None:
    """A line confidence is used directly when the line carries one."""
    boxes = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 600, 800]},
        {
            "type": "line",
            "depth": 1,
            "bbox": [40, 20, 560, 50],
            "confidence": 80,
            "x_size": 30,
            "text": "Annual Report",
        },
    ]
    layout = metadata._parse_layout(json.dumps(boxes), 0)
    assert layout.lines[0].confidence == 80.0
    assert layout.lines[0].x_size == 30.0


def test_blank_plain_text_lines_are_skipped() -> None:
    """Blank lines in a plain-text fallback do not become lines."""
    result = _suggest("Annual Report\n\nSome text here")
    assert result.title == "Annual Report"


def test_stored_match_edge_cases() -> None:
    """Empty inputs are ignored and exact matches keep the stored text."""
    assert metadata._stored_match("", ["Annual"]) is None
    assert metadata._stored_match("Annual", [""]) is None
    assert metadata._stored_match("Annual Report", ["Annual Report"]) == (
        "Annual Report"
    )


def test_unique_header_can_be_title() -> None:
    """A single-page header is not a running header and still scores."""
    layer = _layer(_line("Annual Report", y=20, size=30, kind="header"))
    assert _suggest(layer).title == "Annual Report"


def test_very_long_title_is_penalised_but_available() -> None:
    """A long top line can still be a title after the length penalty."""
    text = "word " * 35
    layer = _layer(_line(text.strip(), y=20, size=30))
    result = _suggest(layer)
    assert result.title is not None
    assert len(result.title) > 160


def test_long_sentence_title_is_penalised_but_available() -> None:
    """A long line ending in a full stop is penalised, not excluded."""
    text = "This is a complete title sentence that ends with a period."
    layer = _layer(
        _line(text, y=20, size=30),
        _line("Ordinary body text", y=100, size=10),
    )
    assert _suggest(layer).title == text


def test_low_confidence_top_line_still_works() -> None:
    """Low confidence lowers the score without removing the candidate."""
    layer = _layer(
        _line("Annual Report", y=20, size=30, confidence=10),
        _line("Ordinary body text", y=100, size=10),
    )
    assert _suggest(layer).title == "Annual Report"


def test_title_merge_stops_after_three_lines() -> None:
    """At most three adjacent large lines are merged into a title."""
    layer = _layer(
        _line("Part One", y=20, size=25),
        _line("Part Two", y=50, size=25),
        _line("Part Three", y=80, size=25),
        _line("Part Four", y=110, size=25),
    )
    assert _suggest(layer).title == "Part One Part Two Part Three"


def test_title_merge_stops_when_next_line_has_no_font_metrics() -> None:
    """A line without metrics is not merged with a measured title line."""
    layer = _layer(
        _line("Annual Report", y=20, size=28),
        _line("Subtitle text", y=55, size=None),
    )
    assert _suggest(layer).title == "Annual Report"


def test_title_merge_stops_when_combined_text_is_too_long() -> None:
    """Merging stops when the combined title would exceed the limit."""
    first = "alpha " * 18
    second = "beta " * 18
    layer = _layer(
        _line(first.strip(), y=20, size=25),
        _line(second.strip(), y=50, size=25),
    )
    layout = metadata._parse_layout(layer, 0)
    assert metadata._merge_title(layout.lines, 0, layout, set()) == (first.strip())


def test_text_only_title_without_short_line_is_none() -> None:
    """With no metrics and only a very long line there is no title."""
    layer = _layer(_line("word " * 30, y=20, size=None))
    assert _suggest(layer).title is None


def test_text_only_title_uses_stored_spelling() -> None:
    """A metrics-less layer still matches the stored title spelling."""
    layer = _layer(_line("Annual Report", y=10, size=None))
    result = _suggest(layer, suggestions={"title-suggestions": ["Annual Report"]})
    assert result.title == "Annual Report"


def test_first_page_without_text_yields_no_first_page_fields() -> None:
    """When only later pages have text, page-one fields stay empty."""
    second = _layer(_line("Annual Report", y=20, size=30))
    result = _suggest("", second)
    assert result.has_ocr_text is True
    assert result.title is None
    assert result.subject is None


def test_contains_tokens_rejects_impossible_needles() -> None:
    """Token matching rejects empty and over-long needles."""
    assert metadata._contains_tokens(["jane"], []) is False
    assert metadata._contains_tokens(["jane"], ["jane", "doe"]) is False


def test_fuzzy_author_rejects_different_token_count() -> None:
    """Fuzzy matching does not compare names with different sizes."""
    line = metadata._Line(
        "By Jane Doe",
        40.0,
        20.0,
        200.0,
        32.0,
        12.0,
        95.0,
        "line",
        0,
    )
    assert metadata._fuzzy_author_candidates(line, 1.0, ["Jane Doe Smith Brown"]) == []


def test_explicit_subject_takes_next_line_when_label_is_empty() -> None:
    """An empty subject label continues on the following line."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Subject:", y=60, size=12),
        _line("Annual Budget", y=90, size=12),
    )
    assert _suggest(layer).subject == "Annual Budget"


def test_subtitle_over_length_limit_is_skipped() -> None:
    """An over-long line below the title is not used as the subtitle."""
    long_line = "prose " * 25
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line(long_line.strip(), y=60, size=18),
        _line("Quarterly results", y=100, size=18),
    )
    assert _suggest(layer).subject == "Quarterly results"


def test_page_box_without_bbox_uses_page_text() -> None:
    """A page without dimensions still contributes its page text."""
    boxes = [{"type": "page", "depth": 0, "text": "Annual Report\nBody"}]
    result = _suggest(json.dumps(boxes))
    assert result.title == "Annual Report"


def test_signature_without_a_following_name_is_ignored() -> None:
    """A closing phrase with no name line does not produce an author."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Sincerely,", y=600, size=12),
    )
    assert _suggest(layer).author is None


def test_signature_skips_a_non_name_line() -> None:
    """A non-name line between the closing and the name is skipped."""
    first = _layer(_line("Annual Report", y=20, size=30))
    second = _layer(
        _line("Sincerely,", y=600, size=12),
        _line("some lower text", y=630, size=12),
        _line("John Smith", y=660, size=12),
    )
    assert _suggest(first, second).author == "John Smith"


def test_stored_title_does_not_match_an_unrelated_line() -> None:
    """A stored title far from the OCR line is not used."""
    layer = _layer(_line("Annual Report", y=20, size=30))
    result = _suggest(
        layer, suggestions={"title-suggestions": ["Completely Different"]}
    )
    assert result.title == "Annual Report"


def test_iso639_codes_with_non_alphabetic_locale(
    mocker: MockerFixture,
) -> None:
    """A locale without a two-letter language leaves the list empty."""
    mocker.patch.object(metadata.locale, "getlocale", return_value=("C", None))
    assert metadata._iso639_codes("") == []


def test_make_line_uses_word_bboxes_without_a_line_bbox() -> None:
    """A line with no bbox takes the union of its word boxes."""
    line = metadata._make_line(
        {"type": "line"},
        [{"type": "word", "bbox": [1, 2, 30, 40], "text": "Annual"}],
        "line",
        0,
    )
    assert line is not None
    assert (line.x1, line.y1, line.x2, line.y2) == (1.0, 2.0, 30.0, 40.0)


def test_collect_lines_finalises_before_the_next_line() -> None:
    """A line is appended when the next sibling line starts."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Body text", y=100, size=10),
    )
    lines, _bare = metadata._collect_lines(json.loads(layer), 0)
    assert [line.text for line in lines] == ["Annual Report", "Body text"]


def test_title_score_gives_header_bonus() -> None:
    """A unique header receives the structural header bonus."""
    layout = metadata._parse_layout(
        _layer(_line("Annual Report", y=20, size=30, kind="header")), 0
    )
    line = layout.lines[0]
    assert metadata._title_score(line, layout, line.text) > 3.0


def test_long_sentence_title_penalty() -> None:
    """A long title ending in a full stop is scored lower."""
    text = "This is a complete title sentence that clearly ends with a full stop."
    layer = _layer(_line(text, y=20, size=30))
    assert _suggest(layer).title == text


def test_author_keeps_highest_scoring_candidate() -> None:
    """A lower-scoring later candidate does not replace the best one."""
    first = _layer(
        _line("Annual Report", y=20, size=30),
        _line("By Jane Doe", y=80, size=12),
    )
    second = _layer(
        _line("Sincerely,", y=600, size=12),
        _line("John Smith", y=640, size=12),
    )
    assert _suggest(first, second).author == "Jane Doe"


def test_document_heading_equal_to_author_is_not_subject() -> None:
    """A document heading that duplicates the author is not repeated."""
    layer = _layer(
        _line("Annual Report", y=20, size=30),
        _line("Invoice", y=80, size=20),
    )
    result = _suggest(layer, suggestions={"author-suggestions": ["Invoice"]})
    assert result.author == "Invoice"
    assert result.subject is None


def test_running_key_ignores_punctuation_only_lines() -> None:
    """A line with no normalised words cannot become a running key."""
    layout = metadata._parse_layout(
        _layer(_line("...", y=20, size=None), _line("Body", y=50, size=None)),
        0,
    )
    assert metadata._running_keys([layout, layout]) == {"body"}


def test_line_without_bbox_or_words_is_skipped() -> None:
    """An empty line container cannot be turned into a line."""
    line = metadata._make_line({"type": "line"}, [], "line", 0)
    assert line is None
    boxes = [
        {"type": "page", "depth": 0, "bbox": [0, 0, 600, 800]},
        {"type": "line", "depth": 1},
        *_line("Annual Report", y=20, size=30),
    ]
    layout = metadata._parse_layout(json.dumps(boxes), 0)
    assert [item.text for item in layout.lines] == ["Annual Report"]
