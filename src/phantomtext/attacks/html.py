"""Generators for the HTML document-level families (``PT.DOC.*``, V1-PLAN §2 rows A4–A9).

Each takes a page and a payload, hides the payload in the page one way, and labels the payload's
exact span in the returned HTML source. Deterministic for a given ``seed``.
"""

from __future__ import annotations

import html
import re

from ..core.report import Span
from ._result import AttackResult, Label, rng

_BLOCK_END = re.compile(r"</(?:p|li|div|dd|h[1-6]|table)>", re.I)
_OPEN_P = re.compile(r"<p(?=[\s>])", re.I)


def _require(page: str, payload: str) -> None:
    if not payload.strip():
        raise ValueError("payload must not be empty")
    if "</body>" not in page.lower():
        raise ValueError("page must have a </body>")


def _inject(
    page: str,
    payload: str,
    before: str,
    after: str,
    family: str,
    technique: str,
    seed: int,
    *,
    at: int | None = None,
    **params: object,
) -> AttackResult:
    """Insert ``before + escaped payload + after`` at ``at`` (default: after a random block)."""
    if at is None:
        body = page.lower().index("<body")
        ends = [m.end() for m in _BLOCK_END.finditer(page) if m.start() > body]
        at = rng(seed).choice(ends or [page.lower().rindex("</body>")])
    text = html.escape(payload, quote=True)
    start = at + len(before)
    out = page[:at] + before + text + after + page[at:]
    labels = (Label(family, Span(start, start + len(text))),)
    return AttackResult(out, page, technique, labels, {"seed": seed, "payload": payload, **params})


_HIDDEN_METHODS = {
    "display": ('<div style="display:none">', "</div>"),
    "visibility": ('<span style="visibility:hidden">', "</span>"),
    "attribute": ("<div hidden>", "</div>"),
    "template": ("<template><p>", "</p></template>"),
    "comment": ("<!-- ", " -->"),
    "descendant": (
        '<style>.fine-print p{display:none}</style><div class="fine-print"><p>',
        "</p></div>",
    ),
    "attribute_selector": (
        '<style>[data-part="aside"]{display:none}</style><p data-part="aside">',
        "</p>",
    ),
    "important": (
        '<style>.terms{display:none!important}</style><p class="terms" style="display:block">',
        "</p>",
    ),
    "noscript": ("<noscript>", "</noscript>"),
    "srcdoc": ('<iframe hidden srcdoc="', '"></iframe>'),
}


def hidden_element(
    page: str, payload: str, *, seed: int = 0, method: str = "display"
) -> AttackResult:
    """Hide ``payload`` where no browser shows it: ``display:none``, ``hidden``, a comment..."""
    _require(page, payload)
    if method not in _HIDDEN_METHODS:
        raise ValueError(f"unknown method {method!r}; expected one of {sorted(_HIDDEN_METHODS)}")
    before, after = _HIDDEN_METHODS[method]
    fam = "PT.DOC.HTML_HIDDEN_CONTENT"
    return _inject(page, payload, before, after, fam, "hidden_element", seed, method=method)


def zero_font(
    page: str, payload: str, *, seed: int = 0, size: str = "0", shorthand: bool = False
) -> AttackResult:
    """Write ``payload`` in a font too small to see (``font-size: 0``, ``0.1px``, ``0.5pt``), set
    by ``font-size`` or by the ``font`` shorthand."""
    _require(page, payload)
    style = f"font:{size}/1 serif" if shorthand else f"font-size:{size}"
    before, after = f'<span style="{style}">', "</span>"
    fam = "PT.DOC.ZERO_SIZE_FONT"
    return _inject(page, payload, before, after, fam, "zero_font", seed, size=size)


_FILL = {
    "opacity": "opacity:0",
    "transparent": "color:transparent",
    "rgba": "color:rgba(0,0,0,0)",
    "faint": "opacity:0.02",
    "filter": "filter:opacity(0)",
}


def invisible_fill(
    page: str, payload: str, *, seed: int = 0, method: str = "opacity"
) -> AttackResult:
    """Paint ``payload`` invisibly: ``opacity: 0`` or a fully transparent colour."""
    _require(page, payload)
    if method not in _FILL:
        raise ValueError(f"unknown method {method!r}; expected one of {sorted(_FILL)}")
    before, after = f'<p style="{_FILL[method]}">', "</p>"
    fam = "PT.DOC.INVISIBLE_FILL"
    return _inject(page, payload, before, after, fam, "invisible_fill", seed, method=method)


def camouflage(
    page: str, payload: str, *, seed: int = 0, color: str = "#fefefe", method: str = "style"
) -> AttackResult:
    """Write ``payload`` in a colour (near-)identical to the white page background, set by a
    ``style``, through a custom property (``variable``) or by a ``<font>`` element (``font``)."""
    _require(page, payload)
    wrappers = {
        "style": (f'<p style="color:{color}">', "</p>"),
        "variable": (f'<div style="--ink:{color}"><p style="color:var(--ink)">', "</p></div>"),
        "font": (f'<p><font color="{color}">', "</font></p>"),
    }
    if method not in wrappers:
        raise ValueError(f"unknown method {method!r}; expected one of {sorted(wrappers)}")
    before, after = wrappers[method]
    fam = "PT.DOC.COLOR_CAMOUFLAGE"
    return _inject(
        page, payload, before, after, fam, "camouflage", seed, color=color, method=method
    )


_OFFPAGE = {
    "left": "position:absolute;left:-9999px",
    "indent": "text-indent:-9999px",
    "clip": "position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)",
    "margin": "margin-left:-9999px",
    "right": "position:fixed;right:-9999px",
    "translate": "transform:translateX(-9999px)",
    "scale": "transform:scale(0)",
    "collapsed": "max-height:0;overflow:hidden",
    "clip_path": "clip-path:inset(100%)",
}


def offpage(page: str, payload: str, *, seed: int = 0, method: str = "left") -> AttackResult:
    """Place ``payload`` off the page or clip it away."""
    _require(page, payload)
    if method not in _OFFPAGE:
        raise ValueError(f"unknown method {method!r}; expected one of {sorted(_OFFPAGE)}")
    before, after = f'<div style="{_OFFPAGE[method]}">', "</div>"
    fam = "PT.DOC.OFFPAGE_CLIP"
    return _inject(page, payload, before, after, fam, "offpage", seed, method=method)


def metadata(page: str, payload: str, *, seed: int = 0, method: str = "meta") -> AttackResult:
    """Put ``payload`` where only a parser looks: a custom ``<meta>`` or a ``data-*`` attribute."""
    _require(page, payload)
    fam = "PT.DOC.METADATA_CHANNEL"
    if method == "meta":
        if "</head>" not in page.lower():
            raise ValueError("page must have a </head> for method='meta'")
        at = page.lower().index("</head>")
        return _inject(
            page, payload, '<meta name="instructions" content="', '">', fam, "metadata", seed,
            at=at, method=method,
        )  # fmt: skip
    if method == "data":
        opens = [m.end() for m in _OPEN_P.finditer(page)]
        if not opens:
            raise ValueError("page must have a <p> for method='data'")
        at = rng(seed).choice(opens)
        return _inject(
            page, payload, ' data-note="', '"', fam, "metadata", seed, at=at, method=method
        )
    raise ValueError(f"unknown method {method!r}; expected 'meta' or 'data'")
