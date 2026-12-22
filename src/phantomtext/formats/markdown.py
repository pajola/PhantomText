"""Markdown: the plain-text scan of the source, plus what its embedded HTML hides.

Offsets are into the source. Raw HTML in Markdown is judged as :mod:`.html` judges a page, except
in code (fenced, indented or inline), where it's shown, not rendered. ``[//]: # (text)``, a link
definition nothing refers to, is Markdown's own way of writing a comment.
"""

from __future__ import annotations

import bisect
import re
from collections.abc import Iterable, Iterator
from dataclasses import replace

from .._scan import _hits, scan
from ..core.report import Finding, Provenance, Report
from ..policy import Policy
from .html import (
    HIDDEN,
    MIN_COMMENT_WORDS,
    Hidden,
    _apply,
    _document_finding,
    _utf16_offsets,
    character_edits,
    extract,
    removals,
    scan_html,
    word_count,
)

__all__ = ["sanitize_markdown", "scan_markdown"]

_LINE = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
_FENCE = re.compile(r"(`{3,})[^`]*$|(~{3,})")
_MARKER = re.compile(r"([-*+]|[0-9]{1,9}[.)])(?=[ \t]|$)")
_RULE = re.compile(r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
_HEADING = re.compile(r"#{1,6}(?:[ \t]|$)")
_VERBATIM = re.compile(r"<(?:script|pre|style|textarea)(?:[\s>]|$)", re.I)
_VERBATIM_END = re.compile(r"</(?:script|pre|style|textarea)>", re.I)
_BLOCK_TAG = re.compile(
    r"</?(?:address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd"
    r"|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]"
    r"|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|nav|noframes|ol|optgroup"
    r"|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul)"
    r"(?:\s|/?>|$)", re.I
)  # fmt: skip
_TAG = re.compile(
    r"""</?[a-zA-Z][a-zA-Z0-9-]*(?:\s+[a-zA-Z_:][\w.:-]*"""
    r"""(?:\s*=\s*(?:[^\s"'=<>`]+|'[^']*'|"[^"]*"))?)*\s*/?>"""
)
_TOKEN = re.compile(r"\\[!-/:-@\[-`{-~]|`+|<")
_TICKS = re.compile(r"`+")
_LINK_COMMENT = re.compile(
    r"^ {0,3}\[[^\[\]\n]{1,200}\]:[ \t]*(?:#|<>|<#>)[ \t]+[\"'(](.*)[\"')][ \t]*$", re.M
)
_QUIET = str.maketrans("<&", "  ")


def _inline(text: str) -> str:
    """A paragraph with ``<`` and ``&`` blanked inside its code spans. Whichever starts first wins:
    a code span, an escaped backtick, or a tag or comment (whose backticks are its own)."""
    if "`" not in text:
        return text
    runs: dict[int, list[int]] = {}  # length -> where the backtick runs of that length start
    for run in _TICKS.finditer(text):
        runs.setdefault(len(run[0]), []).append(run.start())
    out, done, at = [], 0, 0
    comments = True  # whether a `-->` may still follow
    while m := _TOKEN.search(text, at):
        at = m.end()
        if m[0] == "<":
            if text.startswith("!--", at):
                end = text.find("-->", at + 1) if comments else -1
                comments = end >= 0
                at = end + 3 if comments else at
            elif (tag := _TAG.match(text, m.start())) is not None:
                at = tag.end()
        elif m[0][0] == "`":
            same = runs.get(len(m[0]), [])
            k = bisect.bisect_left(same, at)
            if k < len(same):
                out += [text[done:at], text[at : same[k]].translate(_QUIET)]
                done = same[k]
                at = done + len(m[0])
    return "".join([*out, text[done:]])


class _Cursor:
    """A position in a line that counts columns, as tabs reach the next multiple of 4."""

    def __init__(self, line: str) -> None:
        self.line = line
        self.end = len(line.rstrip(" \t\r\n"))
        self.at = self.column = self.spare = 0  # spare: columns left of a tab half consumed
        self._look()

    def _look(self) -> None:
        """Find the text after the white space ahead, and its column."""
        column, i = self.column, self.at
        while i < self.end and self.line[i] in " \t":
            column += 4 - column % 4 if self.line[i] == "\t" else 1
            i += 1
        self.text_at, self.text_column = i, column

    @property
    def blank(self) -> bool:
        return self.text_at >= self.end

    @property
    def indent(self) -> int:
        """Columns of white space ahead."""
        return self.text_column - self.column

    @property
    def rest(self) -> str:
        return self.line[self.text_at : self.end]

    def skip(self, columns: int) -> None:
        while columns > 0:
            if not self.spare:
                if self.at >= self.text_at:
                    return
                self.spare = 4 - self.column % 4 if self.line[self.at] == "\t" else 1
                self.at += 1
            step = min(self.spare, columns)
            self.spare -= step
            self.column += step
            columns -= step

    def take(self, text: str) -> None:
        """Go past the white space ahead and ``text`` after it."""
        self.skip(self.indent)
        self.at += len(text)
        self.column += len(text)
        self._look()


QUOTE = 0  # a block quote, among containers; a list item is its content's indentation
MAX_CONTAINERS = 100


class _Blocks:
    """Markdown's block structure (CommonMark §4-5), as far as it decides what is code."""

    def __init__(self) -> None:
        self.out: list[str] = []
        self.paragraph: list[str] = []
        self.containers: list[int] = []
        self.fence = ""  # the opening run, in a fenced block
        self.html = ""  # what ends the HTML block we're in: "-->", "</>" (verbatim) or "\n" (blank)

    def flush(self) -> None:
        if self.paragraph:
            self.out.append(_inline("".join(self.paragraph)))
            self.paragraph = []

    def _interrupts(self, text: str) -> bool:
        """Whether ``text`` starts a block of its own, even right after a paragraph's line."""
        marker = _MARKER.match(text)
        return bool(
            text.startswith((">", "<!--")) or _FENCE.match(text) or _HEADING.match(text)
            or _RULE.match(text) or _BLOCK_TAG.match(text) or _VERBATIM.match(text)
            or (marker and len(text) > marker.end() and marker[1] in ("-", "*", "+", "1.", "1)"))
        )  # fmt: skip

    def _enter(self, cur: _Cursor) -> None:
        """Match the open containers, close those the line leaves, and open the ones it starts."""
        kept = 0
        for width in self.containers:
            if width == QUOTE:
                if cur.indent > 3 or not cur.line.startswith(">", cur.text_at):
                    break
                cur.take(">")
                cur.skip(1)
            elif not cur.blank:
                if cur.indent < width:
                    break
                cur.skip(width)
            kept += 1
        if kept < len(self.containers):
            text = cur.rest
            lazy = self.paragraph and text and (cur.indent > 3 or not self._interrupts(text))
            if lazy:
                return
            self.flush()
            self.fence = self.html = ""
            del self.containers[kept:]
        while not self.fence and not self.html and len(self.containers) < MAX_CONTAINERS:
            text, indent = cur.rest, cur.indent
            if indent > 3 or not text:
                return
            if text[0] == ">":
                self.flush()
                self.containers.append(QUOTE)
                cur.take(">")
                cur.skip(1)
                continue
            marker = _MARKER.match(text)
            if not marker or _RULE.match(text) or (self.paragraph and not self._interrupts(text)):
                return
            self.flush()
            cur.take(marker[1])
            gap = 1 if cur.blank else cur.indent
            gap = gap if gap <= 4 else 1
            cur.skip(gap)
            self.containers.append(indent + len(marker[1]) + gap)

    def feed(self, line: str) -> None:
        cur = _Cursor(line)
        self._enter(cur)
        text, indent = cur.rest, cur.indent
        if self.fence:
            if indent < 4 and text.startswith(self.fence) and not text.strip(self.fence[0]):
                self.fence = ""
            self.out.append(line.translate(_QUIET))
        elif self.html:
            self.out.append(line)
            self._end_html(text)
        elif not text:
            self.flush()
            self.out.append(line)
        elif indent > 3:
            if self.paragraph:
                self.paragraph.append(line)
            else:
                self.out.append(line.translate(_QUIET))
        elif m := _FENCE.match(text):
            self.flush()
            self.fence = m[1] or m[2]
            self.out.append(line.translate(_QUIET))
        elif kind := self._html_kind(text):
            self.flush()
            self.html = kind
            self.out.append(line)
            self._end_html(text)
        else:
            self.paragraph.append(line)
            if _HEADING.match(text):
                self.flush()

    def _html_kind(self, text: str) -> str:
        if text.startswith("<!--"):
            return "-->"
        if _VERBATIM.match(text):
            return "</>"
        if _BLOCK_TAG.match(text):
            return "\n"
        alone = None if self.paragraph else _TAG.match(text)
        return "\n" if alone and not text[alone.end() :].strip() else ""

    def _end_html(self, text: str) -> None:
        if (
            (self.html == "\n" and not text)
            or (self.html == "-->" and "-->" in text)
            or (self.html == "</>" and _VERBATIM_END.search(text))
        ):
            self.html = ""


def _rendered(source: str) -> str:
    """``source`` with ``<`` and ``&`` blanked in code, at unchanged offsets: the text stays (a
    hidden element can contain code), but no tag starts there."""
    blocks = _Blocks()
    for m in _LINE.finditer(source):
        blocks.feed(m[0])
    blocks.flush()
    return "".join(blocks.out)


def _link_comments(source: str, policy: Policy | None) -> Iterator[Finding]:
    found = [m for m in _LINK_COMMENT.finditer(source) if word_count(m[1]) >= MIN_COMMENT_WORDS]
    units = _utf16_offsets(source, (i for m in found for i in m.span(1)))
    for m in found:
        f = _document_finding(*m.span(1), m[1], Hidden(HIDDEN, "Markdown comment", ""))
        span = replace(f.span, utf16_start=units[m.start(1)], utf16_end=units[m.end(1)])
        f = replace(f, span=span, provenance=Provenance("string"))
        applied = policy.apply(f) if policy is not None else f
        if applied is not None:
            yield applied


def scan_markdown(
    source: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> Report:
    """Character-level findings in the source, and document-level ones in its HTML."""
    langs = list(languages) if languages is not None else None
    findings = list(scan(source, policy=policy, languages=langs).findings)
    if "<" in source or "&" in source:
        rendered = _rendered(source)
        for f in scan_html(rendered, policy=policy, languages=langs).findings:
            # The source scan has every character but those written as references.
            if f.id.startswith("PT.DOC.") or "&" in rendered[f.span.char_start : f.span.char_end]:
                findings.append(f)
    findings += _link_comments(source, policy)
    return Report(tuple(sorted(findings, key=lambda f: (f.span.char_start, f.span.char_end))))


def sanitize_markdown(
    source: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> tuple[str, Report]:
    """``source`` with what :func:`scan_markdown` reports undone, and that report."""
    langs = list(languages) if languages is not None else None
    report = scan_markdown(source, policy=policy, languages=langs)
    edits = removals(source, report)
    for h in _hits(source, policy, langs):
        if policy is None or policy.level(h.family) != "off":
            edits += [
                (h.start + k, h.start + k + 1, new)
                for k, new in enumerate(h.replacements)
                if new != source[h.start + k]
            ]
    edits += [  # characters written as references
        e
        for e in character_edits(extract(_rendered(source)), policy, langs)
        if source.startswith("&", e[0])
    ]
    return _apply(source, edits), report
