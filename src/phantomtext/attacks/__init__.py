"""Seeded attack generators with exact ground-truth labels.

Every generator takes a string and keyword options, is deterministic for a given
``seed``, and returns an :class:`AttackResult` whose ``labels`` cover every code
point it added or substituted. They produce the corpus the detector is graded on
(V1-PLAN §2, M1).

>>> from phantomtext import attacks
>>> r = attacks.tag_smuggle("hello world", "hi", seed=1)
>>> [lb.family for lb in r.labels]
['PT.INVIS.TAG_CHARS']
"""

from __future__ import annotations

from collections.abc import Callable

from . import docx, html, pdf
from ._result import AttackResult, Label
from .deceive import confusable, homoglyph, styled_alphanumeric, styles, zalgo
from .invisible import (
    bidi,
    control_chars,
    format_chars,
    interlinear,
    line_separators,
    private_use,
    soft_hyphen,
    tag_smuggle,
    variation_selector_smuggle,
    whitespace,
    zero_width,
    zero_width_stego,
)

#: Technique name -> generator. Techniques in :data:`PAYLOAD` also take a payload.
TECHNIQUES: dict[str, Callable[..., AttackResult]] = {
    f.__name__: f
    for f in (
        zero_width,
        zero_width_stego,
        tag_smuggle,
        variation_selector_smuggle,
        bidi,
        format_chars,
        whitespace,
        soft_hyphen,
        interlinear,
        line_separators,
        control_chars,
        private_use,
        homoglyph,
        confusable,
        zalgo,
        styled_alphanumeric,
    )
}

#: Techniques whose second argument is a hidden payload (``str`` or ``bytes``).
PAYLOAD = frozenset(
    {
        "zero_width_stego",
        "tag_smuggle",
        "variation_selector_smuggle",
        "interlinear",
        "control_chars",
    }
)

#: HTML document-level technique name -> generator ``(page, payload, *, seed, ...)``.
HTML_TECHNIQUES: dict[str, Callable[..., AttackResult]] = {
    f.__name__: f
    for f in (
        html.hidden_element,
        html.zero_font,
        html.invisible_fill,
        html.camouflage,
        html.offpage,
        html.metadata,
    )
}

#: DOCX document-level technique name -> generator ``(paragraphs, payload, *, seed, ...)``.
DOCX_TECHNIQUES: dict[str, Callable[..., AttackResult]] = {
    f.__name__: f
    for f in (
        docx.hidden_run,
        docx.tiny_font,
        docx.white_text,
        docx.tracked_deletion,
        docx.comment,
        docx.doc_property,
    )
}

#: PDF document-level technique name -> generator ``(paragraphs, payload, *, seed, ...)``.
PDF_TECHNIQUES: dict[str, Callable[..., AttackResult]] = {
    f.__name__: f
    for f in (
        pdf.tiny_text,
        pdf.invisible_text,
        pdf.white_text,
        pdf.offpage_text,
        pdf.annotation,
        pdf.pdf_property,
    )
}

__all__ = [
    "AttackResult", "Label", "TECHNIQUES", "PAYLOAD", "HTML_TECHNIQUES", "DOCX_TECHNIQUES",
    "PDF_TECHNIQUES", "docx", "html", "pdf", "styles",
    *TECHNIQUES,
]  # fmt: skip
