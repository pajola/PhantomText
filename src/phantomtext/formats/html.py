"""HTML: extract the text a loader would read, mapped back to the source (V1-PLAN M3).

:func:`extract` walks the document with the stdlib parser and returns the text of every element
(``script`` and ``style`` excluded) with, for each extracted character, the span of source it came
from: ``&#x200B;`` is one character spanning eight. Inline elements join without a break, so a word
split by ``<b>`` stays one word; block elements are separated by a newline. :func:`scan_html` runs
the plain-text scan on that text and reports findings at their source offsets, each naming the
element it sits in (``html>body>div:nth-of-type(2)>p``).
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
from ..core.report import Provenance, Report, Span
from ..policy import Policy

__all__ = ["Extracted", "extract", "scan_html"]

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
_REF = re.compile(r"&(?:#[xX][0-9a-fA-F]+|#[0-9]+|[A-Za-z][A-Za-z0-9]*);?")
_NUMERIC = re.compile(r"&#(?:[xX]([0-9a-fA-F]+)|([0-9]+));?")
NO_SOURCE = (-1, -1)


@dataclass
class Extracted:
    """The text of an HTML document and where each character came from.

    ``origin[i]`` is the ``(start, end)`` source span of ``text[i]`` (``NO_SOURCE`` for the
    newlines inserted between blocks); ``nodes`` is ``(text offset, element path)`` for each run,
    in order.
    """

    source: str
    text: str = ""
    origin: list[tuple[int, int]] = field(default_factory=list)
    nodes: list[tuple[int, str]] = field(default_factory=list)

    def node_at(self, i: int) -> str | None:
        k = bisect.bisect_right(self.nodes, (i, "\uffff")) - 1
        return self.nodes[k][1] if k >= 0 else None

    def source_span(self, start: int, end: int) -> tuple[int, int]:
        spans = [o for o in self.origin[start:end] if o != NO_SOURCE]
        return (spans[0][0], spans[-1][1]) if spans else NO_SOURCE


class _Walker(HTMLParser):
    def __init__(self, out: Extracted) -> None:
        super().__init__(convert_charrefs=False)
        self.out = out
        self.parts: list[str] = []
        self.line_starts = [0, *(m.end() for m in re.finditer("\n", out.source))]
        # (tag, path, child counts) per open element
        self.stack: list[tuple[str, str, Counter[str]]] = [("", "", Counter())]
        self.pending_break = False
        self.current_node: str | None = None
        self.text_len = 0

    # --- positions ------------------------------------------------------------------

    def here(self) -> int:
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    # --- structure ------------------------------------------------------------------

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        parent_path, siblings = self.stack[-1][1], self.stack[-1][2]
        siblings[tag] += 1
        n = siblings[tag]
        step = tag if n == 1 else f"{tag}:nth-of-type({n})"
        path = f"{parent_path}>{step}" if parent_path else step
        if tag in BLOCK:
            self.pending_break = True
        if tag not in VOID:
            self.stack.append((tag, path, Counter()))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        for k in range(len(self.stack) - 1, 0, -1):
            if self.stack[k][0] == tag:
                del self.stack[k:]
                break
        if tag in BLOCK:
            self.pending_break = True

    # --- text -----------------------------------------------------------------------

    def _emit(self, decoded: str, start: int, end: int) -> None:
        if self.stack[-1][0] in SKIPPED or not decoded:
            return
        out = self.out
        if self.pending_break and self.text_len:
            self.parts.append("\n")
            out.origin.append(NO_SOURCE)
            self.text_len += 1
        self.pending_break = False
        path = self.stack[-1][1]
        if path != self.current_node:
            out.nodes.append((self.text_len, path))
            self.current_node = path
        if decoded == out.source[start:end]:
            out.origin.extend((i, i + 1) for i in range(start, end))
        else:
            out.origin.extend([(start, end)] * len(decoded))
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
        return "\ufffd"
    if 0x80 <= n <= 0x9F:  # windows-1252, as browsers do; its five unassigned bytes stay C1
        try:
            return bytes([n]).decode("cp1252")
        except UnicodeDecodeError:
            return chr(n)
    return chr(n)


def extract(source: str) -> Extracted:
    """The text of ``source`` as a loader reads it, with a source span per character."""
    out = Extracted(source)
    walker = _Walker(out)
    walker.feed(source)
    walker.close()
    return Extracted(source, "".join(walker.parts), out.origin, out.nodes)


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


def scan_html(
    source: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> Report:
    """Character-level findings in the text of an HTML document, at source offsets."""
    doc = extract(source)
    hits = _hits(doc.text, policy, languages)
    located = [(h, doc.source_span(h.start, h.end), doc.node_at(h.start)) for h in hits]
    located = [(h, span, node) for h, span, node in located if span != NO_SOURCE]
    u16 = _utf16_offsets(source, (s for _, span, _ in located for s in span))
    findings = []
    for h, (start, end), node in located:
        f = replace(
            _finding(doc.text, h),
            span=Span(start, end, u16[start], u16[end]),
            provenance=Provenance("html", node=node),
        )
        applied = policy.apply(f) if policy is not None else f
        if applied is not None:
            findings.append(applied)
    return Report(tuple(findings))
