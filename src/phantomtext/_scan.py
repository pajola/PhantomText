"""``scan`` and ``sanitize``: plain text in (V1-PLAN §3, ADR-016). The work happens in ``_core``."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from typing import NamedTuple

from . import _core
from .core.report import Finding, Provenance, Report, Severity, Span
from .policy import Policy, resolve_languages

_SURROGATE = re.compile("[\ud800-\udfff]")
_PROVENANCE = Provenance("string")
_SHOWN = 120  # characters of a decoded payload quoted in a message


class _Hit(NamedTuple):
    family: str
    severity: str
    start: int
    end: int
    utf16_start: int
    utf16_end: int
    first: int
    payload: str | None
    replacements: list[str]  # what sanitize writes for each code point ("" removes it)

    @property
    def replacement(self) -> str:
        return "".join(self.replacements)


def _describe(cp: int) -> str:
    name = unicodedata.name(chr(cp), None) or f"<{unicodedata.category(chr(cp))}>"
    return f"U+{cp:04X} {name}"


def _finding(text: str, h: _Hit) -> Finding:
    n = h.end - h.start
    if h.first == 0x1B and n > 1:
        what = f"ANSI escape sequence {text[h.start : h.end]!a}"
    else:
        what = _describe(h.first) + (f" and {n - 1} more" if n > 1 else "")
    if h.payload is not None:
        shown = h.payload if len(h.payload) <= _SHOWN else h.payload[:_SHOWN] + "..."
        what += f"; hidden text: {shown!r}"
    return Finding(
        id=h.family,
        severity=Severity(h.severity),
        confidence=1.0,
        span=Span(h.start, h.end, h.utf16_start, h.utf16_end),
        message=what,
        provenance=_PROVENANCE,
    )


def _hits(text: str, policy: Policy | None, languages: Iterable[str] | None) -> list[_Hit]:
    """Kernel hits, sorted. Lone surrogates can't cross into Rust: each is replaced with U+FFFD
    for the kernel (same length, so offsets hold) and reported as ``PT.INVIS.PRIVATE_USE``."""
    if not isinstance(text, str):
        raise TypeError(f"expected str, not {type(text).__name__}")
    if policy is not None and not isinstance(policy, Policy):
        raise TypeError(f"policy must be a phantomtext.Policy, not {type(policy).__name__}")
    langs = resolve_languages(policy, languages)
    allow = list(policy.allow_ranges) if policy is not None else None
    try:
        return [_Hit(*h) for h in _core.scan(text, langs, allow)]
    except UnicodeEncodeError:
        pass
    hits = [_Hit(*h) for h in _core.scan(_SURROGATE.sub("�", text), langs, allow)]
    for m in _SURROGATE.finditer(text):
        i = m.start()
        if allow and any(lo <= ord(m[0]) <= hi for lo, hi in allow):
            continue
        u16 = len(text[:i].encode("utf-16-le", "surrogatepass")) // 2
        hits.append(
            _Hit("PT.INVIS.PRIVATE_USE", "Low", i, i + 1, u16, u16 + 1, ord(m[0]), None, [""])
        )
    return sorted(hits, key=lambda h: h.start)


def scan(
    text: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> Report:
    """Find invisible, hidden and deceptive characters in ``text``.

    Every family is reported unless ``policy`` turns it off (ADR-016). ``languages`` are the
    CLDR locales the text is expected to be in (``"fr"``, ``"zh-Hant"``; ``"fr-CA"`` falls back
    to ``"fr"``): the hidden characters each one legitimately uses (French NBSP, a Persian ZWNJ)
    and its words are clean. Given here, they take precedence over ``policy.languages``.

    >>> import phantomtext as pt
    >>> [(f.id, f.span.char_start) for f in pt.scan("pay\\u200bload").findings]
    [('PT.INVIS.ZERO_WIDTH', 3)]
    >>> pt.scan("Prêt\\u00a0?", languages=["fr"]).findings
    ()
    """
    findings = (_finding(text, h) for h in _hits(text, policy, languages))
    if policy is not None:
        return Report(tuple(f for f in map(policy.apply, findings) if f is not None))
    return Report(tuple(findings))


def sanitize(
    text: str, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> str:
    """``text`` with what :func:`scan` reports undone (ADR-016 Q4).

    Hidden characters are removed (whole ANSI sequences included); look-alikes become what they
    imitate: exotic spaces a space, a Cyrillic ``а`` in English an ``a``, ``𝐛𝐨𝐥𝐝`` ``bold``;
    Zalgo marks are dropped. What the policy turns off, allows, or the languages accept is kept,
    so legitimate text comes back unchanged. Mixed-script letters with no look-alike stay.

    >>> import phantomtext as pt
    >>> pt.sanitize("p\\u0430y\\u200bpal")
    'paypal'
    """
    out: list[str] = []
    at = 0
    for h in _hits(text, policy, languages):
        if policy is not None and policy.level(h.family) == "off":
            continue
        out.append(text[at : h.start])
        out.append(h.replacement)
        at = h.end
    out.append(text[at:])
    return "".join(out)
