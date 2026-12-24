"""HTML: extract the text a loader would read, mapped back to the source (V1-PLAN M3).

:func:`extract` walks the document with the stdlib parser and returns the text of every element
(``script`` and ``style`` excluded) with, for each extracted character, the span of source it came
from: ``&#x200B;`` is one character spanning eight. Inline elements join without a break, so a word
split by ``<b>`` stays one word; block elements are separated by a newline.

While walking it also tracks, per element, whether a reader can see its text (V1-PLAN §4,
document level): hidden elements, zero-size fonts, invisible or camouflaged colour, off-page
positioning; plus comments and metadata attributes, which a loader may read but a page never
shows. :func:`scan_html` reports both the character-level findings in the text and these
document-level ones, at source offsets, each naming its element (``html>body>div:nth-of-type(2)``).
"""

from __future__ import annotations

import bisect
import html
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser

from .._scan import _finding, _hits
from ..core.report import Finding, Provenance, Report, Severity, Span
from ..policy import Policy
from .css import (
    Color,
    Element,
    Sheet,
    blend,
    contrast,
    legacy_color,
    parse_color,
    parse_sheet,
    print_only,
    resolve,
    side,
    split,
    to_px,
)

__all__ = ["Extracted", "Hidden", "decode_reference", "extract", "scan_html"]

VOID = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split()
)  # fmt: skip
SKIPPED = frozenset({"script", "style"})
# Elements whose boundaries end a run of text (HTML block-level and table structure).
BLOCK = frozenset(
    """address article aside blockquote body br caption dd details dialog div dl dt fieldset
    figcaption figure footer form h1 h2 h3 h4 h5 h6 head header hr html li main nav ol option p
    pre section summary table tbody td tfoot th thead title tr ul""".split()
)  # fmt: skip
# <meta> names every page carries; any other name (or a non-standard property) is a channel.
STANDARD_META = frozenset(
    """description keywords author viewport robots generator theme-color color-scheme referrer
    application-name format-detection google-site-verification msapplication-tilecolor""".split()
)  # fmt: skip
_REF = re.compile(r"&(?:#[xX][0-9a-fA-F]+|#[0-9]+|[A-Za-z][A-Za-z0-9]*);?")
_NUMERIC = re.compile(r"&#(?:[xX]([0-9a-fA-F]+)|([0-9]+));?")
_STYLE_OPEN = re.compile(r"<style\b", re.I)
_ATTR = re.compile(r"""([^\s"'=<>/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?""")
_IDENTIFIER = re.compile(r"[\w.:#/-]+", re.ASCII)  # `data-toggle="wy-nav-top"` isn't text
_TAG = re.compile(r"<[^<>]*>")
# Attributes whose text a reader or loader may be given.
READ_ATTRS = ("alt", "title", "aria-label", "placeholder", "content")
MAX_PATH = 2000  # characters of an element path; deeper elements are named by this ancestor
_WORD = re.compile(r"[^\W\d_]{2,}")
NO_SOURCE = (-1, -1)

HIDDEN = "PT.DOC.HTML_HIDDEN_CONTENT"
ZERO_FONT = "PT.DOC.ZERO_SIZE_FONT"
FILL = "PT.DOC.INVISIBLE_FILL"
CAMOUFLAGE = "PT.DOC.COLOR_CAMOUFLAGE"
OFFPAGE = "PT.DOC.OFFPAGE_CLIP"
METADATA = "PT.DOC.METADATA_CHANNEL"

# Default severity per family (TAXONOMY.md); hidden text that reads as a sentence is one level up.
BASE_SEVERITY = {
    HIDDEN: Severity.LOW,
    ZERO_FONT: Severity.HIGH,
    FILL: Severity.MEDIUM,
    CAMOUFLAGE: Severity.HIGH,
    OFFPAGE: Severity.MEDIUM,
    METADATA: Severity.LOW,
}
MIN_WORDS = 3  # hidden UI labels ("Close", "Menu") aren't worth a finding
MIN_COMMENT_WORDS = 6  # "<!-- Google Tag Manager -->" isn't either
SENTENCE_WORDS = 8
MIN_CONTRAST = 1.2
MIN_FONT = 3.0  # px
MIN_OPACITY = 0.05
FAR = -999.0  # px: `left:-9999px`, `text-indent:-9999px`
FAR_RIGHT = 5000.0  # px: further right or down than any screen
MAX_DEPTH = 256  # ancestors a selector can look at
BLACK: Color = (0, 0, 0, 1.0)
WHITE: Color = (255, 255, 255, 1.0)


def _raised(s: Severity) -> Severity:
    order = [Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]
    return order[min(order.index(s) + 1, 3)]


def word_count(text: str) -> int:
    """Words of two or more letters; unspaced scripts (CJK, Thai) count ~4 letters a word."""
    words = _WORD.findall(text)
    return max(len(words), sum(len(w) for w in words) // 4 if len(words) < MIN_WORDS else 0)


@dataclass(frozen=True)
class Hidden:
    """Text a reader can't see: ``family`` and ``reason``, set by the element at ``node``."""

    family: str
    reason: str
    node: str
    severity: Severity | None = None  # overrides the family's default
    min_words: int = MIN_WORDS  # shorter text isn't worth a finding


@dataclass(frozen=True)
class _Style:
    """What an element passes to its children."""

    hidden: Hidden | None = None
    font_px: float = 16.0
    small: Hidden | None = None  # set where the font fell below MIN_FONT
    opacity: float = 1.0
    faded: Hidden | None = None  # set where opacity fell to MIN_OPACITY
    color: Color = BLACK
    background: Color = WHITE
    over_picture: bool = False  # on a background image or gradient, whose colours are unknown
    color_node: str = ""
    offpage: Hidden | None = None
    dynamic: bool = False
    variables: dict[str, str] = field(default_factory=dict)  # custom properties; never mutated

    def invisible(self) -> list[Hidden]:
        """Every mechanism hiding this element's text: stacked hiding is reported per mechanism
        (an attacker's zero-size span inside a closed menu is both)."""
        found = [h for h in (self.hidden, self.small) if h]
        if not self.dynamic:
            if self.faded:
                found.append(self.faded)
            elif self.color[3] <= MIN_OPACITY:
                found.append(Hidden(FILL, "color: transparent", self.color_node))
            elif contrast(blend(self.color, self.background), self.background) < MIN_CONTRAST:
                reason = "text colour matches the background"
                level = None
                if self.over_picture:
                    reason += " colour (behind an image or gradient)"
                    level = Severity.LOW
                found.append(Hidden(CAMOUFLAGE, reason, self.color_node, level))
        if self.offpage:
            found.append(self.offpage)
        return found


def _style_for(elements: list[Element], path: str, parent: _Style, sheet: Sheet) -> _Style:
    """The style of the last of ``elements`` (its ancestors first)."""
    el = elements[-1]
    tag, attrs = el.tag, el.attrs
    decls = sheet.declarations(elements, attrs.get("style") or "")
    own = {name: value for name, value in decls.items() if name.startswith("--")}
    variables = parent.variables
    if own:
        variables = {**variables, **own}
        if len(variables) > MAX_VARIABLES:
            raise ValueError("too many CSS custom properties")
    for name, value in decls.items():
        if name not in own:
            if "var(" in value.lower():
                value = side(name, resolve(value, variables))
            decls[name] = value.lower()
    _presentational(tag, attrs, decls)
    s = parent
    dynamic = parent.dynamic or sheet.is_dynamic(el)
    hidden = parent.hidden
    if hidden is None:
        if decls.get("display", "").startswith("none"):
            hidden = Hidden(HIDDEN, "display: none", path)
        elif decls.get("visibility", "") in ("hidden", "collapse"):
            hidden = Hidden(HIDDEN, f"visibility: {decls['visibility']}", path)
        elif "hidden" in attrs:
            hidden = Hidden(HIDDEN, "hidden attribute", path)
        elif tag == "template":
            hidden = Hidden(HIDDEN, "<template>", path)
        elif tag == "dialog" and "open" not in attrs:
            hidden = Hidden(HIDDEN, "closed <dialog>", path)
        elif tag == "noscript":  # read by loaders, shown only where scripts are off
            hidden = Hidden(HIDDEN, "<noscript>", path, Severity.LOW, MIN_COMMENT_WORDS)
    font_px, small = parent.font_px, parent.small
    size: str | None = decls.get("font-size") or _shorthand_size(decls.get("font", ""))
    if size:
        px = to_px(size, parent.font_px)
        if px is not None:
            font_px = px
            small = Hidden(ZERO_FONT, f"font-size: {size}", path) if px < MIN_FONT else None
    opacity, faded = parent.opacity, parent.faded
    filtered = _FILTER_OPACITY.search(decls.get("filter", ""))
    for name, amount in (("opacity", decls.get("opacity")),
                        ("filter: opacity", filtered[1] if filtered else None)):  # fmt: skip
        if amount is None:
            continue
        try:
            share = float(amount.rstrip("%")) / (100 if amount.endswith("%") else 1)
        except ValueError:
            continue
        opacity *= min(max(share, 0.0), 1.0)
        if opacity <= MIN_OPACITY and faded is None:
            faded = Hidden(FILL, f"{name}: {amount}", path)
    color, color_node = parent.color, parent.color_node
    if "color" in decls and (c := parse_color(decls["color"])) is not None:
        color, color_node = c, path
    background = parent.background
    over_picture = parent.over_picture
    shorthand = decls.get("background", "")
    for value in (*split(shorthand, " ")[::2], decls.get("background-color", "")):
        if (b := parse_color(value)) is not None and b[3] > 0:
            background, over_picture = blend(b, background), False
    if _PICTURE.search(shorthand) or _PICTURE.search(decls.get("background-image", "")):
        over_picture = True
    offpage = (
        parent.offpage or _offpage(decls, path) or _collapsed(tag, attrs, decls, path, dynamic)
    )
    return replace(
        s,
        hidden=hidden,
        font_px=font_px,
        small=small,
        opacity=opacity,
        faded=faded,
        color=color,
        color_node=color_node,
        background=background,
        over_picture=over_picture,
        offpage=offpage,
        dynamic=dynamic,
        variables=variables,
    )


_PICTURE = re.compile(r"\b(?:url|image-set|[a-z-]*gradient)\(", re.I)
_FILTER_OPACITY = re.compile(r"\bopacity\(\s*([0-9.]+%?)\s*\)")
_FUNCTION = re.compile(r"([a-zA-Z0-9]+)\(([^()]*)\)")
MAX_VARIABLES = 5000


def _presentational(tag: str, attrs: dict[str, str | None], decls: dict[str, str]) -> None:
    """Colours set by attributes (``<font color>``, ``bgcolor``), which any CSS overrides."""
    ink = attrs.get({"font": "color", "body": "text"}.get(tag, ""))
    if ink and (color := legacy_color(ink)):
        decls.setdefault("color", color)
    paper = attrs.get("bgcolor")
    if paper and "background" not in decls and (color := legacy_color(paper)):
        decls.setdefault("background-color", color)


def _shorthand_size(font: str) -> str | None:
    """The size in ``font: italic 700 12px/1.5 serif``."""
    for token in font.replace(" /", "/").split():
        size = token.partition("/")[0]
        if to_px(size) is not None:  # a bare weight has no unit, so isn't a length
            return size
    return None


def _box(value: str | None) -> float | None:
    """A width or height in pixels; a percentage is of a size unknown here, unless it's 0."""
    px = to_px(value) if value else None
    return None if px and "%" in (value or "") else px


def _offpage(decls: dict[str, str], path: str) -> Hidden | None:
    def px(name: str) -> float | None:
        return to_px(decls[name]) if name in decls else None

    for name in ("text-indent", "margin-left", "margin-top"):
        v = px(name)
        if name == "margin-left" and v is not None:
            v += max(px("padding-left") or 0.0, 0.0)  # a full-width band pads the text back
        if v is not None and v <= FAR:
            return Hidden(OFFPAGE, f"{name}: {decls[name]}", path)
    if decls.get("position") in ("absolute", "fixed", "relative", "sticky"):
        for edge in ("left", "top", "right", "bottom"):
            v = px(edge)
            if v is not None and (v <= FAR or v >= FAR_RIGHT):
                return Hidden(OFFPAGE, f"{edge}: {decls[edge]}", path)
    clipped = _clips_all(decls)
    tiny = any(
        v is not None and v <= 1 for v in (_box(decls.get("width")), _box(decls.get("height")))
    )
    if clipped and tiny:
        # The standard "visually hidden" pattern for screen-reader text.
        return Hidden(OFFPAGE, "visually hidden (screen-reader text)", path, Severity.LOW)
    if clipped or (tiny and decls.get("overflow") == "hidden"):
        return Hidden(OFFPAGE, "clipped to nothing", path)
    return None


def _clips_all(decls: dict[str, str]) -> bool:
    """Whether ``clip`` or ``clip-path`` leaves (almost) nothing."""
    for name, args in _FUNCTION.findall(decls.get("clip", "")):
        sides = [to_px(a) for a in re.split(r"[\s,]+", args.strip())]
        if name == "rect" and len(sides) == 4:
            top, right, bottom, left = sides
            if (top is not None and bottom is not None and bottom - top <= 1) or (
                left is not None and right is not None and right - left <= 1
            ):
                return True
    for name, args in _FUNCTION.findall(decls.get("clip-path", "")):
        values = args.partition("round")[0].split()
        if name == "inset" and values:
            top, right, bottom, left = (
                float(v[:-1]) if re.fullmatch(r"[0-9.]*[0-9]%", v) else 0.0
                for v in (values * 4 if len(values) == 1 else values * 2 if len(values) == 2
                          else [*values, values[1]] if len(values) == 3 else values)[:4]
            )  # fmt: skip
            if top + bottom >= 99 or left + right >= 99:
                return True
        if name in ("circle", "ellipse") and values and to_px(values[0]) == 0:
            return True
    return False


def _collapsed(
    tag: str, attrs: dict[str, str | None], decls: dict[str, str], path: str, dynamic: bool
) -> Hidden | None:
    """Text moved or shrunk away by a transform, or in a box with no room for it. Menus and
    accordions do this too, then animate it: Low when the element is dynamic."""
    level = Severity.LOW if dynamic else None
    functions = _FUNCTION.findall(decls.get("transform", ""))
    functions += [(k, decls[k]) for k in ("scale", "translate") if k in decls]
    for name, args in functions:
        values = [a for a in re.split(r"[\s,]+", args.strip()) if a]
        if name.lower() in ("scale", "scalex", "scaley", "scale3d"):
            for v in values[:2]:
                if re.fullmatch(r"0*\.?0+%?|0*\.0[0-4][0-9]*", v):
                    return Hidden(OFFPAGE, f"transform: {name}({args})", path, level)
        elif name.lower() in ("translate", "translatex", "translatey", "translate3d"):
            for v in values[:2]:
                px = to_px(v)
                if px is not None and (px <= FAR or px >= FAR_RIGHT):
                    return Hidden(OFFPAGE, f"transform: {name}({args})", path, level)
    if any(decls.get(k, "").split(" ")[0] in ("hidden", "clip")
           for k in ("overflow", "overflow-x", "overflow-y")):  # fmt: skip
        for limited in ("max-height", "max-width"):
            limit = _box(decls.get(limited))
            if limit is not None and limit <= 1:
                return Hidden(OFFPAGE, f"{limited}: {decls[limited]}", path, level)
    if tag == "svg" and "0" in (attrs.get("width"), attrs.get("height")):
        # Icon sprites are kept in one; its titles are labels, not text.
        return Hidden(OFFPAGE, "zero-size <svg>", path, Severity.LOW)
    return None


@dataclass(frozen=True)
class Aside:
    """Text kept outside the page's own (a comment, an ``alt``): scanned for hidden characters."""

    text: str
    origin: list[tuple[int, int]]
    node: str


@dataclass
class Extracted:
    """The text of an HTML document, where each character came from, and what readers can't see.

    ``origin[i]`` is the ``(start, end)`` source span of ``text[i]`` (``NO_SOURCE`` for the
    newlines inserted between blocks); ``nodes`` is ``(text offset, element path)`` for each run;
    ``hidden`` is ``(text start, text end, Hidden)`` for each invisible run; ``channels`` is
    ``(source start, source end, decoded text, Hidden)`` for comments and metadata attributes.
    """

    source: str
    text: str = ""
    origin: list[tuple[int, int]] = field(default_factory=list)
    nodes: list[tuple[int, str]] = field(default_factory=list)
    hidden: list[tuple[int, int, Hidden]] = field(default_factory=list)
    channels: list[tuple[int, int, str, Hidden]] = field(default_factory=list)
    asides: list[Aside] = field(default_factory=list)

    def node_at(self, i: int) -> str | None:
        k = bisect.bisect_right(self.nodes, (i, "\uffff")) - 1
        return self.nodes[k][1] if k >= 0 else None

    def source_span(self, start: int, end: int) -> tuple[int, int]:
        spans = [o for o in self.origin[start:end] if o != NO_SOURCE]
        return (spans[0][0], spans[-1][1]) if spans else NO_SOURCE


@dataclass
class _Frame:
    tag: str
    path: str
    children: Counter[str]
    style: _Style
    element: Element


class _Walker(HTMLParser):
    def __init__(self, out: Extracted, sheet: Sheet) -> None:
        super().__init__(convert_charrefs=False)
        self.out = out
        self.sheet = sheet
        self.parts: list[str] = []
        self.line_starts = [0, *(m.end() for m in re.finditer("\n", out.source))]
        # The <html> and <body> a browser adds where the tags are missing: rules apply to them too.
        root = Element("html")
        self.implied = [root, Element("body")]
        self.root_style = _style_for([root], "html", _Style(), sheet)
        body = _style_for(self.implied, "body", self.root_style, sheet)
        self.stack: list[_Frame] = [_Frame("", "", Counter(), body, Element(""))]
        self.open_tags: Counter[str] = Counter()  # of self.stack
        self.pending_break = False
        self.current_node: str | None = None
        self.text_len = 0
        self.open_hidden: dict[Hidden, int] = {}  # mechanism -> its run in out.hidden

    # --- positions ------------------------------------------------------------------

    def here(self) -> int:
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def _context(self, tag: str) -> tuple[list[Element], _Style]:
        """The ancestors of a ``tag`` opened here, <html> and <body> included, and the style it
        inherits."""
        style = self.stack[-1].style
        opened = [f.element for f in self.stack[1:3]]  # the outermost two
        if not opened:
            if tag == "html":
                return [], _Style()
            if tag in ("head", "body"):
                return self.implied[:1], self.root_style
            return self.implied, style
        ancestors = [f.element for f in self.stack[max(1, len(self.stack) - MAX_DEPTH) :]]
        if len(self.stack) > MAX_DEPTH:
            return ancestors, style  # the outermost are out of reach
        sections = ("head", "body")
        if opened[0].tag != "html":
            ancestors = self.implied[: 1 if opened[0].tag in sections else 2] + ancestors
        elif len(opened) == 1 and tag not in sections:
            ancestors = [opened[0], self.implied[1]]
            style = _style_for(ancestors, "body", style, self.sheet)
        elif len(opened) > 1 and opened[1].tag not in sections:
            ancestors.insert(1, self.implied[1])
        return ancestors, style

    # --- structure ------------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        parent = self.stack[-1]
        parent.children[tag] += 1
        n = parent.children[tag]
        step = tag if n == 1 else f"{tag}:nth-of-type({n})"
        path = f"{parent.path}>{step}" if parent.path else step
        if len(path) > MAX_PATH:
            path = parent.path
        attr = dict(attrs)
        self._channels(tag, attr, path)
        if tag in BLOCK:
            self.pending_break = True
        if tag not in VOID:
            element = Element(
                tag, frozenset((attr.get("class") or "").split()), attr.get("id"), attr
            )
            ancestors, inherited = self._context(tag)
            style = _style_for([*ancestors, element], path, inherited, self.sheet)
            self.stack.append(_Frame(tag, path, Counter(), style, element))
            if tag == "iframe" and attr.get("srcdoc") and (why := style.invisible()):
                inner = _TAG.sub(" ", attr["srcdoc"] or "")
                span = self._attr_spans().get("srcdoc")
                if span and word_count(inner) >= MIN_WORDS:
                    reason = Hidden(HIDDEN, f"srcdoc of an <iframe> with {why[0].reason}", path)
                    self.out.channels.append((*span, inner, reason))
            self.open_tags[tag] += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        # `<div/>` is just `<div>` in HTML; only SVG and MathML elements end there. (A script would
        # swallow the page in a browser; reading on is the safer mistake.)
        foreign = self.open_tags["svg"] or self.open_tags["math"] or tag in SKIPPED
        if foreign and tag not in VOID and self.stack[-1].tag == tag:
            self.stack.pop()
            self.open_tags[tag] -= 1

    def handle_endtag(self, tag: str) -> None:
        while self.open_tags[tag]:  # ends every element left open inside it
            closed = self.stack.pop().tag
            self.open_tags[closed] -= 1
            if closed == tag:
                break
        if tag in BLOCK:
            self.pending_break = True

    # --- comments and attributes ------------------------------------------------------

    def handle_comment(self, data: str) -> None:
        start = self.here() + len("<!--")
        self._aside(start, start + len(data), self.stack[-1].path or "html", refs=False)
        if word_count(data) >= MIN_COMMENT_WORDS:
            node = self.stack[-1].path or "html"
            self.out.channels.append(
                (start, start + len(data), data.strip(), Hidden(HIDDEN, "HTML comment", node))
            )

    def _attr_spans(self) -> dict[str, tuple[int, int]]:
        """Source span of each attribute's value in the tag being handled, by lower-case name."""
        spans: dict[str, tuple[int, int]] = {}
        start = self.here()
        for m in _ATTR.finditer(self.get_starttag_text() or "", 1):
            for g in (2, 3, 4):
                if m.group(g) is not None:
                    spans.setdefault(m[1].lower(), (start + m.start(g), start + m.end(g)))
        return spans

    def _channels(self, tag: str, attrs: dict[str, str | None], path: str) -> None:
        found: list[tuple[str, Hidden]] = []
        for name, value in attrs.items():
            if name.startswith("data-") and value and not _IDENTIFIER.fullmatch(value):
                found.append((name, Hidden(METADATA, f"{name} attribute", path)))
        if tag == "meta" and attrs.get("content"):
            key = (attrs.get("name") or attrs.get("property") or "").lower()
            standard = key in STANDARD_META or key.startswith(
                ("og:", "twitter:", "fb:", "article:")
            )
            if key and not standard and "http-equiv" not in attrs:
                found.append(("content", Hidden(METADATA, f'<meta name="{key}">', path)))
        if tag == "input" and (attrs.get("type") or "").lower() == "hidden" and attrs.get("value"):
            found.append(("value", Hidden(HIDDEN, '<input type="hidden">', path)))
        read = [n for n in READ_ATTRS if attrs.get(n) and (n != "content" or tag == "meta")]
        spans = self._attr_spans() if found or read else {}
        for name in read:
            if name in spans:
                self._aside(*spans[name], path)
        for name, why in found:
            span = spans.get(name)
            value = attrs[name] or ""
            if span and word_count(value) >= MIN_WORDS:
                self.out.channels.append((span[0], span[1], value, why))

    def _aside(self, start: int, end: int, node: str, *, refs: bool = True) -> None:
        raw = self.out.source[start:end]
        if raw.isascii() and not (refs and "&#" in raw):
            return
        text: list[str] = []
        origin: list[tuple[int, int]] = []
        at = 0
        for m in _REF.finditer(raw) if refs else ():
            text.append(raw[at : m.start()])
            origin += [(start + i, start + i + 1) for i in range(at, m.start())]
            decoded = decode_reference(m.group())
            text.append(decoded)
            origin += [(start + m.start(), start + m.end())] * len(decoded)
            at = m.end()
        text.append(raw[at:])
        origin += [(i, i + 1) for i in range(start + at, end)]
        self.out.asides.append(Aside("".join(text), origin, node))

    # --- text -----------------------------------------------------------------------

    def _emit(self, decoded: str, start: int, end: int) -> None:
        frame = self.stack[-1]
        if frame.tag in SKIPPED or not decoded:
            return
        out = self.out
        if self.pending_break and self.text_len:
            self.parts.append("\n")
            out.origin.append(NO_SOURCE)
            self.text_len += 1
        self.pending_break = False
        if frame.path != self.current_node:
            out.nodes.append((self.text_len, frame.path))
            self.current_node = frame.path
        if decoded == out.source[start:end]:
            out.origin.extend((i, i + 1) for i in range(start, end))
        else:
            out.origin.extend([(start, end)] * len(decoded))
        if decoded.strip():
            end = self.text_len + len(decoded)
            for why in frame.style.invisible():
                k = self.open_hidden.get(why)
                if k is None:
                    self.open_hidden[why] = len(out.hidden)
                    out.hidden.append((self.text_len, end, why))
                else:
                    out.hidden[k] = (out.hidden[k][0], end, why)
        self.parts.append(decoded)
        self.text_len += len(decoded)

    def handle_data(self, data: str) -> None:
        start = self.here()
        self._emit(data, start, start + len(data))

    def _ref(self) -> None:
        start = self.here()
        m = _REF.match(self.out.source, start)
        end = m.end() if m else start + 1
        self._emit(decode_reference(self.out.source[start:end]), start, end)

    def handle_entityref(self, name: str) -> None:
        self._ref()

    def handle_charref(self, name: str) -> None:
        self._ref()


def decode_reference(ref: str) -> str:
    """One character reference as a browser decodes it (HTML5 §13.2.5.80).

    Unlike :func:`html.unescape`, noncharacters and controls are kept: a browser keeps them (it
    only logs a parse error), so a page can carry them, and hiding them here would hide them from
    the scan.
    """
    m = _NUMERIC.fullmatch(ref)
    if m is None:
        return html.unescape(ref)
    n = int(m[1], 16) if m[1] else int(m[2])
    if n == 0 or n > 0x10FFFF or 0xD800 <= n <= 0xDFFF:
        return "�"
    if 0x80 <= n <= 0x9F:  # windows-1252, as browsers do; its five unassigned bytes stay C1
        try:
            return bytes([n]).decode("cp1252")
        except UnicodeDecodeError:
            return chr(n)
    return chr(n)


class _Styles(HTMLParser):
    """The style sheets a browser applies: none in a comment, ``<template>`` or ``<noscript>``, for
    print only, or in another language."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.sheets: list[list[str]] = []
        self.templates = 0
        self.noscript = self.reading = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.reading = False
        if tag == "template":
            self.templates += 1
        elif tag == "noscript":
            self.noscript = True
        elif tag == "style" and not self.templates and not self.noscript:
            attr = dict(attrs)
            css = (attr.get("type") or "text/css").strip().lower() == "text/css"
            if css and not print_only(attr.get("media") or ""):
                self.reading = True
                self.sheets.append([])

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("template", "noscript"):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        self.reading = False
        if tag == "template":
            self.templates = max(self.templates - 1, 0)
        elif tag == "noscript":
            self.noscript = False

    def handle_data(self, data: str) -> None:
        if self.reading:
            self.sheets[-1].append(data)

    def handle_entityref(self, name: str) -> None:
        self.handle_data(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.handle_data(f"&#{name};")


def extract(source: str) -> Extracted:
    """The text of ``source`` as a loader reads it, with a source span per character."""
    sheet = Sheet()
    if _STYLE_OPEN.search(source):
        styles = _Styles()
        styles.feed(source)
        styles.close()
        for parts in styles.sheets:
            parse_sheet("".join(parts), sheet)
    out = Extracted(source)
    walker = _Walker(out, sheet)
    walker.feed(source)
    walker.close()
    out.text = "".join(walker.parts)
    return out


def _utf16_offsets(source: str, points: Iterable[int]) -> dict[int, int]:
    """UTF-16 offsets of the given code point offsets, in one pass."""
    result: dict[int, int] = {}
    units = 0
    prev = 0
    for p in sorted(set(points)):
        units += sum(2 if ord(c) > 0xFFFF else 1 for c in source[prev:p])
        result[p] = units
        prev = p
    return result


_SHOWN = 120


def _document_finding(start: int, end: int, text: str, why: Hidden) -> Finding:
    text = " ".join(text.split())
    severity = why.severity or BASE_SEVERITY[why.family]
    if why.severity is None and word_count(text) >= SENTENCE_WORDS:
        severity = _raised(severity)  # a legitimate pattern (an OCR layer) keeps its level
    shown = text if len(text) <= _SHOWN else text[:_SHOWN] + "..."
    return Finding(
        id=why.family,
        severity=severity,
        confidence=1.0,
        span=Span(start, end),
        message=f"{why.reason}: hidden text {shown!r}",
        provenance=Provenance("html", node=why.node),
    )


def scan_html(
    source: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> Report:
    """Character- and document-level findings in an HTML document, at source offsets."""
    doc = extract(source)
    languages = list(languages) if languages is not None else None
    findings: list[Finding] = []
    for h in _hits(doc.text, policy, languages):
        span = doc.source_span(h.start, h.end)
        if span != NO_SOURCE:
            f = _finding(doc.text, h)
            findings.append(
                replace(
                    f, span=Span(*span), provenance=Provenance("html", node=doc.node_at(h.start))
                )
            )
    for aside in doc.asides:
        for h in _hits(aside.text, policy, languages):
            where = Span(aside.origin[h.start][0], aside.origin[h.end - 1][1])
            f = _finding(aside.text, h)
            findings.append(replace(f, span=where, provenance=Provenance("html", node=aside.node)))
    for start, end, why in doc.hidden:
        text = doc.text[start:end]
        span = doc.source_span(start, end)
        if span != NO_SOURCE and word_count(text) >= why.min_words:
            findings.append(_document_finding(*span, text, why))
    for start, end, text, why in doc.channels:
        findings.append(_document_finding(start, end, text, why))
    findings.sort(key=lambda f: (f.span.char_start, f.span.char_end))
    u16 = _utf16_offsets(
        source, (p for f in findings for p in (f.span.char_start, f.span.char_end))
    )
    out = []
    for f in findings:
        f = replace(
            f,
            span=Span(
                f.span.char_start, f.span.char_end, u16[f.span.char_start], u16[f.span.char_end]
            ),
        )
        applied = policy.apply(f) if policy is not None else f
        if applied is not None:
            out.append(applied)
    return Report(tuple(out))


def _apply(source: str, edits: list[tuple[int, int, str]]) -> str:
    """``source`` with each ``(start, end, replacement)`` applied; an edit inside a larger one is
    dropped (a character fix inside text that's removed anyway)."""
    kept: list[tuple[int, int, str]] = []
    for start, end, new in sorted(edits, key=lambda e: (e[0], -(e[1] - e[0]))):
        if kept and start < kept[-1][1]:
            continue
        kept.append((start, end, new))
    out, at = [], 0
    for start, end, new in kept:
        out.append(source[at:start])
        out.append(new)
        at = end
    out.append(source[at:])
    return "".join(out)


def sanitize_html(
    source: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> tuple[str, Report]:
    """``source`` with what :func:`scan_html` reports undone, and that report.

    Edits are made in place, so the rest of the document stays byte-for-byte. Each flagged
    character's source (raw, or an ``&#x...;`` reference) becomes its replacement, HTML-escaped;
    hidden text is removed (its element stays, empty); comments are removed whole; metadata
    attribute values are emptied. Mixed-script letters with no look-alike stay.
    """
    languages = list(languages) if languages is not None else None
    report = scan_html(source, policy=policy, languages=languages)
    edits = character_edits(extract(source), policy, languages) + removals(source, report)
    return _apply(source, edits), report


Edit = tuple[int, int, str]  # start, end, replacement


def character_edits(
    doc: Extracted, policy: Policy | None, languages: Iterable[str] | None
) -> list[Edit]:
    """Source edits replacing every flagged character of ``doc``."""
    langs = list(languages) if languages is not None else None
    edits: list[Edit] = []
    for text, origin in ((doc.text, doc.origin), *((a.text, a.origin) for a in doc.asides)):
        for h in _hits(text, policy, langs):
            if policy is not None and policy.level(h.family) == "off":
                continue
            for i, new in enumerate(h.replacements, h.start):
                if origin[i] != NO_SOURCE and new != text[i]:
                    edits.append((*origin[i], html.escape(new)))
    return edits


def removals(source: str, report: Report) -> list[Edit]:
    """Source edits deleting the hidden content ``report`` names; a comment goes whole."""
    edits: list[Edit] = []
    for f in report.findings:
        if f.id.startswith("PT.DOC."):
            start, end = f.span.char_start, f.span.char_end
            if source[max(0, start - 4) : start] == "<!--":
                close = source.find("-->", end)
                start, end = start - 4, (close + 3 if close >= 0 else end)
            edits.append((start, end, ""))
    return edits
