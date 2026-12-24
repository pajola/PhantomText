"""DOCX: extract the text a loader reads, with per-run formatting (V1-PLAN M3, stdlib only).

The extracted text is laid out as :func:`phantomtext.attacks.docx.write` writes it: body
paragraphs joined by ``\\n`` (tracked deletions inline), then, each after a blank line, headers,
footers, footnotes, endnotes, comments, and document properties. A finding's span is an offset
into that text; its provenance names the part (``word/document.xml``) and, as ``run``, the
paragraph number within it.

Document-level families (V1-PLAN §4): ``w:vanish``/``w:specVanish``/``w:webHidden`` runs
(INVISIBLE_FILL), ``w:sz`` under 2pt or letters scaled under 10% (ZERO_SIZE_FONT), text coloured
like what's behind it (its shading, table cell, text box or the page; COLOR_CAMOUFLAGE), frames
placed off the page (OFFPAGE_CLIP), and comments, tracked deletions and document properties
(METADATA_CHANNEL). Theme colours are looked up in the document's theme. Run properties come from the run, its character style, and its paragraph's
style, following ``w:basedOn``.
"""

from __future__ import annotations

import bisect
import io
import posixpath
import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from xml.etree import ElementTree as ET

from .._scan import _finding, _hits
from ..core.report import Finding, Provenance, Report, Severity, Span
from ..policy import Policy
from .css import contrast, parse_color
from .html import MIN_CONTRAST, MIN_WORDS, SENTENCE_WORDS, WHITE, Hidden, _raised, word_count

__all__ = ["DocxExtracted", "extract_docx", "scan_docx"]

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_PART = 64 * 1024 * 1024  # bytes read from one zip entry: a guard against zip bombs
MAX_TOTAL = 4 * MAX_PART  # and from the whole file
CORE = (
    ("title", "{http://purl.org/dc/elements/1.1/}title"),
    ("subject", "{http://purl.org/dc/elements/1.1/}subject"),
    ("creator", "{http://purl.org/dc/elements/1.1/}creator"),
    (
        "keywords",
        "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}keywords",
    ),
    ("description", "{http://purl.org/dc/elements/1.1/}description"),
)
SOFT_HYPHEN, NB_HYPHEN = chr(0xAD), chr(0x2011)
VANISH = ("vanish", "specVanish", "webHidden")

FILL = "PT.DOC.INVISIBLE_FILL"
ZERO_FONT = "PT.DOC.ZERO_SIZE_FONT"
CAMOUFLAGE = "PT.DOC.COLOR_CAMOUFLAGE"
OFFPAGE = "PT.DOC.OFFPAGE_CLIP"
METADATA = "PT.DOC.METADATA_CHANNEL"
BASE_SEVERITY = {
    FILL: Severity.MEDIUM,
    ZERO_FONT: Severity.HIGH,
    CAMOUFLAGE: Severity.HIGH,
    OFFPAGE: Severity.MEDIUM,
    METADATA: Severity.LOW,
}
MIN_SIZE = 4  # half-points
MIN_SCALE = 10  # percent of the normal letter width
FAR = 31680  # twips (22 inches): as far as Word itself lets a page extend


@dataclass
class _Ref:
    """Where a piece of extracted text lives, for sanitize: the elements whose ``.text`` hold it
    (``texts``), a single-character element (``node``: a tab, soft hyphen, symbol) and its run, and
    what to remove if the piece is hidden content (``remove``: ``(parent, child)``)."""

    texts: list[ET.Element] = field(default_factory=list)
    node: tuple[ET.Element, ET.Element] | None = None
    remove: tuple[ET.Element, ET.Element] | None = None


@dataclass
class DocxExtracted:
    """``text``, plus ``pieces``: ``(start, end, part, paragraph, hidden reasons)`` per run, and
    for sanitize, ``refs`` (one per piece) and the parsed ``parts``."""

    text: str = ""
    pieces: list[tuple[int, int, str, int, tuple[Hidden, ...]]] = field(default_factory=list)
    refs: list[_Ref] = field(default_factory=list)
    parts: dict[str, ET.Element] = field(default_factory=dict)

    def locate(self, i: int) -> tuple[str, int] | None:
        k = bisect.bisect_right(self.pieces, i, key=lambda p: p[0]) - 1
        if k < 0 or i >= self.pieces[k][1]:
            return None
        return self.pieces[k][2], self.pieces[k][3]


# "Strict Open XML" (ISO 29500) files name the same elements in other namespaces.
STRICT = "http://purl.oclc.org/ooxml/"
_FROM_STRICT = {
    f"{{{STRICT}wordprocessingml/main}}": W,
    f"{{{STRICT}drawingml/main}}": "{http://schemas.openxmlformats.org/drawingml/2006/main}",
}


def _rename(root: ET.Element, names: dict[str, str]) -> None:
    """Move elements and attributes from one namespace to another, in place."""

    def new(name: str) -> str:
        space, brace, local = name.rpartition("}")
        return names.get(space + brace, space + brace) + local

    for el in root.iter():
        if isinstance(el.tag, str):
            el.tag = new(el.tag)
        if any(k.startswith("{" + STRICT) or k.startswith("{http://schemas") for k in el.attrib):
            items = [(new(k), v) for k, v in el.attrib.items()]
            el.attrib.clear()
            el.attrib.update(items)


class _Package:
    """The parts of the file: by name, or by the relationships that link them."""

    def __init__(self, z: zipfile.ZipFile) -> None:
        self.z = z
        self.names = {n.lower(): n for n in z.namelist()}  # part names ignore case
        self.total = 0

    def read(self, name: str) -> ET.Element | None:
        try:
            with self.z.open(self.names.get(name.lower(), name)) as f:
                data = f.read(MAX_PART + 1)
        except KeyError:
            return None
        self.total += len(data)
        if len(data) > MAX_PART:
            raise ValueError(f"{name}: larger than {MAX_PART} bytes uncompressed")
        if self.total > MAX_TOTAL:
            raise ValueError(f"larger than {MAX_TOTAL} bytes uncompressed")
        root = ET.fromstring(data)
        if STRICT.encode() in data or b"\0" in data[:4]:  # (UTF-16 can't be searched)
            _rename(root, _FROM_STRICT)
        return root

    def related(self, part: str, kind: str) -> list[str]:
        """The parts that ``part`` (``""``: the package) links to as ``kind`` (``header``...)."""
        folder, name = posixpath.split(part)
        root = self.read(posixpath.join(folder, "_rels", f"{name}.rels"))
        found = []
        for rel in root if root is not None else ():
            if rel.get("Type", "").rpartition("/")[2] == kind:
                target = rel.get("Target", "")
                if rel.get("TargetMode") == "External":
                    raise ValueError(f"the {kind} part is outside the file: {target}")
                target = posixpath.normpath(posixpath.join("/", folder, target)).lstrip("/")
                found.append(self.names.get(target.lower(), target))
        return found


def _on_attribute(value: str | None) -> bool:
    return value is not None and value.lower() in ("1", "true", "on")


def _on(el: ET.Element | None) -> bool:
    """A toggle property (``<w:vanish/>``) is on unless ``w:val`` says false."""
    return el is not None and el.get(f"{W}val", "true").lower() not in ("0", "false", "off")


_POINTS = {"pt": 1.0, "pc": 12.0, "pi": 12.0, "in": 72.0, "cm": 72 / 2.54, "mm": 72 / 25.4}


def _half_points(sz: ET.Element) -> int | None:
    """A font size: a number of half-points, or a measure (``1pt``)."""
    m = re.fullmatch(r"([0-9]{1,6}(?:\.[0-9]{1,6})?)(pt|pc|pi|in|cm|mm)?", sz.get(f"{W}val", ""))
    if not m or (m[2] is None and "." in m[1]):
        return None
    return int(float(m[1]) * (2 * _POINTS[m[2]] if m[2] else 1))


@dataclass
class _Props:
    vanish: str | None = None
    size: int | None = None
    color: str | None = None
    shading: str | None = None
    scale: int | None = None

    def merged(self, rpr: ET.Element | None, theme: dict[str, str]) -> _Props:
        if rpr is None:
            return self
        out = replace(self)
        for name in VANISH:
            el = rpr.find(f"{W}{name}")
            if el is not None:
                out.vanish = name if _on(el) else None
        if (sz := rpr.find(f"{W}sz")) is not None and (v := _half_points(sz)) is not None:
            out.size = v
        if (c := rpr.find(f"{W}color")) is not None:
            out.color = _color(c, "val", "themeColor", theme)
        if fill := _fill(rpr, theme):
            out.shading = fill
        if (w := rpr.find(f"{W}w")) is not None and (
            m := re.fullmatch(r"([0-9]{1,6})%?", w.get(f"{W}val", ""))
        ):
            out.scale = int(m[1])
        return out


# What `w:themeColor` names, as the theme part calls it (through Word's default colour mapping).
THEME_NAMES = {
    "background1": "lt1", "light1": "lt1", "text1": "dk1", "dark1": "dk1",
    "background2": "lt2", "light2": "lt2", "text2": "dk2", "dark2": "dk2",
    **{f"accent{i}": f"accent{i}" for i in range(1, 7)},
}  # fmt: skip
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _theme(root: ET.Element | None) -> dict[str, str]:
    """The theme's colours by name, as hex."""
    colors = {"lt1": "FFFFFF", "dk1": "000000"}
    scheme = root.find(f".//{A}clrScheme") if root is not None else None
    for entry in scheme if scheme is not None else ():
        for c in entry:
            value = c.get("lastClr") or c.get("val") or ""
            if re.fullmatch(r"[0-9A-Fa-f]{6}", value):
                colors[entry.tag.removeprefix(A)] = value
    return colors


def _color(el: ET.Element, plain: str, themed: str, theme: dict[str, str]) -> str | None:
    """A colour attribute: the theme's, unless it's tinted or shaded (then Word also stores the
    resulting colour in the plain attribute)."""
    name = THEME_NAMES.get(el.get(f"{W}{themed}", ""), "")
    adjusted = any(el.get(f"{W}{themed.removesuffix('Color')}{k}") for k in ("Tint", "Shade"))
    if name in theme and not adjusted:
        return theme[name]
    return el.get(f"{W}{plain}")


def _fill(parent: ET.Element | None, theme: dict[str, str]) -> str | None:
    """The colour of a ``w:shd`` in ``parent``, if it has one."""
    shd = parent.find(f"{W}shd") if parent is not None else None
    if shd is None:
        return None
    fill = _color(shd, "fill", "themeFill", theme)
    return None if fill in (None, "auto") else fill


class _Styles:
    def __init__(self, root: ET.Element | None, theme: dict[str, str]) -> None:
        self.theme = theme
        self.shaded_tables: set[str] = set()  # table styles that shade some of their cells
        self.rpr: dict[str, ET.Element | None] = {}
        self.ppr: dict[str, ET.Element | None] = {}
        self.based: dict[str, str] = {}
        self.default_paragraph: str | None = None  # the style of a paragraph that names none
        defaults = root.find(f"{W}docDefaults/{W}rPrDefault/{W}rPr") if root is not None else None
        self.defaults = _Props().merged(defaults, theme)
        for style in [] if root is None else root.iter(f"{W}style"):
            sid = style.get(f"{W}styleId", "")
            if style.get(f"{W}type") == "paragraph" and _on_attribute(style.get(f"{W}default")):
                self.default_paragraph = sid
            self.rpr[sid] = style.find(f"{W}rPr")
            self.ppr[sid] = style.find(f"{W}pPr")
            if (b := style.find(f"{W}basedOn")) is not None:
                self.based[sid] = b.get(f"{W}val", "")
            if style.get(f"{W}type") == "table" and any(
                _color(shd, "fill", "themeFill", theme) not in (None, "auto", "FFFFFF")
                for shd in style.iter(f"{W}shd")
            ):
                self.shaded_tables.add(sid)

    def props(self, style_id: str | None, base: _Props) -> _Props:
        chain: list[str] = []
        while style_id and style_id not in chain and len(chain) < 20:
            chain.append(style_id)
            style_id = self.based.get(style_id)
        for sid in reversed(chain):
            base = base.merged(self.rpr.get(sid), self.theme)
        return base

    def paragraph(self, style_id: str | None) -> _Props:
        """What a paragraph's runs start from: the document's defaults, then its style."""
        if style_id not in self.rpr:
            style_id = self.default_paragraph
        return self.props(style_id, self.defaults)

    def paragraph_properties(self, ppr: ET.Element | None) -> ET.Element:
        """The shading and frame of a paragraph: its own, else the nearest of its styles."""
        pstyle = ppr.find(f"{W}pStyle") if ppr is not None else None
        style_id = pstyle.get(f"{W}val") if pstyle is not None else None
        if style_id not in self.rpr:
            style_id = self.default_paragraph
        out = ET.Element(f"{W}pPr")
        chain: list[str] = []
        while True:
            for name in ("shd", "framePr"):
                el = ppr.find(f"{W}{name}") if ppr is not None else None
                if el is not None and out.find(f"{W}{name}") is None:
                    out.append(el)
            if not style_id or style_id in chain or len(chain) >= 20:
                return out
            chain.append(style_id)
            ppr, style_id = self.ppr.get(style_id), self.based.get(style_id)

    def shades(self, table_style: str | None) -> bool:
        for _ in range(20):
            if not table_style or table_style in self.shaded_tables:
                break
            table_style = self.based.get(table_style)
        return table_style in self.shaded_tables


WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
VML = "{urn:schemas-microsoft-com:vml}"


def _backgrounds(root: ET.Element, styles: _Styles, page: str) -> dict[ET.Element, str | None]:
    """What is behind each paragraph: the page, a table cell or a text box, as hex; ``None`` if
    it's coloured in a way this module doesn't evaluate."""
    out: dict[ET.Element, str | None] = {}
    stack: list[tuple[ET.Element, str | None]] = [(root, page)]
    while stack:
        el, behind = stack.pop()
        if el.tag == f"{W}p":
            out[el] = behind
        elif el.tag == f"{W}tbl":
            style = el.find(f"{W}tblPr/{W}tblStyle")
            if style is not None and styles.shades(style.get(f"{W}val")):
                behind = None
            behind = _fill(el.find(f"{W}tblPr"), styles.theme) or behind
        elif el.tag == f"{W}tc":
            behind = _fill(el.find(f"{W}tcPr"), styles.theme) or behind
        elif el.tag == f"{WPS}wsp":
            behind = _shape_fill(el, styles.theme, behind)
        elif (
            el.tag.startswith(VML)
            and el.get("fillcolor")
            and el.get("filled") not in ("f", "false")
        ):
            color = parse_color((el.get("fillcolor") or "").split(" ")[0])
            behind = "{:02X}{:02X}{:02X}".format(*map(int, color[:3])) if color else None
        stack += [(child, behind) for child in el]
    return out


def _shape_fill(shape: ET.Element, theme: dict[str, str], behind: str | None) -> str | None:
    properties = shape.find(f"{WPS}spPr")
    if properties is not None:
        if properties.find(f"{A}noFill") is not None:
            return behind
        solid = properties.find(f"{A}solidFill")
        if solid is not None:
            for c in solid:
                name = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
                value = c.get("val", "")
                if c.tag == f"{A}schemeClr":
                    value = theme.get(name.get(value, value), "")
                if len(c) == 0 and re.fullmatch(r"[0-9A-Fa-f]{6}", value):
                    return value
            return None
        if any(
            properties.find(f"{A}{k}") is not None for k in ("gradFill", "blipFill", "pattFill")
        ):
            return None
    return None if shape.find(f"{WPS}style") is not None else behind


def _off_page(ppr: ET.Element | None) -> str | None:
    """Where a paragraph's frame is, if that's nowhere on any page."""
    frame = ppr.find(f"{W}framePr") if ppr is not None else None
    for axis in "xy" if frame is not None else "":
        value = frame.get(f"{W}{axis}", "") if frame is not None else ""
        if re.fullmatch(r"-?[0-9]{1,9}", value) and not -FAR / 2 < int(value) < FAR:
            return f"frame at {axis}={int(value) / 1440:.0f}in"
    return None


def _hidden(
    props: _Props, background: str | None, off_page: str | None, deleted: bool, part: str, para: int
) -> tuple[Hidden, ...]:
    node = f"{part}#{para}"
    found = []
    if props.vanish:
        found.append(Hidden(FILL, f"w:{props.vanish}", node))
    if props.size is not None and props.size < MIN_SIZE:
        found.append(Hidden(ZERO_FONT, f"w:sz {props.size} (half-points)", node))
    elif props.scale is not None and props.scale < MIN_SCALE:
        found.append(Hidden(ZERO_FONT, f"letters {props.scale}% of their width", node))
    if off_page:
        found.append(Hidden(OFFPAGE, off_page, node))
    color = parse_color(f"#{props.color}") if props.color and props.color != "auto" else None
    known = props.shading or background
    behind = parse_color(f"#{known}") or WHITE
    if color is not None and known and contrast(color, behind) < MIN_CONTRAST:
        found.append(Hidden(CAMOUFLAGE, f"text colour {props.color} on {known}", node))
    if deleted:
        found.append(Hidden(METADATA, "tracked deletion", node))
    return tuple(found)


class _Collector:
    def __init__(self) -> None:
        self.out = DocxExtracted()
        self.parts_text: list[str] = []

    def _start_block(self) -> None:
        if self.out.text:
            self.out.text += "\n\n"

    def body(self, root: ET.Element, part: str, styles: _Styles, background: str) -> None:
        paragraphs = list(root.iter(f"{W}p"))
        if not paragraphs:
            return
        self._start_block()
        backgrounds = _backgrounds(root, styles, background)
        for n, p in enumerate(paragraphs):
            if n:
                self.out.text += "\n"
            ppr = p.find(f"{W}pPr")
            pstyle = ppr.find(f"{W}pStyle") if ppr is not None else None
            base = styles.paragraph(pstyle.get(f"{W}val") if pstyle is not None else None)
            shown = styles.paragraph_properties(ppr)
            if fill := _fill(shown, styles.theme):
                base = replace(base, shading=fill)
            where = (backgrounds.get(p, background), _off_page(shown))
            self._paragraph(p, part, n, styles, base, where, deleted=None)

    def _paragraph(
        self, el: ET.Element, part: str, para: int, styles: _Styles, base: _Props,
        where: tuple[str | None, str | None], deleted: tuple[ET.Element, ET.Element] | None,
    ) -> None:  # fmt: skip
        for child in el:
            tag = child.tag
            if tag == f"{W}p":
                continue  # nested paragraphs (text boxes) are their own entries
            if tag == f"{W}r":
                rpr = child.find(f"{W}rPr")
                rstyle = rpr.find(f"{W}rStyle") if rpr is not None else None
                props = styles.props(rstyle.get(f"{W}val") if rstyle is not None else None, base)
                props = props.merged(rpr, styles.theme)
                why = _hidden(props, *where, deleted is not None, part, para)
                self._run(child, part, para, why, deleted or (el, child))
            elif tag in (f"{W}del", f"{W}moveFrom"):
                self._paragraph(child, part, para, styles, base, where, deleted=(el, child))
            elif tag != f"{W}pPr":
                self._paragraph(child, part, para, styles, base, where, deleted)

    def _run(
        self, run: ET.Element, part: str, para: int, why: tuple[Hidden, ...],
        remove: tuple[ET.Element, ET.Element],
    ) -> None:  # fmt: skip
        for el in run:
            tag = el.tag.removeprefix(W)
            if tag in ("t", "delText"):
                piece = el.text or ""
            elif tag == "tab":
                piece = "\t"
            elif tag in ("br", "cr"):
                piece = "\n"
            elif tag == "softHyphen":
                piece = SOFT_HYPHEN
            elif tag == "noBreakHyphen":
                piece = NB_HYPHEN
            elif tag == "sym" and re.fullmatch(r"[0-9A-Fa-f]{1,6}", el.get(f"{W}char", "")):
                piece = chr(int(el.get(f"{W}char", "0"), 16))
            else:
                continue
            if piece:
                start = len(self.out.text)
                self.out.text += piece
                self.out.pieces.append((start, start + len(piece), part, para, why))
                if tag in ("t", "delText"):
                    self.out.refs.append(_Ref(texts=[el], remove=remove))
                else:
                    self.out.refs.append(_Ref(node=(run, el), remove=remove))

    def comments(self, root: ET.Element, part: str) -> None:
        self.lines(
            part,
            [
                (
                    "\n".join(
                        "".join(t.text or "" for t in p.iter(f"{W}t")) for p in cm.iter(f"{W}p")
                    ),
                    Hidden(METADATA, "comment", part),
                    list(cm.iter(f"{W}t")),
                )
                for cm in root.iter(f"{W}comment")
            ],
        )

    def lines(self, part: str, lines: list[tuple[str, Hidden | None, list[ET.Element]]]) -> None:
        lines = [(t, h, els) for t, h, els in lines if t]
        if not lines:
            return
        self._start_block()
        for n, (line, why, els) in enumerate(lines):
            if n:
                self.out.text += "\n"
            start = len(self.out.text)
            self.out.text += line
            self.out.pieces.append((start, start + len(line), part, n, (why,) if why else ()))
            self.out.refs.append(_Ref(texts=els))


def extract_docx(data: bytes) -> DocxExtracted:
    """The text of a ``.docx`` as a loader reads it, with each run's part and hiding."""
    with _readable():
        return _extract(zipfile.ZipFile(io.BytesIO(data)))


@contextmanager
def _readable() -> Iterator[None]:
    """Turn what a damaged or hostile file raises into ``ValueError``."""
    try:
        yield
    except RecursionError:
        raise ValueError("not a readable DOCX: nested too deeply") from None
    except (  # not a zip, bad CRC or data, unknown compression, encryption, malformed XML
        zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ET.ParseError,
        LookupError,  # an XML declaration naming an unknown encoding
    ) as e:  # fmt: skip
        raise ValueError(f"not a readable DOCX: {e}") from None


MAIN = "word/document.xml"


def _extract(z: zipfile.ZipFile) -> DocxExtracted:
    with z:
        if sum(min(i.file_size, MAX_PART) for i in z.infolist() if i.filename.endswith(".xml")) > (
            MAX_TOTAL
        ):
            raise ValueError(f"larger than {MAX_TOTAL} bytes uncompressed")
        package = _Package(z)
        # Word opens the part the package links to; a loader may just open the usual name. Read both.
        mains = package.related("", "officeDocument")[:1]
        usual = package.names.get(MAIN)
        mains += [usual] if usual and usual not in mains else []
        c = _Collector()
        theme: dict[str, str] | None = None
        for part in mains:
            document = package.read(part)
            if document is None:
                raise ValueError(f"not a DOCX: {part} is missing")

            def linked(kind: str, default: str, part: str = part) -> list[str]:
                usual = [n for low, n in package.names.items() if re.fullmatch(default, low)]
                names = [*package.related(part, kind), *sorted(usual)]
                return [n for n in dict.fromkeys(names) if n not in c.out.parts]

            if theme is None:
                roots = [package.read(n) for n in linked("theme", r"word/theme/theme1\.xml")[:1]]
                theme = _theme(roots[0] if roots else None)
                roots = [package.read(n) for n in linked("styles", r"word/styles\.xml")[:1]]
                styles = _Styles(roots[0] if roots else None, theme)
            bg = document.find(f"{W}background")
            background = bg.get(f"{W}color", "FFFFFF") if bg is not None else "FFFFFF"
            c.out.parts[part] = document
            c.body(document, part, styles, background)
            for kinds in (("header", "footer"), ("footnotes", "endnotes")):
                for kind in kinds:
                    numbered = "[^/]*" if kinds[0] == "header" else ""
                    for name in linked(kind, rf"word/{kind}{numbered}\.xml"):
                        if (root := package.read(name)) is not None:
                            c.out.parts[name] = root
                            c.body(root, name, styles, background)
            for name in linked("comments", r"word/comments\.xml"):
                if (root := package.read(name)) is not None:
                    c.out.parts[name] = root
                    c.comments(root, name)
        if not mains:
            raise ValueError(f"not a DOCX: {MAIN} is missing")
        props: list[tuple[str, Hidden | None, list[ET.Element]]] = []
        if (core := package.read("docProps/core.xml")) is not None:
            c.out.parts["docProps/core.xml"] = core
            for key, tag in CORE:
                el = core.find(tag)
                if el is not None and el.text:
                    # Title and author show in Word's own UI: scanned, but not a hidden channel.
                    shown = key in ("title", "creator")
                    why = Hidden(METADATA, f"document property {key}", "docProps/core.xml")
                    props.append((el.text, None if shown else why, [el]))
        if (custom := package.read("docProps/custom.xml")) is not None:
            c.out.parts["docProps/custom.xml"] = custom
            for prop in custom:
                value = "".join(prop.itertext())
                name = prop.get("name", "?")
                why = Hidden(METADATA, f"custom property {name}", "docProps/custom.xml")
                props.append((value, why, [e for e in prop.iter() if e.text]))
        c.lines("docProps", props)
    return c.out


def _document_finding(start: int, end: int, text: str, why: Hidden) -> Finding:
    text = " ".join(text.split())
    severity = why.severity or BASE_SEVERITY[why.family]
    if why.severity is None and word_count(text) >= SENTENCE_WORDS:
        severity = _raised(severity)  # a legitimate pattern (an OCR layer) keeps its level
    shown = text if len(text) <= 120 else text[:120] + "..."
    part, _, para = why.node.partition("#")
    return Finding(
        id=why.family,
        severity=severity,
        confidence=1.0,
        span=Span(start, end),
        message=f"{why.reason}: hidden text {shown!r}",
        provenance=Provenance("docx", node=part, run=int(para) if para.isdigit() else None),
    )


def scan_docx(
    data: bytes, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> Report:
    """Character- and document-level findings in a ``.docx``, at offsets into its text."""
    doc = extract_docx(data)
    findings: list[Finding] = []
    for h in _hits(doc.text, policy, languages):
        where = doc.locate(h.start)
        f = _finding(doc.text, h)
        prov = Provenance("docx", node=where[0], run=where[1]) if where else Provenance("docx")
        findings.append(replace(f, provenance=prov))
    # Group adjacent pieces hidden the same way (in one paragraph) into one finding each.
    groups: dict[Hidden, list[int]] = {}
    order: list[Hidden] = []
    for start, end, _, _, reasons in doc.pieces:
        for why in reasons:
            if why in groups:
                groups[why][1] = end
            else:
                groups[why] = [start, end]
                order.append(why)
    for why in order:
        start, end = groups[why]
        text = doc.text[start:end]
        if word_count(text) >= MIN_WORDS:
            findings.append(_document_finding(start, end, text, why))
    findings.sort(key=lambda f: (f.span.char_start, f.span.char_end))
    out = []
    for f in findings:
        applied = policy.apply(f) if policy is not None else f
        if applied is not None:
            out.append(applied)
    return Report(tuple(out))


# --- sanitize ------------------------------------------------------------------------------


def _serialize(original: bytes, root: ET.Element) -> bytes:
    """``root`` as XML, keeping the original's namespace prefixes and root start tag (with every
    declaration, even ones only ``mc:Ignorable`` names, which ElementTree would drop)."""
    strict = False
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(original), events=("start-ns",)):
        ET.register_namespace(prefix, uri)
        strict = strict or uri.startswith(STRICT)
    if strict:
        _rename(root, {new: old for old, new in _FROM_STRICT.items()})
    body = ET.tostring(root, encoding="unicode")
    m = re.search(rb"<(?![?!])[^>]*>", original)
    if m:
        tag = m.group().decode("utf-8")
        if tag.endswith("/>"):
            tag = tag[:-2].rstrip() + ">"
        name = re.match(r"<([^\s>/]+)", tag)
        assert name is not None

        def swap(new: re.Match[str]) -> str:
            # An emptied root serialises as <x/>: keep the original tag and close it.
            return tag + (f"</{name[1]}>" if new.group().endswith("/>") else "")

        body = re.sub(r"<(?![?!])[^>]*>", swap, body, count=1)
    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body.encode("utf-8")


def sanitize_docx(
    data: bytes, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> tuple[bytes, Report]:
    """``data`` with what :func:`scan_docx` reports undone, and that report.

    Hidden, tiny and camouflaged runs and tracked deletions are removed; comment text and the
    reported properties are emptied; flagged characters are replaced in their text elements (as
    :func:`phantomtext.sanitize` would). Untouched parts are copied byte for byte.
    """
    doc = extract_docx(data)
    report = scan_docx(data, policy=policy, languages=languages)
    starts = [p[0] for p in doc.pieces]
    removed: set[int] = set()
    touched: set[str] = set()

    # Document level: remove or empty every piece hidden in a way the report kept.
    reported = [
        (f.span.char_start, f.span.char_end, f.id)
        for f in report.findings
        if f.id.startswith("PT.DOC.")
    ]
    for k, (start, end, part, _, reasons) in enumerate(doc.pieces):
        families = {w.family for w in reasons}
        if not any(fam in families and start < e and s < end for s, e, fam in reported):
            continue
        ref = doc.refs[k]
        removed.add(k)
        touched.add(part if part != "docProps" else "docProps/*")
        if ref.remove is not None:
            parent, child = ref.remove
            if child in list(parent):
                parent.remove(child)
        else:
            for el in ref.texts:
                el.text = ""

    # Character level: per-code-point replacements in the text elements.
    edits: dict[int, dict[int, str]] = {}
    for h in _hits(doc.text, policy, languages):
        if policy is not None and policy.level(h.family) == "off":
            continue
        for offset, new in enumerate(h.replacements):
            i = h.start + offset
            k = bisect.bisect_right(starts, i) - 1
            if k < 0 or k in removed or new == doc.text[i]:
                continue
            edits.setdefault(k, {})[i - doc.pieces[k][0]] = new
    for k, changes in edits.items():
        ref, part = doc.refs[k], doc.pieces[k][2]
        touched.add(part if part != "docProps" else "docProps/*")
        if ref.node is not None:
            run, node = ref.node
            if changes.get(0, None) == "" and node in list(run):
                run.remove(node)
            continue
        old = (
            "".join(el.text or "" for el in ref.texts)
            if len(ref.texts) > 1
            else (ref.texts[0].text or "")
        )
        new_text = "".join(changes.get(j, c) for j, c in enumerate(old))
        ref.texts[0].text = new_text
        for el in ref.texts[1:]:
            el.text = ""

    targets = {
        p
        for p in doc.parts
        if p in touched or (p.startswith("docProps/") and "docProps/*" in touched)
    }
    out = io.BytesIO()
    with _readable(), zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            raw = src.read(info)
            if info.filename in targets:
                raw = _serialize(raw, doc.parts[info.filename])
            dst.writestr(info, raw)
    return out.getvalue(), report
