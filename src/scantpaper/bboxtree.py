"""Classes and methods for reading and writing the bounding box trees from HOCR files."""

from __future__ import annotations

import codecs
import html
import json
import re
from html.parser import HTMLParser
from typing import TYPE_CHECKING, TypedDict, cast

from typing_extensions import override

from scantpaper.const import (
    _90_DEGREES,
    _180_DEGREES,
    _270_DEGREES,
    ANNOTATION_COLOR,
    HALF,
    MIN_BASELINE_COEFFICIENTS,
    POINTS_PER_INCH,
    VERSION,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

DOUBLE_QUOTES = '"'
BBOX_REGEX = r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)"
LINE_LIKE_TYPES = ("line", "header", "footer", "caption")
HILITE_REGEX = r"[(]hilite\s+[#][A-Fa-f\d]{6}[)]\s+[(]xor[)]"
CLASS_NAME_PARTS = 2
HOCR_HEADER = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
 "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">
 <head>
  <meta http-equiv="Content-Type" content="text/html;charset=utf-8" />
  <meta name='ocr-system' content='scantpaper {VERSION}' />
  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line ocr_word'/>
 </head>
 <body>"""


def unescape_utf8(text: str) -> str:
    r"""Convert escaped utf8, e.g. F\303\274\303\237\342\200\224 -> Füß—."""
    return codecs.escape_decode(text)[0].decode("utf-8")


class BBox(TypedDict, total=False):
    """An entry in a bounding box tree."""

    type: str
    depth: int
    bbox: list[int]
    text: str
    contents: list[BBox]
    id: str
    baseline: list[int | float]
    textangle: int
    confidence: int
    style: list[str]
    x_size: float
    x_height: float
    x_ascenders: float
    x_descenders: float
    x_fsize: float


def flatten_tree(oldbox: BBox, newtree: list[object]) -> None:
    """Refactor a nested tree into a list."""
    # clone bbox without children
    newbox = dict(oldbox.items())
    newbox.pop("contents", None)
    newtree.append(newbox)


class Bboxtree:
    """Read and write the bounding box trees from HOCR files."""

    def __init__(self, json_string: str | None = None) -> None:
        """Initialise Bboxtree."""
        self.bbox_tree = []
        if json_string is not None:
            self.bbox_tree = json.loads(json_string, strict=False)

    def valid(self) -> bool:
        """Return whether the bboxes are valid."""
        for bbox in self.each_bbox():
            _x_1, _y_1, x_2, y_2 = bbox["bbox"]
            if bbox["type"] == "page" and (x_2 == 0 or y_2 == 0):
                return False
        return True

    def json(self) -> str:
        """seríalise the bboxtree object as JSON."""
        return json.dumps(self.bbox_tree)

    @classmethod
    def from_hocr_pages(cls: type[Bboxtree], hocr: str | None) -> list[Bboxtree]:
        """Return one bboxtree per ``ocr_page`` root, keeping empty pages."""
        if (hocr is None) or not re.search(
            r"<body>[\s\S]*<\/body>", hocr, re.MULTILINE | re.DOTALL | re.VERBOSE
        ):
            return []
        trees = []
        for root in _hocr2boxes(hocr):
            contents = root.get("contents")
            if contents is not None:
                _prune_empty_branches(contents)
            tree = cls()
            tree._walk_bboxes(root)
            trees.append(tree)
        return trees

    def from_hocr(self, hocr: str | None) -> None:
        """Write bboxtree to HOCR string."""
        if (hocr is None) or not re.search(
            r"<body>[\s\S]*<\/body>", hocr, re.MULTILINE | re.DOTALL | re.VERBOSE
        ):
            return
        for tree in self.from_hocr_pages(hocr):
            root = tree.bbox_tree[0]
            if len(tree.bbox_tree) > 1 or root.get("text"):
                self.bbox_tree = tree.bbox_tree
                return

    def from_page(self, width: int, height: int) -> None:
        """Create a bboxtree containing an empty page box."""
        self.bbox_tree.append(
            {
                "type": "page",
                "bbox": [0, 0, width, height],
                "depth": 0,
            }
        )

    def from_text(self, text: str, width: int, height: int) -> None:
        """Create bboxtree from string."""
        self.bbox_tree.append(
            {
                "type": "page",
                "bbox": [0, 0, width, height],
                "text": text,
                "depth": 0,
            }
        )

    def each_bbox(self) -> Iterator[BBox]:
        """Iterate over the parsed bboxes.

        Iterator returns bbox.
        Example: ``for bbox in self.each_bbox(): ...``
        """
        yield from cast("list[BBox]", self.bbox_tree)

    def to_djvu_txt(self) -> str:
        """Write bboxtree to string for djvu text."""
        string = ""
        prev_depth, height = None, None
        bbox_list = list(
            self.each_bbox()
        )  # Convert generator to list for depth comparison
        for i, bbox in enumerate(bbox_list):
            if prev_depth is not None:
                while prev_depth >= bbox["depth"]:
                    prev_depth -= 1
                    string += ")"

            prev_depth = bbox["depth"]
            bbox_type = self._resolve_bbox_type(bbox)

            if bbox_type == "page":
                height = bbox["bbox"][-1]

            x_1, y_1, x_2, y_2 = bbox["bbox"]
            if bbox["depth"] != 0:
                string += "\n"
            string += " " * bbox["depth"] * 2
            string += f"({bbox_type} %d %d %d %d" % (
                x_1,
                cast("int", height) - y_2,
                x_2,
                cast("int", height) - y_1,
            )

            # Only include text if the box does not have children
            if self._bbox_is_leaf(bbox_list, i):
                string += (
                    " " + DOUBLE_QUOTES + _escape_text(bbox["text"]) + DOUBLE_QUOTES
                )

        if prev_depth is not None:
            while prev_depth >= 0:
                prev_depth -= 1
                string += ")"

        if string != "":
            string += "\n"
        return string

    def _resolve_bbox_type(self, bbox: BBox) -> str:
        """Return the djVu type for the given bbox, mapping unknown types."""
        bbox_type = str(bbox["type"])

        # deal with unsupported types, e.g. header
        if not re.search(
            r"^(?:page|column|para|line|word)$",
            bbox_type,
            re.MULTILINE | re.DOTALL | re.VERBOSE,
        ):
            regex = re.search(
                r"([A-Za-z]+)", str(bbox["id"]), re.MULTILINE | re.DOTALL | re.VERBOSE
            )
            bbox_type = regex.group(1) if regex else "line"
        return cast("str", (bbox_type))

    def _bbox_is_leaf(self, bbox_list: list[BBox], i: int) -> bool:
        """Return True if the bbox at index i has no children."""
        bbox = bbox_list[i]
        return "text" in bbox and (
            i == len(bbox_list) - 1 or bbox_list[i + 1]["depth"] <= bbox["depth"]
        )

    def to_djvu_ann(self) -> str:
        """Write bboxtree as string for djvu annotation layer."""
        string = ""
        height = None
        for bbox in self.each_bbox():
            if bbox["type"] == "page":
                height = bbox["bbox"][-1]
            if "text" in bbox:
                x_1, y_1, x_2, y_2 = bbox["bbox"]
                string += (
                    f'(maparea "" "{_escape_text(bbox["text"])}"'
                    f" (rect {x_1} {cast('int', height) - y_2} {x_2 - x_1} {y_2 - y_1})"
                    f" (hilite #{ANNOTATION_COLOR}) (xor))\n"
                )

        return string

    def from_djvu_ann(self, djvuann: str, imagew: int, imageh: int) -> None:
        """Create bboxtree from djvu annotation layer."""
        self.bbox_tree.append(
            {
                "type": "page",
                "bbox": [
                    0,
                    0,
                    imagew,
                    imageh,
                ],
                "depth": 0,
            }
        )
        for line in re.split(r"\n", djvuann):
            if line == "":
                continue
            regex = re.search(
                rf"""[(]maparea\s+\".*\" # url
\s+\"(.*)\" # text field enclosed in inverted commas
\s+[(]rect\s+{BBOX_REGEX}[)] # bounding box
\s+{HILITE_REGEX} # highlight color
[)]""",
                line,
                re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
            if regex:
                self.bbox_tree.append(
                    {
                        "type": "word",
                        "depth": 1,
                        "text": regex.group(1),
                        "bbox": [
                            int(regex.group(2)),
                            imageh - int(regex.group(3)) - int(regex.group(5)),
                            int(regex.group(2)) + int(regex.group(4)),
                            imageh - int(regex.group(3)),
                        ],
                    }
                )

            else:
                msg = f"Error parsing djvu annotation '{line}'"
                raise ValueError(msg)

    def to_text(self) -> str:
        """Escape backslashes and inverted commas, return as plain text."""
        string = ""
        for bbox in self.each_bbox():
            if string != "" and bbox["type"] == "para":
                string += "\n\n"

            if "text" in bbox:
                string += bbox["text"] + " "

        # squash whitespace at the end of any line
        return re.sub(
            r"[ ]+$", r"", string, flags=re.MULTILINE | re.DOTALL | re.VERBOSE
        )

    def from_djvu_txt(self, djvutext: str) -> None:
        """Create bboxtree from djvu text layer."""
        height = None
        depth = 0
        for line in re.split(r"\n", djvutext):
            if line == "":
                continue
            regex = re.search(
                rf"^\s*([(]+)(\w+)\s+{BBOX_REGEX}(.*?)([)]*)$",
                line,
                re.MULTILINE | re.DOTALL | re.VERBOSE,
            )
            if regex:
                bbox = {}
                depth += len(regex.group(1))
                bbox["depth"] = depth - 1
                bbox["type"] = regex.group(2)
                if regex.group(2) == "page":
                    height = int(regex.group(6))
                bbox["bbox"] = [
                    int(regex.group(3)),
                    cast("int", height) - int(regex.group(6)),
                    int(regex.group(5)),
                    cast("int", height) - int(regex.group(4)),
                ]
                text = regex.group(7)
                if regex.group(8):
                    depth -= len(regex.group(8))
                regex = re.search(
                    r'^\s*"(.*)"\s*\Z', text, re.MULTILINE | re.DOTALL | re.VERBOSE
                )
                if regex:
                    bbox["text"] = unescape_utf8(regex.group(1))

                self.bbox_tree.append(bbox)

            else:
                msg = f"Error parsing djvu line '{line}'"
                raise ValueError(msg)

    def from_pdftotext(
        self,
        text: str,
        resolution: tuple[float, float],
        image_size: tuple[float, float],
    ) -> None:
        """Create bboxtree from PDF text layer."""
        if not re.search(
            r"<body>[\s\S]*<\/body>", text, re.MULTILINE | re.DOTALL | re.VERBOSE
        ):
            return
        box_tree = _pdftotext2boxes(text, resolution, image_size)
        _prune_empty_branches(box_tree)
        if box_tree:
            self._walk_bboxes(box_tree[0])

    def to_hocr(self) -> str:
        """Write the bboxtree as an HOCR string."""
        string = HOCR_HEADER + "\n"
        prev_depth, tags = -1, []
        for bbox in _hocr_with_containers(list(self.each_bbox())):
            sub_string, prev_depth = _bbox_to_hocr(bbox, prev_depth, tags)
            string += sub_string

        if self.bbox_tree:
            string += "</" + (tags.pop() if tags else "") + ">\n"
        prev_depth -= 1
        while prev_depth >= 0:
            string += (
                " " * (2 + prev_depth) + "</" + (tags.pop() if tags else "") + ">\n"
            )
            prev_depth -= 1

        string += " </body>\n</html>\n"
        return cast("str", (string))

    def rotate(self, angle: int) -> Bboxtree:
        """Rotate the bboxtree by a PIL-style quarter turn.

        ``angle`` uses PIL's sign convention: positive angles rotate
        anticlockwise. A rotated baseline cannot be represented by the
        canvas's horizontal-baseline model, so it is dropped.
        """
        normalised = angle % 360
        if normalised not in (0, _90_DEGREES, _180_DEGREES, _270_DEGREES):
            msg = f"Unsupported rotation angle: {angle}"
            raise ValueError(msg)
        if normalised == 0 or not self.bbox_tree:
            return self

        _x_1, _y_1, width, height = cast("BBox", self.bbox_tree[0])["bbox"]
        for bbox in self.each_bbox():
            x_1, y_1, x_2, y_2 = bbox["bbox"]
            if normalised == _90_DEGREES:
                bbox["bbox"] = [y_1, width - x_2, y_2, width - x_1]
            elif normalised == _180_DEGREES:
                bbox["bbox"] = [width - x_2, height - y_2, width - x_1, height - y_1]
            else:
                bbox["bbox"] = [height - y_2, x_1, height - y_1, x_2]

            if "textangle" in bbox:
                textangle = (bbox["textangle"] + normalised) % 360
                if textangle:
                    bbox["textangle"] = textangle
                else:
                    del bbox["textangle"]
            bbox.pop("baseline", None)

        return self

    def crop(self, left: int, top: int, width: int, height: int) -> Bboxtree:
        """Crop bboxtree."""
        i = 0
        while i < len(self.bbox_tree):
            bbox = self.bbox_tree[i]
            text_x1, text_y1, text_x2, text_y2 = bbox["bbox"]
            text_x1, text_x2 = _crop_axis(text_x1, text_x2, left, left + width)
            text_y1, text_y2 = _crop_axis(text_y1, text_y2, top, top + height)

            # cropped outside box, so remove box
            if (text_x1 is None) or (text_y1 is None):
                del self.bbox_tree[i]
                continue

            # update box
            bbox["bbox"] = [text_x1, text_y1, text_x2, text_y2]
            i += 1

        return self

    def _walk_bboxes(self, bbox: BBox, depth: int = 0) -> None:
        """Walk the tree, executing the callback on each bounding box."""
        bbox["depth"] = depth
        depth += 1
        flatten_tree(bbox, self.bbox_tree)

        if "contents" in bbox:
            for child in bbox["contents"]:
                self._walk_bboxes(child, depth)


class HOCRParser(HTMLParser):
    """parser for HOCR string."""

    def __init__(self) -> None:
        """Initialise HOCRParser."""
        super().__init__()
        self.boxes = []
        self.stack = []
        self.data: dict[str, object] = {}

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Handle starttag."""
        token = dict(attrs)
        if "class" in token and "title" in token:
            self._process_token(token)

        # pick up previous pointer
        # so that unknown tags don't break the chain
        elif self.stack:
            self.data = self.stack[-1]

        self._parse_style(tag)

        # put the new data point on the stack
        self.stack.append(self.data)

    def _process_token(self, token: dict[str, str | None]) -> None:
        """Process a token carrying hOCR class and title attributes."""
        self._parse_title(cast("str", token["title"]))
        self._parse_class(cast("str", token["class"]))

        # pick up previous pointer to add style
        if "type" not in self.data:
            self.data = self.stack[-1]

        if "type" not in self.data:
            return

        # put information xocr_word information in parent ocr_word
        if self.data["type"] == "word" and self.stack[-1]["type"] == "word":
            for key in self.data:
                if key not in self.stack[-1]:
                    self.stack[-1][key] = self.data[key]

            # pick up previous pointer to add any later text
            self.data = self.stack[-1]

        else:
            self._migrate_to_parent(token)

    def _migrate_to_parent(self, token: dict[str, str | None]) -> None:
        """Adopt the current data point into the previous one's contents."""
        if "id" in token:
            self.data["id"] = token["id"]

        # if we have previous data, add the new data to the
        # contents of the previous data point
        if self.stack and self.data != self.stack[-1] and "bbox" in self.data:
            if "contents" not in self.stack[-1]:
                self.stack[-1]["contents"] = []
            cast("list[object]", self.stack[-1]["contents"]).append(self.data)

    def _parse_style(self, tag: str) -> None:
        if self.data and tag in ["strong", "em"]:
            if "style" not in self.data:
                self.data["style"] = []
            cast("list[str]", self.data["style"]).append(tag)

    def _parse_title(self, title: str) -> None:
        data: dict[str, object] = {}

        regex = re.search(
            rf"\bbbox\s+{BBOX_REGEX}", title, re.MULTILINE | re.DOTALL | re.VERBOSE
        )
        if (
            regex
            and regex.group(1) != regex.group(3)
            and regex.group(2) != regex.group(4)
        ):
            data["bbox"] = [
                int(regex.group(1)),
                int(regex.group(2)),
                int(regex.group(3)),
                int(regex.group(4)),
            ]

        regex = re.search(
            r"\btextangle\s+(\d+)", title, re.MULTILINE | re.DOTALL | re.VERBOSE
        )
        if regex:
            data["textangle"] = int(regex.group(1))
        regex = re.search(
            r"\bx_wconf\s+(-?\d+)", title, re.MULTILINE | re.DOTALL | re.VERBOSE
        )
        if regex:
            data["confidence"] = int(regex.group(1))
        regex = re.search(
            r"\bbaseline\s+((?:-?\d+(?:[.]\d+)?\s+)*-?\d+)",
            title,
            re.MULTILINE | re.DOTALL | re.VERBOSE,
        )
        if regex:
            values = re.split(r"\s+", regex.group(1))
            for i, value in enumerate(values):
                if str(float(value)) == value:
                    values[i] = float(value)
                else:
                    values[i] = int(value)

            # make sure we at least have 2 coefficients
            if len(values) < MIN_BASELINE_COEFFICIENTS:
                values.insert(0, 0)
            data["baseline"] = values

        # extract font metrics
        for key, pattern in [
            ("x_size", r"\bx_size\s+([\d.]+)"),
            ("x_height", r"\bx_height\s+([\d.]+)"),
            ("x_ascenders", r"\bx_ascenders\s+([\d.]+)"),
            ("x_descenders", r"\bx_descenders\s+([\d.]+)"),
            ("x_fsize", r"\bx_fsize\s+([\d.]+)"),
        ]:
            regex = re.search(pattern, title, re.MULTILINE | re.DOTALL | re.VERBOSE)
            if regex:
                data[key] = float(regex.group(1))

        self.data = data

    def _parse_class(self, class_name: str) -> None:
        parts = re.split("_", class_name)
        if len(parts) == CLASS_NAME_PARTS:
            parts[1] = parts[1].replace("carea", "column").replace("par", "para")
            if parts[1] in [
                "page",
                "header",
                "footer",
                "caption",
                "column",
                "para",
                "line",
                "word",
            ]:
                self.data["type"] = parts[1]
                if parts[1] == "page":
                    self.boxes.append(self.data)

    @override
    def handle_endtag(self, tag: str) -> None:
        """Handle endtag."""
        del tag
        if self.stack:
            self.data = self.stack.pop()

    @override
    def handle_data(self, data: str) -> None:
        """Handle data."""
        data = data.rstrip()
        if data != "":
            self.data["text"] = data


def _hocr2boxes(hocr: str) -> list[BBox]:

    parser = HOCRParser()
    parser.feed(hocr)
    return cast("list[BBox]", (parser.boxes))


def is_empty_branch(*, has_text: bool, has_descendants: bool) -> bool:
    """Return True when a layer box carries neither text nor descendants.

    This is the single definition of "empty" for a layer box. It is used both
    when parsing hOCR, where a box is a dict that may hold ``text`` or
    ``contents``, and when deleting a word from the canvas, where the same rule
    is applied to the scene graph.
    """
    return not (has_text or has_descendants)


def _prune_empty_branches(boxes: list[BBox]) -> None:
    i = 0
    while i < len(boxes):
        child = boxes[i]
        if "contents" in child:
            _prune_empty_branches(child["contents"])
            if len(child["contents"]) == 0:
                del child["contents"]

        if is_empty_branch(
            has_text="text" in child, has_descendants="contents" in child
        ):
            del boxes[i]
        else:
            i += 1


def _escape_text(txt: str) -> str:

    txt = re.sub(r"\\", r"\\\\", txt, flags=re.MULTILINE | re.DOTALL | re.VERBOSE)
    return re.sub(r"\"", r"\\\\\"", txt, flags=re.MULTILINE | re.DOTALL | re.VERBOSE)


class PDFTextParser(HTMLParser):
    """parser for HTML string for PDF text layer."""

    def __init__(
        self,
        resolution: tuple[float, float],
        image_size: tuple[float, float],
    ) -> None:
        """Initialise PDFTextParser."""
        super().__init__()
        self.boxes = []
        self.stack = []
        self.data: dict[str, object] = {}
        self.resolution = resolution
        self.image_size = image_size
        self.x_offset = 0

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Handle starttag."""
        token = dict(attrs)
        if tag == "page":
            self.data["type"] = tag
            if "width" in token and "height" in token:
                width = scale(float(cast("str", token["width"])), self.resolution[0])
                height = scale(float(cast("str", token["height"])), self.resolution[1])

                # if we have a double-width page, assume the image is on the
                # left and the text on the right.
                if width == 2 * self.image_size[0] and height == self.image_size[1]:
                    self.x_offset = self.image_size[0]

                self.data["bbox"] = [0, 0, width - self.x_offset, height]

                self.boxes.append(self.data)

        elif tag == "word":
            self.data = {}
            self.data["type"] = tag
            self.data["bbox"] = [
                scale(float(cast("str", token["xmin"])), self.resolution[0])
                - self.x_offset,
                scale(float(cast("str", token["ymin"])), self.resolution[1]),
                scale(float(cast("str", token["xmax"])), self.resolution[0])
                - self.x_offset,
                scale(float(cast("str", token["ymax"])), self.resolution[1]),
            ]

        # if we have previous data, add the new data to the
        # contents of the previous data point
        if self.stack and self.data != self.stack[-1] and "bbox" in self.data:
            if "contents" not in self.stack[-1]:
                self.stack[-1]["contents"] = []
            self.stack[-1]["contents"].append(self.data)

        # put the new data point on the stack
        if "bbox" in self.data:
            self.stack.append(self.data)

    @override
    def handle_endtag(self, tag: str) -> None:
        """Handle endtag."""
        del tag
        if self.stack:
            self.data = self.stack.pop()

    @override
    def handle_data(self, data: str) -> None:
        """Handle data."""
        data = data.rstrip()
        if "type" in self.data and data != "":
            self.data["text"] = data


def _pdftotext2boxes(
    text: str, resolution: tuple[float, float], image_size: tuple[float, float]
) -> list[BBox]:
    parser = PDFTextParser(resolution, image_size)
    parser.feed(text)
    return cast("list[BBox]", (parser.boxes))


def scale(value: float, resolution: float) -> int:
    """Convert the given value from mm to pixels."""
    return int(value * resolution // POINTS_PER_INCH + HALF)


def _hocr_with_containers(bboxes: list[BBox]) -> list[BBox]:
    """Return a bbox list whose words/lines are wrapped in para containers.

    ocrmypdf's text-layer renderer only walks ``ocr_par`` children, so any
    word or line that is not already nested inside a paragraph must be given a
    synthetic ``para`` (and, for bare words, ``line``) container.  This applies
    even when the tree already contains paragraphs from OCR: a word the user
    added outside those paragraphs would otherwise be left bare and dropped by
    the renderer.
    """
    if not bboxes:
        return bboxes

    root: BBox = {"type": "root", "depth": -1, "contents": []}
    stack: list[BBox] = [root]
    for bbox in bboxes:
        while stack[-1]["depth"] != bbox["depth"] - 1:
            stack.pop()
        node: BBox = cast(
            "BBox",
            {k: v for k, v in bbox.items() if k != "contents"},
        )
        node["contents"] = []
        stack[-1]["contents"].append(node)
        stack.append(node)

    _ensure_hocr_containers(root)
    _normalise_textangles(root)
    result: list[BBox] = []
    for child in root["contents"]:
        _flatten_nested(child, result)
    return result


def _normalise_textangles(node: BBox, inherited_angle: int = 0) -> list[BBox]:
    """Move effective text angles onto line-like containers.

    OCRmyPDF reads ``textangle`` only from line-level elements.  Fold each
    word's own angle and its inherited angles into the enclosing line, clear
    the angle from the word and non-line ancestors, and split a line whose
    words have different effective angles into one line per angle.
    """
    own_angle = node.get("textangle", 0)
    effective_angle = (inherited_angle + own_angle) % 360

    if node["type"] in LINE_LIKE_TYPES:
        return _normalise_line(node, inherited_angle)

    node.pop("textangle", None)
    normalised: list[BBox] = []
    for child in node.get("contents", []):
        normalised.extend(_normalise_textangles(child, effective_angle))
    node["contents"] = normalised
    return [node]


def _normalise_line(node: BBox, inherited_angle: int) -> list[BBox]:
    """Normalise one line-like node, splitting it by effective word angle."""
    line_angle = (inherited_angle + node.get("textangle", 0)) % 360
    had_textangle = "textangle" in node
    node.pop("textangle", None)
    children = node.get("contents", [])
    words = [child for child in children if child["type"] == "word"]

    if not words:
        _set_textangle(node, line_angle, keep_zero=had_textangle)
        return [node]

    groups: dict[int, list[BBox]] = {}
    for word in words:
        angle = (line_angle + word.get("textangle", 0)) % 360
        word.pop("textangle", None)
        groups.setdefault(angle, []).append(word)

    if len(groups) == 1:
        angle = next(iter(groups))
        node["contents"] = words
        _set_textangle(node, angle, keep_zero=had_textangle)
        return [node]

    metadata_angle = line_angle if line_angle in groups else next(iter(groups))
    lines: list[BBox] = []
    for angle, group in groups.items():
        line = node if angle == metadata_angle else {"type": "line"}
        line["contents"] = group
        line["bbox"] = _union_bbox(group)
        _set_textangle(line, angle, keep_zero=had_textangle and angle == metadata_angle)
        lines.append(line)
    return lines


def _set_textangle(node: BBox, angle: int, *, keep_zero: bool = False) -> None:
    """Write an angle to a node, preserving an explicit zero when requested."""
    if angle or keep_zero:
        node["textangle"] = angle
    else:
        node.pop("textangle", None)


def _make_synthetic_line(group: list[BBox]) -> BBox:
    """Return a synthetic line wrapping the given words."""
    line: BBox = {"type": "line", "contents": group}
    group_boxes = [word for word in group if "bbox" in word]
    if group_boxes:
        line["bbox"] = _union_bbox(group_boxes)
    return line


def _wrap_bare_words_in_lines(children: list[BBox]) -> list[BBox]:
    """Replace runs of bare word children with synthetic line nodes.

    Existing non-word children, including OCR lines, keep their position and
    remain untouched. Wrapping the words in place preserves document order.
    """
    wrapped: list[BBox] = []
    pending: list[BBox] = []
    for child in children:
        if child["type"] == "word":
            pending.append(child)
            continue
        if pending:
            wrapped.extend(
                _make_synthetic_line(group)
                for group in _group_words_into_lines(pending)
            )
            pending = []
        wrapped.append(child)
    if pending:
        wrapped.extend(
            _make_synthetic_line(group) for group in _group_words_into_lines(pending)
        )
    return wrapped


def _ensure_hocr_containers(node: BBox) -> None:
    """Recursively wrap word/line children of a node in a synthetic para.

    ``line`` and the other line-level containers (``header``, ``footer``,
    ``caption``) already group their words and must be left untouched, whether
    they sit under a ``para`` or directly under a ``page``/``carea``.

    A ``para`` can also contain bare words when the user adds a word inside the
    paragraph's bounding box but outside any of its lines. Those words need a
    synthetic ``line`` directly under the existing ``para``; creating a
    synthetic ``para`` there would nest paragraphs and still leave the words
    invisible to the PDF text-layer renderer.
    """
    if node["type"] == "para":
        node["contents"] = _wrap_bare_words_in_lines(node.get("contents", []))
        for child in node["contents"]:
            _ensure_hocr_containers(child)
        return
    if node["type"] in ("word", "line", "header", "footer", "caption"):
        return
    children = node.get("contents", [])
    wrap = [c for c in children if c["type"] in ("word", "line")]
    if not wrap:
        for child in children:
            _ensure_hocr_containers(child)
        return

    para: BBox = {"type": "para", "contents": []}
    words = [c for c in wrap if c["type"] == "word"]
    for child in wrap:
        if child["type"] == "line":
            para["contents"].append(child)
    para["contents"].extend(
        _make_synthetic_line(group) for group in _group_words_into_lines(words)
    )

    para_boxes = [c for c in para["contents"] if "bbox" in c]
    if para_boxes:
        para["bbox"] = _union_bbox(para_boxes)
    node["contents"] = [para] + [c for c in children if c not in wrap]
    _ensure_hocr_containers(para)


def _group_words_into_lines(words: list[BBox]) -> list[list[BBox]]:
    """Group consecutive words into lines by vertical position.

    A candidate joins the current line only when the distance between their
    vertical centres is within a tolerance derived from the *smaller* of the
    two words. Using the global maximum height instead would let one tall
    word (such as a rotated slice) widen the tolerance enough to pull short
    words from other rows into the same line; the synthetic line's bounding
    box then feeds the renderer's font size, so those words would be drawn
    at the tall word's scale.
    """
    if not words:
        return []
    lines: list[list[BBox]] = []
    current = [words[0]]
    for word in words[1:]:
        previous = current[-1]
        tolerance = min(_height(previous), _height(word)) * 0.6 or 1.0
        if abs(_y_center(word) - _y_center(previous)) <= tolerance:
            current.append(word)
        else:
            lines.append(current)
            current = [word]
    lines.append(current)
    return lines


def _height(bbox: BBox) -> int:
    """Return the height of a bbox."""
    return bbox["bbox"][3] - bbox["bbox"][1]


def _y_center(bbox: BBox) -> float:
    """Return the vertical centre of a bbox."""
    return (bbox["bbox"][1] + bbox["bbox"][3]) / 2.0


def _union_bbox(bboxes: list[BBox]) -> list[int]:
    """Return the bounding box that encloses the given bboxes."""
    left = min(b["bbox"][0] for b in bboxes)
    top = min(b["bbox"][1] for b in bboxes)
    right = max(b["bbox"][2] for b in bboxes)
    bottom = max(b["bbox"][3] for b in bboxes)
    return [left, top, right, bottom]


def _flatten_nested(node: BBox, out: list[BBox], depth: int = 0) -> None:
    """Flatten a nested bbox tree into a depth-annotated flat list."""
    out.append(
        cast(
            "BBox",
            {k: v for k, v in node.items() if k != "contents"} | {"depth": depth},
        )
    )
    for child in node.get("contents", []):
        _flatten_nested(child, out, depth + 1)


def _bbox_to_hocr(bbox: BBox, prev_depth: int, tags: list[str]) -> tuple[str, int]:

    string = ""
    while prev_depth >= bbox["depth"] and len(tags):
        if string:
            string += " " * (2 + prev_depth)
        string += "</" + tags.pop() + ">\n"
        prev_depth -= 1
    if prev_depth > -1 and not (string and string[-1] == "\n"):
        string += "\n"

    open_tag, tag = _hocr_open_tag(bbox)
    string += open_tag
    tags.append(tag)
    return string, int(bbox["depth"])


def _hocr_open_tag(bbox: BBox) -> tuple[str, str]:
    x_1, y_1, x_2, y_2 = bbox["bbox"]
    bbox_type = "ocr_" + bbox["type"]
    tag = "span"
    if bbox["type"] == "page":
        tag = "div"
    elif re.search(r"^(?:carea|column)$", str(bbox["type"])):
        bbox_type = "ocr_carea"
        tag = "div"
    elif bbox["type"] == "para":
        bbox_type = "ocr_par"
        tag = "p"
    elif bbox["type"] == "word":
        bbox_type = "ocrx_word"

    string = " " * (2 + bbox["depth"]) + f"<{tag} class='{bbox_type}'"
    if "id" in bbox:
        string += f" id='{bbox['id']}'"
    string += f" title='bbox {x_1} {y_1} {x_2} {y_2}"
    if "baseline" in bbox:
        string += "; baseline " + " ".join([str(x) for x in bbox["baseline"]])

    if "textangle" in bbox:
        string += f"; textangle {bbox['textangle']}"

    if "confidence" in bbox:
        string += f"; x_wconf {bbox['confidence']}"

    string += "'>"
    string += _text2hocr(bbox)
    return string, tag


def _text2hocr(bbox: BBox) -> str:
    string = ""
    if "text" in bbox:
        if "style" in bbox:
            for style in bbox["style"]:
                string += f"<{style}>"

        string += html.escape(bbox["text"])

        if "style" in bbox:
            for style in reversed(bbox["style"]):
                string += f"</{style}>"
    return string


def _crop_axis(
    text1: int, text2: int, crop1: int, crop2: int
) -> tuple[int | None, int | None]:

    if text1 > crop2 or text2 < crop1:
        return None, None

    # Clamp the box to the crop window. A box touching an edge keeps a
    # zero-width span there instead of being dropped.
    return max(text1, crop1) - crop1, min(text2, crop2) - crop1
