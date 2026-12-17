"""Deterministic metadata suggestions derived from OCR text layers."""

from __future__ import annotations

import datetime as dt
import importlib
import json
import locale
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, cast

import iso639

from scantpaper.bboxtree import LINE_LIKE_TYPES, BBox
from scantpaper.const import _LOCAL_TZ

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

SUGGESTION_KEYS = ("title", "author", "subject", "keywords")
BBOX_LENGTH = 4
ISO_CODE_LENGTH = 2
MIN_PAGES_FOR_RUNNING = 2
ROW_OVERLAP_RATIO = 0.5
TOP_HALF = 0.5
TITLE_SHORT_LENGTH = 80
TITLE_LONG_LENGTH = 160
TITLE_SENTENCE_LENGTH = 60
TITLE_MAX_LINES = 3
TITLE_MERGE_TOP = 0.4
TITLE_FONT_TOLERANCE = 0.85
TITLE_MAX_LENGTH = 160
TEXT_ONLY_TITLE_LENGTH = 120
LOW_CONFIDENCE = 50
STORED_FUZZY_RATIO = 0.9
STORED_LENGTH_SLACK = 8
NAME_MAX_LENGTH = 80
NAME_MAX_TOKENS = 4
NAME_MIN_LETTERS = 2
NAME_LETTER_RATIO = 0.7
AUTHOR_TOP = 0.35
AUTHOR_TITLE_WINDOW = 4
AUTHOR_TOP_OR_SIGNATURE = 0.55
AUTHOR_FUZZY_RATIO = 0.85
SIGNATURE_AREA_RATIO = 0.55
SUBJECT_TOP = 0.55
SUBTITLE_MAX_LENGTH = 120
SUBTITLE_BODY_RATIO = 0.9
MIN_KEYWORD_LENGTH = 4
MIN_KEYWORD_FREQUENCY = 2
MAX_KEYWORDS = 6
KEYWORD_HEADING_RATIO = 1.15
MIN_YEAR = 1900
YEAR_GRACE = 1
DATE_TOP = 0.4
DATE_EARLY_LINES = 3


@dataclass(frozen=True)
class PageText:
    """The OCR text layer of one page in the selected range."""

    text_layer: str | None
    is_first: bool = False
    is_last: bool = False


@dataclass(frozen=True)
class MetadataSuggestions:
    """Metadata values found in the selected pages' OCR text."""

    title: str | None = None
    author: str | None = None
    subject: str | None = None
    keywords: str | None = None
    date: dt.date | None = None
    has_ocr_text: bool = False


@dataclass(frozen=True)
class _Line:
    """One line of OCR text with layout information."""

    text: str
    x1: float
    y1: float
    x2: float
    y2: float
    x_size: float | None
    confidence: float | None
    kind: str
    page: int


@dataclass
class _PageLayout:
    """Parsed lines and dimensions of one page."""

    lines: list[_Line]
    width: float
    height: float
    median_size: float | None


@dataclass(frozen=True)
class _TitleChoice:
    """A chosen title and the line index it was derived from."""

    text: str
    index: int


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _normalize(text: str) -> str:
    folded = _strip_accents(unicodedata.normalize("NFKC", text).casefold())
    cleaned = re.sub(r"[^\w\s]", " ", folded, flags=re.UNICODE)
    return " ".join(cleaned.split())


def _tokens(text: str) -> list[str]:
    return _normalize(text).split()


def _suggestion_list(suggestions: Mapping[str, Sequence[str]], name: str) -> list[str]:
    values = suggestions.get(f"{name}-suggestions", suggestions.get(name, ()))
    return [str(value) for value in values if value]


def _bbox_values(box: BBox) -> tuple[float, float, float, float] | None:
    bbox = box.get("bbox")
    if bbox is None or len(bbox) != BBOX_LENGTH:
        return None
    return (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))


def _font_size(box: BBox) -> float | None:
    for key in ("x_size", "x_fsize"):
        value = box.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return None


def _flatten(nodes: Sequence[object], depth: int = 0) -> Iterator[tuple[BBox, int]]:
    for raw in nodes:
        node = cast("BBox", raw)
        stored_depth = node.get("depth")
        node_depth = stored_depth if isinstance(stored_depth, int) else depth
        yield node, node_depth
        contents = node.get("contents")
        if contents is not None:
            yield from _flatten(contents, node_depth + 1)


def _make_line(
    node: BBox,
    words: list[BBox],
    kind: str,
    page: int,
) -> _Line | None:
    coords = _bbox_values(node)
    if coords is None:
        boxes = [_bbox_values(word) for word in words]
        valid = [box for box in boxes if box is not None]
        if not valid:
            return None
        coords = (
            min(box[0] for box in valid),
            min(box[1] for box in valid),
            max(box[2] for box in valid),
            max(box[3] for box in valid),
        )
    if words:
        text = " ".join(
            str(word.get("text", "")).strip()
            for word in words
            if str(word.get("text", "")).strip()
        )
    else:
        text = str(node.get("text", "")).strip()
    if not text:
        return None
    size = _font_size(node)
    if size is None:
        sizes = [value for word in words if (value := _font_size(word)) is not None]
        size = max(sizes) if sizes else None
    confidence = node.get("confidence")
    if confidence is None:
        values = [float(word["confidence"]) for word in words if "confidence" in word]
        conf = sum(values) / len(values) if values else None
    else:
        conf = float(confidence)
    return _Line(
        text=text,
        x1=coords[0],
        y1=coords[1],
        x2=coords[2],
        y2=coords[3],
        x_size=size,
        confidence=conf,
        kind=kind,
        page=page,
    )


def _same_row(
    first: tuple[float, float, float, float], second: tuple[float, float, float, float]
) -> bool:
    overlap = min(first[3], second[3]) - max(first[1], second[1])
    height = min(first[3] - first[1], second[3] - second[1])
    return overlap >= ROW_OVERLAP_RATIO * height


def _group_words(words: list[BBox], page: int) -> list[_Line]:
    ordered = []
    for word in words:
        coords = _bbox_values(word)
        if coords is not None and str(word.get("text", "")).strip():
            ordered.append((coords, word))
    ordered.sort(key=lambda item: (item[0][1], item[0][0]))
    groups: list[list[tuple[tuple[float, float, float, float], BBox]]] = []
    for coords, word in ordered:
        if groups and _same_row(groups[-1][-1][0], coords):
            groups[-1].append((coords, word))
        else:
            groups.append([(coords, word)])
    result = []
    for group in groups:
        node = cast(
            "BBox",
            {
                "type": "line",
                "bbox": [
                    min(item[0][0] for item in group),
                    min(item[0][1] for item in group),
                    max(item[0][2] for item in group),
                    max(item[0][3] for item in group),
                ],
            },
        )
        line = _make_line(node, [item[1] for item in group], "line", page)
        result.append(cast("_Line", line))
    return result


def _layout_from_text(
    text: str, width: float, height: float, page: int = 0
) -> _PageLayout:
    lines = []
    for index, raw in enumerate(text.splitlines()):
        stripped = raw.strip()
        if not stripped:
            continue
        lines.append(
            _Line(
                text=stripped,
                x1=0.0,
                y1=float(index),
                x2=float(len(stripped)),
                y2=float(index + 1),
                x_size=None,
                confidence=None,
                kind="line",
                page=page,
            )
        )
    return _PageLayout(
        lines=lines,
        width=width,
        height=height or float(max(len(lines), 1)),
        median_size=None,
    )


def _page_info(tree: list[object]) -> tuple[float, float, str]:
    width = 0.0
    height = 0.0
    page_text = ""
    for node, _depth in _flatten(tree):
        if node.get("type") != "page":
            continue
        coords = _bbox_values(node)
        if coords is not None:
            width, height = coords[2] - coords[0], coords[3] - coords[1]
        page_text = str(node.get("text", "")).strip()
        break
    return width, height, page_text


def _collect_lines(tree: list[object], page: int) -> tuple[list[_Line], list[BBox]]:
    lines: list[_Line] = []
    bare: list[BBox] = []
    current: tuple[int, BBox, list[BBox]] | None = None
    for node, depth in _flatten(tree):
        kind = str(node.get("type", ""))
        if current is not None and depth <= current[0]:
            previous = str(current[1].get("type", "line"))
            line = _make_line(current[1], current[2], previous, page)
            if line is not None:
                lines.append(line)
            current = None
        if kind in LINE_LIKE_TYPES:
            current = (depth, node, [])
        elif kind == "word":
            if current is not None:
                current[2].append(node)
            else:
                bare.append(node)
    if current is not None:
        previous = str(current[1].get("type", "line"))
        line = _make_line(current[1], current[2], previous, page)
        if line is not None:
            lines.append(line)
    return lines, bare


def _parse_layout(layer: str | None, page: int) -> _PageLayout:
    if layer is None or not layer.strip():
        return _PageLayout([], 0.0, 0.0, None)
    try:
        tree = cast("list[object]", json.loads(layer, strict=False))
    except (json.JSONDecodeError, TypeError):
        return _layout_from_text(layer, 0.0, 0.0, page)
    if not isinstance(tree, list):
        return _PageLayout([], 0.0, 0.0, None)

    width, height, page_text = _page_info(tree)
    lines, bare = _collect_lines(tree, page)
    lines.extend(_group_words(bare, page))
    if not lines and page_text:
        return _layout_from_text(page_text, width, height, page)
    if width == 0:
        width = max((line.x2 for line in lines), default=1.0)
    if height == 0:
        height = max((line.y2 for line in lines), default=1.0)

    sizes = sorted(line.x_size for line in lines if line.x_size is not None)
    median = sizes[len(sizes) // 2] if sizes else None
    lines.sort(key=lambda line: (round(line.y1, 1), line.x1))
    return _PageLayout(
        lines=lines, width=width, height=height or 1.0, median_size=median
    )


def _running_keys(layouts: Sequence[_PageLayout]) -> set[str]:
    page_map: dict[str, set[int]] = {}
    for index, layout in enumerate(layouts):
        for line in layout.lines:
            key = _normalize(line.text)
            if key:
                page_map.setdefault(key, set()).add(index)
    if len(layouts) < MIN_PAGES_FOR_RUNNING:
        return set()
    return {
        key
        for key, pages in page_map.items()
        if len(pages) >= MIN_PAGES_FOR_RUNNING
        and len(pages) * MIN_PAGES_FOR_RUNNING >= len(layouts)
    }


# ---------------------------------------------------------------------------
# Shared line predicates
# ---------------------------------------------------------------------------

_PAGE_NUMBER_RE = re.compile(
    r"^\s*(?:page|seite|p[aá]gina|pagina|pag\.?|p\.?)?\s*[-\u2013\u2014]?\s*\d+"
    r"\s*(?:(?:of|von|de|sur|di|van|/)\s*\d+)?\s*$",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://|www\.|\b[\w.+-]+@[\w.-]+\.\w+", re.IGNORECASE)
_ADDRESS_RE = re.compile(
    r"^\s*\d+\s+\S|\b(?:street|road|avenue|boulevard|lane|drive|stra[sß]e|"
    r"strasse|rue|calle|via|straat|platz|weg)\b",
    re.IGNORECASE,
)
_DATEISH_RE = re.compile(
    r"\b(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2}\b|"
    r"\b\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)?\d{2}\b|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?|januar|februar|m[aä]rz|mai|juni|juli|oktober|dezember|"
    r"janvier|f[eé]vrier|mars|avril|juin|juillet|ao[uû]t|septembre|octobre|"
    r"novembre|d[eé]cembre|enero|febrero|marzo|abril|mayo|junio|julio|"
    r"agosto|septiembre|octubre|noviembre|diciembre|gennaio|febbraio|"
    r"aprile|maggio|giugno|luglio|agosto|settembre|ottobre|dicembre|"
    r"janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|"
    r"outubro|novembro|dezembro|januari|februari|maart|mei|juni|juli|"
    r"augustus|september|oktober|november|december)\b.{0,20}\b(?:19|20)\d{2}\b",
    re.IGNORECASE,
)


def _looks_excluded(text: str, running: set[str], line: _Line, height: float) -> bool:
    stripped = text.strip()
    if not stripped or _normalize(stripped) in running:
        return True
    if _PAGE_NUMBER_RE.match(stripped) or _URL_RE.search(stripped):
        return True
    if _looks_like_byline(stripped) or _looks_like_subject_label(stripped):
        return True
    if _ADDRESS_RE.search(stripped) or _DATEISH_RE.search(stripped):
        return True
    return line.y1 / height > TOP_HALF


_DATE_PATTERN = re.compile(
    r"^\s*(?:\d{1,2}[-/.]\d{1,2}[-/.](?:\d{2,4})|"
    r"(?:19|20)\d{2}[-/.]\d{1,2}[-/.]\d{1,2})\s*$"
)

_BYLINE_RE = re.compile(
    r"^(?:by|written\s+by|prepared\s+by|author(?:ized)?(?:\s+by)?|von|par|por|"
    r"di|door|av|af|autor(?:a)?|auteur|autore)\s*[:\-\u2013]?\s+(?P<name>.+)$",
    re.IGNORECASE,
)
_COPYRIGHT_RE = re.compile(
    r"^(?:©|\(c\)|copyright)\s*(?:\d{4}\s*)?(?:by\s+)?(?P<name>.+)$",
    re.IGNORECASE,
)
_SIGNATURE_RE = re.compile(
    r"^\s*(?:sincerely|regards|best regards|kind regards|yours sincerely|"
    r"yours faithfully|mit freundlichen gr(?:ü|ue)(?:ß|ss)en|"
    r"freundliche gr(?:ü|ue)(?:ß|ss)e|atentamente|salutations|saludos|"
    r"cordiali saluti|met vriendelijke groet)[,.:]?\s*$",
    re.IGNORECASE,
)
_EXCLUDED_DATE_LABEL_RE = re.compile(
    r"^\s*(?:due(?:\s+date)?|payment\s+due|expiry|expires?|expiration|"
    r"valid\s+until|born|date\s+of\s+birth|dob|geburt|geburtsdatum|f[aä]llig|"
    r"f[aä]lligkeitsdatum|zahlbar\s+bis|g[uü]ltig\s+bis|ablaufdatum|"
    r"vencimiento|fecha\s+de\s+vencimiento|caducidad|scadenza|"
    r"data\s+di\s+scadenza|vervaldatum|vervaldag|verjaardag|geboren|naissance|"
    r"n[eé](?:\(e\))?|nacimiento)\b",
    re.IGNORECASE,
)
_DATE_LABEL_RE = re.compile(
    r"^\s*(?:due\s+date|date\s+of\s+issue|date|dated|datum|fecha(?:\s+de)?|"
    r"data|dat[eé]|dato|tarih|dat[eë]|dat[aă]|pvm)\s*[:\-\u2013]\s*"
    r"(?P<rest>.*)$",
    re.IGNORECASE,
)

_DOCUMENT_TYPES = {
    "invoice",
    "receipt",
    "contract",
    "statement",
    "report",
    "certificate",
    "minutes",
    "curriculum vitae",
    "resume",
    "cv",
    "manual",
    "letter",
    "prescription",
    "rechnung",
    "quittung",
    "vertrag",
    "kontoauszug",
    "bericht",
    "bescheinigung",
    "protokoll",
    "lebenslauf",
    "anleitung",
    "brief",
    "rezept",
    "facture",
    "recu",
    "contrat",
    "releve",
    "rapport",
    "certificat",
    "proces verbal",
    "lettre",
    "ordonnance",
    "factura",
    "recibo",
    "contrato",
    "extracto",
    "informe",
    "certificado",
    "acta",
    "curriculum",
    "carta",
    "receta",
    "fattura",
    "ricevuta",
    "contratto",
    "estratto conto",
    "rapporto",
    "certificato",
    "verbale",
    "manuale",
    "lettera",
    "ricetta",
    "factuur",
    "kwitantie",
    "rekeningoverzicht",
    "certificaat",
    "notulen",
    "handleiding",
    "recept",
}

_SUBJECT_LABEL_RE = re.compile(
    r"^\s*(?:subject|betreff|objet|asunto|oggetto|onderwerp|tema|sujet|"
    r"assunto|subjek|aihe|konu|thema)\s*[:\-\u2013]\s*(?P<rest>.*)$",
    re.IGNORECASE,
)


def _looks_like_byline(text: str) -> bool:
    return bool(_BYLINE_RE.match(text.strip()) or _COPYRIGHT_RE.match(text.strip()))


def _looks_like_subject_label(text: str) -> bool:
    return bool(_SUBJECT_LABEL_RE.match(text.strip()))


def _line_has_date(text: str) -> bool:
    return bool(_DATE_PATTERN.match(text.strip()) or _DATEISH_RE.search(text.strip()))


def _stored_match(text: str, stored: Sequence[str]) -> str | None:
    normalized = _normalize(text)
    if not normalized:
        return None
    best: tuple[float, str] | None = None
    for value in stored:
        candidate = _normalize(value)
        if not candidate:
            continue
        if normalized == candidate:
            return value.strip()
        ratio = SequenceMatcher(None, normalized, candidate).ratio()
        if (
            ratio >= STORED_FUZZY_RATIO
            and abs(len(normalized) - len(candidate)) <= STORED_LENGTH_SLACK
            and (best is None or ratio > best[0])
        ):
            best = (ratio, value.strip())
    return best[1] if best is not None else None


def _title_score(line: _Line, layout: _PageLayout, text: str) -> float:
    score = 0.0
    if line.x_size is not None and layout.median_size is not None:
        score += min(line.x_size / layout.median_size, 2.5) * 3.0
    score += max(0.0, 0.35 - line.y1 / layout.height) * 10.0
    center = abs((line.x1 + line.x2) / 2 - layout.width / 2)
    score += max(0.0, 1.0 - center / max(layout.width / 2, 1.0)) * 1.5
    if line.kind == "header":
        score += 0.5
    if len(text) <= TITLE_SHORT_LENGTH:
        score += 1.0
    elif len(text) > TITLE_LONG_LENGTH:
        score -= 1.5
    if len(text) > TITLE_SENTENCE_LENGTH and text.rstrip()[-1:] in ".!?":
        score -= 5.0
    if text[:1].islower():
        score -= 1.0
    if line.confidence is not None and line.confidence < LOW_CONFIDENCE:
        score -= 0.5
    return score


def _merge_title(
    lines: Sequence[_Line],
    index: int,
    layout: _PageLayout,
    running: set[str],
) -> str:
    parts = [lines[index].text]
    last = lines[index]
    for nxt in lines[index + 1 :]:
        if len(parts) >= TITLE_MAX_LINES:
            break
        if _looks_excluded(nxt.text, running, nxt, layout.height):
            break
        gap = nxt.y1 - last.y2
        row_height = max(last.y2 - last.y1, nxt.y2 - nxt.y1, 1.0)
        if gap > row_height * 1.2 or nxt.y1 / layout.height > TITLE_MERGE_TOP:
            break
        if last.x_size is None or nxt.x_size is None:
            break
        if (
            min(last.x_size, nxt.x_size) / max(last.x_size, nxt.x_size)
            < TITLE_FONT_TOLERANCE
        ):
            break
        combined = " ".join([*parts, nxt.text])
        if len(combined) > TITLE_MAX_LENGTH:
            break
        parts.append(nxt.text)
        last = nxt
    return " ".join(parts)


def _title_option(
    source: tuple[_Line, int],
    layout: _PageLayout,
    stored: Sequence[str],
    text: str,
    bonus: float,
) -> tuple[float, int, str]:
    line, index = source
    score = _title_score(line, layout, text) + bonus
    matched = _stored_match(text, stored)
    if matched is not None:
        text = matched
        score += 3.0
    return (score, index, text)


def _title_text_only(
    eligible: Sequence[tuple[int, _Line]], stored: Sequence[str]
) -> _TitleChoice | None:
    text_only = [
        (index, line)
        for index, line in eligible
        if len(line.text) <= TEXT_ONLY_TITLE_LENGTH
    ]
    if not text_only:
        return None
    for index, line in text_only:
        if (matched := _stored_match(line.text, stored)) is not None:
            return _TitleChoice(matched, index)
    return _TitleChoice(text_only[0][1].text, text_only[0][0])


def _title_candidates(
    eligible: Sequence[tuple[int, _Line]],
    layout: _PageLayout,
    stored: Sequence[str],
    running: set[str],
) -> list[tuple[float, int, str]]:
    candidates: list[tuple[float, int, str]] = []
    for index, line in eligible:
        source = (line, index)
        candidates.append(_title_option(source, layout, stored, line.text, 0.0))
        merged = _merge_title(layout.lines, index, layout, running)
        if merged != line.text:
            candidates.append(_title_option(source, layout, stored, merged, 2.0))
    return candidates


def _title_candidate(
    layout: _PageLayout,
    stored: Sequence[str],
    running: set[str],
) -> _TitleChoice | None:
    if not layout.lines:
        return None
    eligible = [
        (index, line)
        for index, line in enumerate(layout.lines)
        if not _looks_excluded(line.text, running, line, layout.height)
    ]
    if not eligible:
        return None
    if layout.median_size is None:
        return _title_text_only(eligible, stored)
    candidates = _title_candidates(eligible, layout, stored, running)
    score, index, text = max(candidates, key=lambda item: (item[0], -item[1]))
    del score
    return _TitleChoice(text, index)


def _clean_name(text: str) -> str:
    return text.strip().strip(" \t.,;:-")


def _is_name(text: str) -> bool:
    cleaned = _clean_name(text)
    if (
        not cleaned
        or len(cleaned) > NAME_MAX_LENGTH
        or re.search(r"[\d@/\\]|https?://|www\.", cleaned, re.IGNORECASE)
    ):
        return False
    if (
        _SUBJECT_LABEL_RE.match(cleaned)
        or _line_has_date(cleaned)
        or _normalize(cleaned) in _DOCUMENT_TYPES
    ):
        return False
    words = cleaned.split()
    if not 1 <= len(words) <= NAME_MAX_TOKENS:
        return False
    particles = {
        "al",
        "bin",
        "da",
        "das",
        "de",
        "del",
        "della",
        "den",
        "der",
        "di",
        "dos",
        "du",
        "ibn",
        "la",
        "le",
        "van",
        "von",
    }
    if not all(word[:1].isupper() or word.casefold() in particles for word in words):
        return False
    letters = len(re.findall(r"[^\W\d_]", cleaned, flags=re.UNICODE))
    non_space = len(cleaned.replace(" ", ""))
    return (
        letters >= NAME_MIN_LETTERS and letters / max(non_space, 1) >= NAME_LETTER_RATIO
    )


def _contains_tokens(haystack: Sequence[str], needle: Sequence[str]) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    variants = [needle, list(reversed(needle))]
    return any(
        list(haystack[start : start + len(variant)]) == variant
        for variant in variants
        for start in range(len(haystack) - len(variant) + 1)
    )


def _strip_author_label(text: str) -> str:
    stripped = text.strip()
    for regex in (_BYLINE_RE, _COPYRIGHT_RE):
        match = regex.match(stripped)
        if match:
            return _clean_name(match.group("name"))
    return _clean_name(stripped)


def _signature_author(layout: _PageLayout) -> tuple[int, str] | None:
    for index, line in enumerate(layout.lines):
        if not _SIGNATURE_RE.match(line.text):
            continue
        for follow in layout.lines[index + 1 : index + 3]:
            if _is_name(follow.text):
                return index + 1, _clean_name(follow.text)
    return None


@dataclass(frozen=True)
class _AuthorSearch:
    layouts: Sequence[_PageLayout]
    title: _TitleChoice | None
    stored: Sequence[str]
    running: set[str]
    last_index: int
    signature: tuple[int, str] | None
    signature_text: str | None
    title_index: int | None


def _author_context(
    line: _Line, layout: _PageLayout, line_index: int, search: _AuthorSearch
) -> float:
    score = 1.0
    stripped = line.text.strip()
    if line.page == 0:
        if line.y1 / layout.height < AUTHOR_TOP:
            score += 10.0
        if (
            search.title_index is not None
            and 0 < line_index - search.title_index <= AUTHOR_TITLE_WINDOW
        ):
            score += 20.0
        if _BYLINE_RE.match(stripped):
            score += 25.0
        if _COPYRIGHT_RE.match(stripped):
            score += 10.0
    if line.page == search.last_index:
        if line.y1 / layout.height > SIGNATURE_AREA_RATIO:
            score += 15.0
        if (
            search.signature_text is not None
            and _clean_name(stripped) == search.signature_text
        ):
            score += 30.0
    return score


def _fuzzy_author_candidates(
    line: _Line, context: float, stored: Sequence[str]
) -> list[tuple[float, str]]:
    candidate = _strip_author_label(line.text)
    candidate_tokens = _tokens(candidate)
    results = []
    for value in stored:
        suggestion_tokens = _tokens(value)
        if (
            not suggestion_tokens
            or abs(len(candidate_tokens) - len(suggestion_tokens)) > 1
        ):
            continue
        ratio = SequenceMatcher(None, _normalize(candidate), _normalize(value)).ratio()
        if ratio >= AUTHOR_FUZZY_RATIO:
            results.append((context + ratio * 10.0, value))
    return results


def _stored_author_candidates(search: _AuthorSearch) -> list[tuple[float, str]]:
    results = []
    for page_index, layout in enumerate(search.layouts):
        for line_index, line in enumerate(layout.lines):
            if _normalize(line.text) in search.running:
                continue
            context = _author_context(line, layout, line_index, search)
            line_tokens = _tokens(line.text)
            results.extend(
                (context + 5.0, value)
                for value in search.stored
                if _contains_tokens(line_tokens, _tokens(value))
            )
            top_or_signature = (
                page_index == 0 and line.y1 / layout.height < AUTHOR_TOP_OR_SIGNATURE
            ) or (
                page_index == search.last_index
                and search.signature is not None
                and line_index == search.signature[0]
            )
            if top_or_signature:
                results.extend(_fuzzy_author_candidates(line, context, search.stored))
    return results


def _title_adjacent_author_candidates(
    search: _AuthorSearch,
) -> list[tuple[float, str]]:
    if search.title is None:
        return []
    first = search.layouts[0]
    results = []
    for line in first.lines[search.title.index + 1 : search.title.index + 4]:
        if _looks_excluded(line.text, search.running, line, first.height):
            break
        if _is_name(line.text):
            results.append((10.0, line.text))
            break
    return results


def _pattern_author_candidates(search: _AuthorSearch) -> list[tuple[float, str]]:
    results = []
    for layout in search.layouts:
        for line_index, line in enumerate(layout.lines):
            if _normalize(line.text) in search.running:
                continue
            context = _author_context(line, layout, line_index, search)
            cleaned = _clean_name(line.text)
            for regex in (_BYLINE_RE, _COPYRIGHT_RE):
                match = regex.match(cleaned)
                if match and _is_name(match.group("name")):
                    results.append((context + 15.0, str(match.group("name"))))
    if search.signature is not None:
        results.append((45.0, search.signature[1]))
    results.extend(_title_adjacent_author_candidates(search))
    return results


def _author_candidate(
    layouts: Sequence[_PageLayout],
    title: _TitleChoice | None,
    stored: Sequence[str],
    running: set[str],
) -> str | None:
    last_index = len(layouts) - 1
    signature = _signature_author(layouts[last_index])
    search = _AuthorSearch(
        layouts=layouts,
        title=title,
        stored=stored,
        running=running,
        last_index=last_index,
        signature=signature,
        signature_text=signature[1] if signature is not None else None,
        title_index=title.index if title is not None else None,
    )
    results = [
        *_stored_author_candidates(search),
        *_pattern_author_candidates(search),
    ]
    best: tuple[float, str] | None = None
    for score, value in results:
        cleaned = _clean_name(value)
        if best is None or score > best[0]:
            best = (score, cleaned)
    if best is None:
        return None
    if title is not None and _normalize(best[1]) == _normalize(title.text):
        return None
    return best[1]


def _duplicates(value: str, title: str | None, author: str | None) -> bool:
    normalized = _normalize(value)
    return bool(
        not normalized
        or (title is not None and normalized == _normalize(title))
        or (author is not None and normalized == _normalize(author))
    )


def _explicit_subject(
    top: Sequence[_Line], title: _TitleChoice | None, author: str | None
) -> str | None:
    title_text = title.text if title is not None else None
    for index, line in enumerate(top):
        match = _SUBJECT_LABEL_RE.match(line.text)
        if not match:
            continue
        value = _clean_name(match.group("rest"))
        if not value and index + 1 < len(top):
            value = _clean_name(top[index + 1].text)
        if value and not _duplicates(value, title_text, author):
            return value
    return None


def _document_type_subject(
    top: Sequence[_Line],
    layout: _PageLayout,
    running: set[str],
    author: str | None,
) -> str | None:
    for line in top[:8]:
        if _looks_excluded(line.text, running, line, layout.height):
            continue
        normalized = _normalize(line.text)
        for document_type in _DOCUMENT_TYPES:
            if normalized == document_type or normalized.startswith(
                f"{document_type} "
            ):
                value = _clean_name(line.text)
                if not _duplicates(value, None, author):
                    return value
    return None


def _subtitle_subject(
    layout: _PageLayout,
    title: _TitleChoice | None,
    author: str | None,
    running: set[str],
) -> str | None:
    if title is None or not 0 <= title.index < len(layout.lines):
        return None
    title_line = layout.lines[title.index]
    for line in layout.lines[title.index + 1 : title.index + 4]:
        if len(line.text) > SUBTITLE_MAX_LENGTH:
            continue
        if _looks_excluded(line.text, running, line, layout.height):
            continue
        if _duplicates(line.text, title.text, author):
            continue
        if line.x_size is not None and title_line.x_size is not None:
            if line.x_size >= title_line.x_size:
                continue
            if (
                layout.median_size is not None
                and line.x_size < layout.median_size * SUBTITLE_BODY_RATIO
            ):
                continue
        return _clean_name(line.text)
    return None


def _subject_candidate(
    layout: _PageLayout,
    title: _TitleChoice | None,
    author: str | None,
    running: set[str],
) -> str | None:
    if not layout.lines:
        return None
    top = [line for line in layout.lines if line.y1 / layout.height <= SUBJECT_TOP]
    return (
        _explicit_subject(top, title, author)
        or _document_type_subject(top, layout, running, author)
        or _subtitle_subject(layout, title, author, running)
    )


def _iso639_part1(token: str) -> str | None:
    for method in ("from_part2t", "from_part2b"):
        try:
            language = getattr(iso639.Language, method)(token)
        except iso639.LanguageNotFoundError:
            continue
        return str(language.part1)
    return None


def _iso639_codes(language: str | None, *, fallback: bool = True) -> list[str]:
    codes: list[str] = []
    for part in re.split(r"[+,]", language or ""):
        token = part.strip().lower()
        if not token:
            continue
        code = token if len(token) == ISO_CODE_LENGTH else _iso639_part1(token)
        if code is not None and code not in codes:
            codes.append(code)
    if not codes and fallback:
        location = locale.getlocale(locale.LC_CTYPE)[0] or os.environ.get("LANG", "")
        token = re.split(r"[_.]", location)[0].lower()
        if len(token) == ISO_CODE_LENGTH and token.isalpha():
            codes.append(token)
    return codes


def _words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[^\W\d_]+", text, flags=re.UNICODE))


_STOPWORDS = {
    "en": _words(
        """about above after again against all also although always among an and
        another any are around as at be because been before being below between
        both but by can could did do does doing down during each either else
        even ever every few for from further had has have having he her here hers
        herself him himself his how however if in into is it its itself just
        least less like many may me might more most much must my myself near
        neither no nor not now of off on once one only or other our ours
        ourselves out over own per perhaps quite rather same she should since so
        some such than that the their theirs them themselves then there these
        they this those though through thus to too under until up upon us very
        was we were what when where whether which while who whom whose why will
        with within without would yet you your yours yourself yourselves"""
    ),
    "de": _words(
        """aber alle allem allen aller alles als also am an andere anderen auch
        auf aus bei beim bin bis bist da damit dann das dass dasselbe dazu dein
        deine dem den denn der des dessen dich die dies diese diesem diesen
        dieser dieses doch dort du durch ein eine einem einen einer eines einig
        einige er es etwa etwas für gegen gewesen hat haben hatte hier hin hinter
        ich im in indem ins ist jede jedem jeden jeder jedes kein keine mit muss
        nach nicht nichts noch nun nur ob oder ohne sehr sein seine seinem seinen
        seiner seines selbst sich sie sind so solche um und uns unser unsere
        unter vom von vor war waren was weg weil weiter welche welchem welchen
        welcher welches wenn werde werden wie wieder will wir wird wo wohl zu zum
        zur über"""
    ),
    "fr": _words(
        """ainsi alors aussi autre autres au aux avec avoir bien bon car ce ces
        cette chaque chez comme comment dans de des du elle elles en encore entre
        est et être eu fait faire fois font hors ici il ils je la le les leur
        leurs lui mais me même mes moi mon ne nos notre nous on ont ou où par pas
        peu plus pour pourquoi quand que quel quelle quelles quels qui quoi sans
        se sera ses si son sont sous sur ta te tes toi ton tous tout toute toutes
        très tu un une vos votre vous y été être"""
    ),
    "es": _words(
        """al algo algunas algunos ante antes aquel aquella aquellas aquellos aqui
        así cada como con contra cual cuales cuando de del desde donde dos el ella
        ellas ellos en entre era erais eran eras eres es esa esas ese eso esos
        esta estaba estaban estado estar estas este esto estos fue fueron ha
        habia había han has hasta hay la las le les lo los mas más me mi mis mucho
        muchos muy nada ni no nos nosotros o os otra otras otro otros para pero
        poco por porque que quien quienes se sea ser si sin sobre son su sus tan
        tanto te tiene tienen todo todos tu tus un una uno unos y ya"""
    ),
    "it": _words(
        """ad al alla alle allo anche ancora avere aveva avevano che chi ci come
        con cui da dagli dai dal dalla dalle dallo degli dei del della delle dello
        di dove due e era erano essere fa fare fino fra gli ha hanno ho i il in
        io la le lei lui ma me mi mia mie mio miei molto ne nei nel nella nelle
        nello noi non o ogni per perché più poco poi qua quale quali quando quanto
        quella quelle quelli quello questa queste questi questo se sei si sia
        siamo sono su sul sulla sulle suo sui suoi te ti tra tu tua tue tuo tuoi
        tutta tutte tutti tutto un una uno vi voi"""
    ),
    "pt": _words(
        """a ao aos as até com como da das de do dos e ela elas ele eles em entre
        era eram essa essas esse esses esta estas este estes eu foi foram há isso
        isto já lhe lhes mais mas me mesmo meu meus minha minhas muito na nas não
        no nos nós o os ou para pela pelas pelo pelos por porque qual quais quando
        que quem se sem ser seu seus sua suas são também te tem tendo ter teu teus
        tu tua tuas um uma umas uns você vocês"""
    ),
    "nl": _words(
        """aan al als bij daar dan dat de der deze die dit door een en er geweest
        haar had heb hebben heeft hem het hier hij hoe hun ik in is ja je kan
        geen nog nu of om ons ook op over te tegen toch toen tot uit van veel voor
        want waren was wat we wel werd werden wie wij zal ze zei zelf zich zij
        zijn zo zonder zou"""
    ),
}

_STRUCTURE_WORDS = _words(
    """address appendix chapter contents copyright date datum document email fax
    figure fig page pages paragraph section seite seiten telefon tel table
    www"""
)


def _stopwords(language: str | None) -> set[str]:
    result: set[str] = set()
    for code in _iso639_codes(language, fallback=False):
        result.update(_STOPWORDS.get(code, set()))
    return result


def _sample_layouts(layouts: Sequence[_PageLayout]) -> list[_PageLayout]:
    indexes = {0, len(layouts) - 1}
    indexes.update(range(1, min(len(layouts) - 1, 3)))
    return [layouts[index] for index in sorted(indexes)]


def _stored_keyword_display(stored: Sequence[str]) -> dict[str, str]:
    display: dict[str, str] = {}
    for value in stored:
        for term in re.split(r"\s*[,;]\s*", value):
            key = _normalize(term)
            if key and key not in display:
                display[key] = term.strip()
    return display


@dataclass(frozen=True)
class _KeywordContext:
    layouts: Sequence[_PageLayout]
    running: set[str]
    language: str | None
    title: str | None
    subject: str | None
    stored: Sequence[str]


@dataclass
class _KeywordStats:
    counts: Counter[str]
    display: dict[str, Counter[str]]
    first: dict[str, int]
    boosts: Counter[str]


def _line_keyword_keys(
    line: _Line, stopwords: set[str], running: set[str]
) -> list[tuple[str, str]]:
    if _normalize(line.text) in running:
        return []
    lowered = line.text.lower()
    if "@" in line.text or "http" in lowered or "www." in lowered:
        return []
    keys = []
    for match in re.finditer(
        r"[^\W\d_]+(?:[-'\u2019][^\W\d_]+)*", line.text, flags=re.UNICODE
    ):
        raw = match.group(0)
        key = _strip_accents(raw.casefold())
        if len(key) >= MIN_KEYWORD_LENGTH and key not in stopwords:
            keys.append((key, raw))
    return keys


def _keyword_counts(
    context: _KeywordContext,
    stopwords: set[str],
    title_keys: set[str],
    subject_keys: set[str],
) -> _KeywordStats:
    stats = _KeywordStats(Counter(), {}, {}, Counter())
    position = 0
    for layout in _sample_layouts(context.layouts):
        for line in layout.lines:
            for key, raw in _line_keyword_keys(line, stopwords, context.running):
                stats.counts[key] += 1
                stats.display.setdefault(key, Counter())[raw] += 1
                stats.first.setdefault(key, position)
                position += 1
                if key in title_keys:
                    stats.boosts[key] += 2
                if key in subject_keys:
                    stats.boosts[key] += 1
                if (
                    line.x_size is not None
                    and layout.median_size is not None
                    and line.x_size >= layout.median_size * KEYWORD_HEADING_RATIO
                ):
                    stats.boosts[key] += 1
    return stats


def _keyword_terms(
    stats: _KeywordStats,
    title_keys: set[str],
    subject_keys: set[str],
    stored: Sequence[str],
) -> str | None:
    stored_display = _stored_keyword_display(stored)
    scored: list[tuple[float, int, str]] = []
    for key, count in stats.counts.items():
        if (
            count < MIN_KEYWORD_FREQUENCY
            and key not in title_keys
            and key not in subject_keys
        ):
            continue
        score = float(count + stats.boosts[key])
        if key in _STRUCTURE_WORDS:
            score -= 2
        if score <= 0:
            continue
        scored.append((score, stats.first[key], key))
    scored.sort(key=lambda item: (-item[0], item[1]))

    terms = []
    for _score, _position, key in scored[:MAX_KEYWORDS]:
        terms.append(stored_display.get(key, stats.display[key].most_common(1)[0][0]))
    return ", ".join(terms) if terms else None


def _keywords_candidate(context: _KeywordContext) -> str | None:
    stopwords = _stopwords(context.language)
    title_keys = set(_tokens(context.title)) if context.title is not None else set()
    subject_keys = (
        set(_tokens(context.subject)) if context.subject is not None else set()
    )
    stats = _keyword_counts(context, stopwords, title_keys, subject_keys)
    return _keyword_terms(stats, title_keys, subject_keys, context.stored)


_RELATIVE_DATE_WORDS = _words(
    """tomorrow today yesterday tonight next last week weeks month months year
    years monday tuesday wednesday thursday friday saturday sunday morgen gestern
    heute woche monat jahr demain hier aujourd hui semaine mois annee manana ayer
    hoy semana mes ano domani ieri oggi settimana mese anno amanha ontem hoje
    semana mes ano morgen gisteren vandaag week maand jaar"""
)


def _search_dates(
    text: str, languages: Sequence[str]
) -> list[tuple[str, dt.datetime | dt.date]]:
    try:
        module = importlib.import_module("dateparser.search")
    except ImportError:
        return []
    search = getattr(module, "search_dates", None)
    if search is None:
        return []
    settings = {"STRICT_PARSING": True, "PARSERS": ["absolute-time"]}
    try:
        result = search(text, languages=list(languages), settings=settings)
    except (ValueError, TypeError, OverflowError, re.error):
        if list(languages) == ["en"]:
            return []
        try:
            result = search(text, languages=["en"], settings=settings)
        except (ValueError, TypeError, OverflowError, re.error):
            return []
    if not result:
        return []
    return cast("list[tuple[str, dt.datetime | dt.date]]", result)


def _extract_dates(text: str, languages: Sequence[str]) -> list[dt.date]:
    dates = []
    this_year = dt.datetime.now(_LOCAL_TZ).date().year
    for matched, parsed in _search_dates(text, languages):
        value = parsed.date() if isinstance(parsed, dt.datetime) else parsed
        if not MIN_YEAR <= value.year <= this_year + YEAR_GRACE:
            continue
        words = set(_normalize(matched).split())
        if words & _RELATIVE_DATE_WORDS:
            continue
        dates.append(value)
    return dates


def _date_candidates(
    layout: _PageLayout,
    languages: Sequence[str],
    *,
    signature_area: bool,
) -> list[tuple[float, int, dt.date]]:
    candidates: list[tuple[float, int, dt.date]] = []
    for line_index, line in enumerate(layout.lines):
        if signature_area and line.y1 / layout.height <= SIGNATURE_AREA_RATIO:
            continue
        text = line.text.strip()
        if not text or _EXCLUDED_DATE_LABEL_RE.match(text):
            continue
        label = _DATE_LABEL_RE.match(text)
        if label is not None and label.group("rest").strip():
            values = _extract_dates(label.group("rest"), languages)
            if not values:
                values = _extract_dates(text, languages)
        else:
            values = _extract_dates(text, languages)
        score = 100.0 if label is not None else 0.0
        if line.y1 / layout.height < DATE_TOP:
            score += 20.0
        if line_index < DATE_EARLY_LINES:
            score += 3.0
        if signature_area:
            score += 5.0
        candidates.extend((score, -line_index, value) for value in values)
    return candidates


def _date_candidate(
    layouts: Sequence[_PageLayout], language: str | None
) -> dt.date | None:
    languages = _iso639_codes(language)
    candidates = _date_candidates(layouts[0], languages, signature_area=False)
    if not candidates and len(layouts) > 1:
        candidates = _date_candidates(layouts[-1], languages, signature_area=True)
    if not candidates:
        return None
    return max(candidates, key=lambda item: (item[0], item[1]))[2]


def suggest_metadata(
    pages: Sequence[PageText],
    *,
    language: str | None = None,
    suggestions: Mapping[str, Sequence[str]] | None = None,
) -> MetadataSuggestions:
    """Suggest metadata from the OCR text layers of the given pages."""
    stored = suggestions or {}
    layouts = [
        _parse_layout(page.text_layer, index) for index, page in enumerate(pages)
    ]
    has_ocr_text = any(layout.lines for layout in layouts)
    if not has_ocr_text:
        return MetadataSuggestions()

    running = _running_keys(layouts)
    title = _title_candidate(
        layouts[0],
        _suggestion_list(stored, "title"),
        running,
    )
    author = _author_candidate(
        layouts, title, _suggestion_list(stored, "author"), running
    )
    subject = _subject_candidate(layouts[0], title, author, running)
    title_text = title.text if title is not None else None
    keyword_context = _KeywordContext(
        layouts=layouts,
        running=running,
        language=language,
        title=title_text,
        subject=subject,
        stored=_suggestion_list(stored, "keywords"),
    )
    keywords = _keywords_candidate(keyword_context)
    return MetadataSuggestions(
        title=title_text,
        author=author,
        subject=subject,
        keywords=keywords,
        date=_date_candidate(layouts, language),
        has_ocr_text=True,
    )
