"""Markdown: the plain-text scan of the source, plus what its embedded HTML hides.

Offsets are into the source. Raw HTML in Markdown is judged as :mod:`.html` judges a page, except
in code (fenced, indented or inline), where it's shown, not rendered. ``[//]: # (text)``, a link
definition nothing refers to, is Markdown's own way of writing a comment.
"""

from __future__ import annotations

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

_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
_LIST = re.compile(r" {0,3}(?:[-*+]|[0-9]{1,9}[.)])[ \t]")
_HTML_BLOCK = re.compile(r" {0,3}</?[a-zA-Z]")  # a comment ends at its `-->` instead
_TICKS = re.compile(r"`+")
_LINK_COMMENT = re.compile(
    r"^ {0,3}\[[^\[\]\n]{1,200}\]:[ \t]*(?:#|<>|<#>)[ \t]+[\"'(](.*)[\"')][ \t]*$", re.M
)
_QUIET = str.maketrans("<&", "  ")


def _inline(line: str) -> str:
    """``line`` with ``<`` and ``&`` blanked inside its code spans."""
    ticks = [(m.start(), m.end()) for m in _TICKS.finditer(line)]
    later: dict[int, list[int]] = {}  # length -> the runs of that length, last first
    for k in range(len(ticks) - 1, -1, -1):
        later.setdefault(ticks[k][1] - ticks[k][0], []).append(k)
    out, at, k = [], 0, 0
    while k < len(ticks):
        start, end = ticks[k]
        same = later[end - start]
        while same and same[-1] <= k:
            same.pop()
        if not same:
            k += 1
            continue
        close = same[-1]
        out += [line[at:end], line[end : ticks[close][0]].translate(_QUIET)]
        at, k = ticks[close][0], close + 1
    return "".join([*out, line[at:]])


def _rendered(source: str) -> str:
    """``source`` with ``<`` and ``&`` blanked in code, at unchanged offsets: the text stays (a
    hidden element can contain code), but no tag starts there."""
    out: list[str] = []
    fence = ""
    comment = block = in_list = False
    blank = True  # the line before was blank, or indented code
    for line in source.splitlines(keepends=True):
        empty = not line.strip()
        m = _FENCE.match(line)
        if comment:
            comment = "-->" not in line
        elif fence:
            if m and m[1].startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            line = line.translate(_QUIET)
        elif block and not empty:
            comment = line.rfind("<!--") > line.rfind("-->")
        elif m:
            fence = m[1]
            line = line.translate(_QUIET)
        elif blank and not empty and not in_list and line.startswith(("    ", "\t")):
            line = line.translate(_QUIET)
            out.append(line)
            continue  # `blank` stays: the code can go on
        else:
            if not empty and not line[0].isspace():
                in_list = False
            in_list = in_list or bool(_LIST.match(line))
            block = bool(_HTML_BLOCK.match(line))
            if not block:
                line = _inline(line)
            comment = line.rfind("<!--") > line.rfind("-->")
        blank = empty
        out.append(line)
    return "".join(out)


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
