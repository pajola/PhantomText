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
from .css import Color, Sheet, contrast, parse_color, parse_declarations, parse_sheet, to_px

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
_STYLE_OPEN = re.compile(r"<style\b[^>]*>", re.I)
_STYLE_CLOSE = re.compile(r"</style\s*>", re.I)
_ATTR = re.compile(r"""([^\s"'=<>/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?""")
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
FAR = -999.0  # px: `left:-9999px`, `text-indent:-9999px`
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


@dataclass(frozen=True)
class _Style:
    """What an element passes to its children."""

    hidden: Hidden | None = None
    font_px: float = 16.0
    small: Hidden | None = None  # set where the font fell below 1px
    opacity: float = 1.0
    faded: Hidden | None = None  # set where opacity reached 0
    color: Color = BLACK
    background: Color = WHITE
    color_node: str = ""
    offpage: Hidden | None = None
    dynamic: bool = False

    def invisible(self) -> list[Hidden]:
        """Every mechanism hiding this element's text: stacked hiding is reported per mechanism
        (an attacker's zero-size span inside a closed menu is both)."""
        found = [h for h in (self.hidden, self.small) if h]
        if not self.dynamic:
            if self.faded:
                found.append(self.faded)
            elif self.color[3] == 0:
                found.append(Hidden(FILL, "color: transparent", self.color_node))
            elif contrast(self.color, self.background) < MIN_CONTRAST:
                found.append(
                    Hidden(CAMOUFLAGE, "text colour matches the background", self.color_node)
                )
        if self.offpage:
            found.append(self.offpage)
        return found


def _style_for(
    tag: str, attrs: dict[str, str | None], path: str, parent: _Style, sheet: Sheet
) -> _Style:
    classes = set((attrs.get("class") or "").split())
    id_ = attrs.get("id")
    decls = sheet.declarations(tag, classes, id_)
    decls.update(parse_declarations(attrs.get("style") or ""))
    s = parent
    dynamic = parent.dynamic or sheet.is_dynamic(classes, id_)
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
    font_px, small = parent.font_px, parent.small
    if "font-size" in decls:
        px = to_px(decls["font-size"], parent.font_px)
        if px is not None:
            font_px = px
            small = Hidden(ZERO_FONT, f"font-size: {decls['font-size']}", path) if px < 1 else None
    opacity, faded = parent.opacity, parent.faded
    if "opacity" in decls:
        try:
            opacity *= float(decls["opacity"].rstrip("%")) / (
                100 if decls["opacity"].endswith("%") else 1
            )
        except ValueError:
            pass
        if opacity <= 0 and faded is None:
            faded = Hidden(FILL, f"opacity: {decls['opacity']}", path)
    color, color_node = parent.color, parent.color_node
    if "color" in decls and (c := parse_color(decls["color"])) is not None:
        color, color_node = c, path
    background = parent.background
    bg_value = decls.get("background-color") or decls.get("background", "").split(" ")[0]
    if bg_value and (b := parse_color(bg_value)) is not None and b[3] > 0:
        background = b
    offpage = parent.offpage or _offpage(decls, path)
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
        offpage=offpage,
        dynamic=dynamic,
    )


def _offpage(decls: dict[str, str], path: str) -> Hidden | None:
    def px(name: str) -> float | None:
        return to_px(decls[name]) if name in decls else None

    indent = px("text-indent")
    if indent is not None and indent <= FAR:
        return Hidden(OFFPAGE, f"text-indent: {decls['text-indent']}", path)
    if decls.get("position") in ("absolute", "fixed"):
        for side in ("left", "top"):
            v = px(side)
            if v is not None and v <= FAR:
                return Hidden(OFFPAGE, f"{side}: {decls[side]}", path)
    clipped = decls.get("clip", "").startswith("rect(") or "inset(" in decls.get("clip-path", "")
    width, height = px("width"), px("height")
    tiny = any(v is not None and v <= 1 for v in (width, height))
    if clipped and tiny:
        # The standard "visually hidden" pattern for screen-reader text.
        return Hidden(OFFPAGE, "visually hidden (screen-reader text)", path, Severity.LOW)
    if clipped or (tiny and decls.get("overflow") == "hidden"):
        return Hidden(OFFPAGE, "clipped to nothing", path)
    return None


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


class _Walker(HTMLParser):
    def __init__(self, out: Extracted, sheet: Sheet) -> None:
        super().__init__(convert_charrefs=False)
        self.out = out
        self.sheet = sheet
        self.parts: list[str] = []
        self.line_starts = [0, *(m.end() for m in re.finditer("\n", out.source))]
        self.stack: list[_Frame] = [_Frame("", "", Counter(), _Style())]
        self.open_tags: Counter[str] = Counter()  # of self.stack
        self.pending_break = False
        self.current_node: str | None = None
        self.text_len = 0
        self.open_hidden: dict[Hidden, int] = {}  # mechanism -> its run in out.hidden

    # --- positions ------------------------------------------------------------------

    def here(self) -> int:
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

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
            style = _style_for(tag, attr, path, parent.style, self.sheet)
            self.stack.append(_Frame(tag, path, Counter(), style))
            self.open_tags[tag] += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack[-1].tag == tag:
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
            if name.startswith("data-") and value:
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
        spans = self._attr_spans() if found else {}
        for name, why in found:
            span = spans.get(name)
            value = attrs[name] or ""
            if span and word_count(value) >= MIN_WORDS:
                self.out.channels.append((span[0], span[1], value, why))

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


def extract(source: str) -> Extracted:
    """The text of ``source`` as a loader reads it, with a source span per character."""
    sheet = Sheet()
    at = 0
    while (start := _STYLE_OPEN.search(source, at)) and (
        end := _STYLE_CLOSE.search(source, start.end())
    ):
        parse_sheet(source[start.end() : end.start()], sheet)
        at = end.end()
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
    for start, end, why in doc.hidden:
        text = doc.text[start:end]
        span = doc.source_span(start, end)
        if span != NO_SOURCE and word_count(text) >= MIN_WORDS:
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
    doc = extract(source)
    report = scan_html(source, policy=policy, languages=languages)
    edits: list[tuple[int, int, str]] = []
    for h in _hits(doc.text, policy, languages):
        if policy is not None and policy.level(h.family) == "off":
            continue
        for k, new in enumerate(h.replacements):
            i = h.start + k
            start, end = doc.origin[i]
            if (start, end) != NO_SOURCE and new != doc.text[i]:
                edits.append((start, end, html.escape(new, quote=False)))
    for f in report.findings:
        if f.id.startswith("PT.DOC."):
            start, end = f.span.char_start, f.span.char_end
            if source[max(0, start - 4) : start] == "<!--":
                close = source.find("-->", end)
                start, end = start - 4, (close + 3 if close >= 0 else end)
            edits.append((start, end, ""))
    return _apply(source, edits), report
