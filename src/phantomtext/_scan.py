"""``scan``: plain text in, :class:`Report` out (V1-PLAN §3). The work happens in ``_core``."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from . import _core
from .core.report import Finding, Provenance, Report, Severity, Span

_SURROGATE = re.compile("[\ud800-\udfff]")
_PROVENANCE = Provenance("string")
_SHOWN = 120  # characters of a decoded payload quoted in a message


def _describe(cp: int) -> str:
    name = unicodedata.name(chr(cp), None) or f"<{unicodedata.category(chr(cp))}>"
    return f"U+{cp:04X} {name}"


def _finding(
    text: str,
    family: str,
    severity: str,
    start: int,
    end: int,
    u16_start: int,
    u16_end: int,
    first: int,
    payload: str | None = None,
) -> Finding:
    n = end - start
    if first == 0x1B and n > 1:
        what = f"ANSI escape sequence {text[start:end]!a}"
    else:
        what = _describe(first) + (f" and {n - 1} more" if n > 1 else "")
    if payload is not None:
        shown = payload if len(payload) <= _SHOWN else payload[:_SHOWN] + "..."
        what += f"; hidden text: {shown!r}"
    return Finding(
        id=family,
        severity=Severity(severity),
        confidence=1.0,
        span=Span(start, end, u16_start, u16_end),
        message=what,
        provenance=_PROVENANCE,
    )


def _surrogates(text: str) -> tuple[str, list[Finding]]:
    """Lone surrogates can't cross into Rust: replace each with U+FFFD (same length, so
    offsets hold) and report it as ``PT.INVIS.PRIVATE_USE``."""
    findings = []
    for m in _SURROGATE.finditer(text):
        i = m.start()
        u16 = len(text[:i].encode("utf-16-le", "surrogatepass")) // 2
        findings.append(
            _finding(text, "PT.INVIS.PRIVATE_USE", "Low", i, i + 1, u16, u16 + 1, ord(m[0]))
        )
    return _SURROGATE.sub("\ufffd", text), findings


def scan(text: str, *, languages: Iterable[str] | None = None) -> Report:
    """Find invisible, hidden and deceptive characters in ``text``.

    ``languages`` are the CLDR locales the text is expected to be in (``"fr"``, ``"en"``,
    ``"zh-Hant"``; ``"fr-CA"`` falls back to ``"fr"``). Each one makes the hidden characters
    it legitimately uses (French NBSP, a Persian ZWNJ) and its words clean. Without them,
    scripts are inferred from the text.

    >>> import phantomtext as pt
    >>> [(f.id, f.span.char_start) for f in pt.scan("pay\\u200bload").findings]
    [('PT.INVIS.ZERO_WIDTH', 3)]
    >>> pt.scan("Prêt\\u00a0?", languages=["fr"]).findings
    ()
    """
    if not isinstance(text, str):
        raise TypeError(f"scan() takes str, not {type(text).__name__}")
    if isinstance(languages, str):
        raise TypeError("languages must be a list of locale names, e.g. ['fr'], not a str")
    langs = list(languages) if languages is not None else None
    extra: list[Finding] = []
    try:
        hits = _core.scan(text, langs)
    except UnicodeEncodeError:
        text, extra = _surrogates(text)
        hits = _core.scan(text, langs)
    findings = [_finding(text, *h) for h in hits]
    if extra:
        findings = sorted(findings + extra, key=lambda f: f.span.char_start)
    return Report(tuple(findings))
