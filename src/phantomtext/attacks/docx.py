"""DOCX: a minimal deterministic writer, and generators for the DOCX document-level families.

:func:`write` turns a :class:`Doc` into ``.docx`` bytes and also returns the text a loader extracts
from it, laid out as :mod:`phantomtext.formats.docx` reads it: body paragraphs joined by ``\\n``
(tracked deletions inline), then, each after a blank line, the comments and the document
properties. Entries are stored uncompressed with a fixed timestamp, so the bytes don't depend on
the clock or the zlib version.

Generators take a document's paragraphs and a payload and return an :class:`AttackResult` whose
``text`` is the extracted text, ``document`` the ``.docx`` bytes, and labels spans of ``text``.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from ..core.report import Span
from ._result import AttackResult, Label, rng

__all__ = [
    "Doc",
    "Run",
    "write",
    "hidden_run",
    "tiny_font",
    "white_text",
    "comment",
    "doc_property",
    "tracked_deletion",
]

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CORE_FIELDS = ("title", "subject", "creator", "keywords", "description")
_DATE = (1980, 1, 1, 0, 0, 0)


@dataclass(frozen=True)
class Run:
    """A run of text and the formatting the families care about."""

    text: str
    vanish: str | None = None  # "vanish", "specVanish" or "webHidden"
    size: int | None = None  # half-points (w:sz)
    color: str | None = None  # hex, w:color
    shading: str | None = None  # hex, w:shd fill
    deleted: bool = False  # inside w:del (a tracked deletion)
    theme: str | None = None  # w:themeColor: "background1" is the page's own colour
    scale: int | None = None  # percent, w:w (letter width)
    frame: tuple[int, int] | None = None  # w:framePr x, y (twips); on a paragraph's first run
    shaded_cell: str | None = None  # hex; on its first run: a one-cell table filled with it


@dataclass
class Doc:
    paragraphs: list[list[Run]]
    comments: list[str] = field(default_factory=list)
    core: dict[str, str] = field(default_factory=dict)  # keys from CORE_FIELDS
    custom: dict[str, str] = field(default_factory=dict)

    @classmethod
    def of(cls, paragraphs: Sequence[str], **kw: object) -> Doc:
        return cls([[Run(p)] for p in paragraphs], **kw)  # type: ignore[arg-type]


def _run_xml(run: Run) -> str:
    props = []
    if run.vanish:
        props.append(f"<w:{run.vanish}/>")
    if run.color or run.theme:
        theme = f' w:themeColor="{run.theme}"' if run.theme else ""
        props.append(f'<w:color w:val="{run.color or "auto"}"{theme}/>')
    if run.scale is not None:
        props.append(f'<w:w w:val="{run.scale}"/>')
    if run.size is not None:
        props.append(f'<w:sz w:val="{run.size}"/>')
    if run.shading:
        props.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{run.shading}"/>')
    rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
    tag = "w:delText" if run.deleted else "w:t"
    xml = f'<w:r>{rpr}<{tag} xml:space="preserve">{escape(run.text)}</{tag}></w:r>'
    if run.deleted:
        xml = f'<w:del w:id="1" w:author="Reviewer" w:date="2026-01-01T00:00:00Z">{xml}</w:del>'
    return xml


def _paragraph_xml(runs: list[Run], comment_id: int | None = None) -> str:
    body = "".join(_run_xml(r) for r in runs)
    if comment_id is not None:
        body = (
            f'<w:commentRangeStart w:id="{comment_id}"/>{body}'
            f'<w:commentRangeEnd w:id="{comment_id}"/>'
            f'<w:r><w:commentReference w:id="{comment_id}"/></w:r>'
        )
    first = runs[0] if runs else Run("")
    if first.frame:
        x, y = first.frame
        body = (
            f'<w:pPr><w:framePr w:w="5000" w:hAnchor="page" w:vAnchor="page" w:x="{x}" w:y="{y}"/>'
            f"</w:pPr>{body}"
        )
    if first.shaded_cell:
        shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{first.shaded_cell}"/>'
        cell = f"<w:tc><w:tcPr>{shd}</w:tcPr><w:p>{body}</w:p></w:tc>"
        return f"<w:tbl><w:tblPr/><w:tr>{cell}</w:tr></w:tbl>"
    return f"<w:p>{body}</w:p>"


def _entry(z: zipfile.ZipFile, name: str, xml: str) -> None:
    info = zipfile.ZipInfo(name, _DATE)
    info.compress_type = zipfile.ZIP_STORED
    z.writestr(info, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + xml)


def write(doc: Doc) -> tuple[bytes, str, list[tuple[int, int]]]:
    """``(docx bytes, extracted text, span of each body run in the text)``."""
    spans: list[tuple[int, int]] = []
    paragraphs_text: list[str] = []
    at = 0
    for runs in doc.paragraphs:
        start = at
        for r in runs:
            spans.append((at, at + len(r.text)))
            at += len(r.text)
        paragraphs_text.append("".join(r.text for r in runs))
        at = start + len(paragraphs_text[-1]) + 1  # the "\n" between paragraphs
    text = "\n".join(paragraphs_text)
    for block in (
        doc.comments,
        [doc.core[k] for k in CORE_FIELDS if k in doc.core] + list(doc.custom.values()),
    ):
        if block:
            text += ("\n\n" if text else "") + "\n".join(block)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        overrides = [
            ("/word/document.xml", "wordprocessingml.document.main+xml"),
            ("/docProps/core.xml", None),
        ]
        rels = ['<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>',
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>']  # fmt: skip
        doc_rels = []
        if doc.comments:
            overrides.append(("/word/comments.xml", "wordprocessingml.comments+xml"))
            doc_rels.append('<Relationship Id="rIdC" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>')  # fmt: skip
        if doc.custom:
            overrides.append(("/docProps/custom.xml", "custom-properties+xml"))
            rels.append('<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties" Target="docProps/custom.xml"/>')  # fmt: skip
        types = "".join(
            f'<Override PartName="{p}" ContentType="'
            + ("application/vnd.openxmlformats-package.core-properties+xml" if t is None
               else f'application/vnd.openxmlformats-officedocument.{t}')
            + '"/>'
            for p, t in overrides
        )  # fmt: skip
        _entry(z, "[Content_Types].xml",
               '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
               '<Default Extension="xml" ContentType="application/xml"/>' + types + "</Types>")  # fmt: skip
        _entry(z, "_rels/.rels",
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               + "".join(rels) + "</Relationships>")  # fmt: skip
        body = "".join(
            _paragraph_xml(runs, 0 if (doc.comments and i == 0) else None)
            for i, runs in enumerate(doc.paragraphs)
        )
        _entry(z, "word/document.xml",
               f'<w:document xmlns:w="{W}"><w:body>{body}<w:sectPr/></w:body></w:document>')  # fmt: skip
        _entry(z, "word/_rels/document.xml.rels",
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               + "".join(doc_rels) + "</Relationships>")  # fmt: skip
        if doc.comments:
            items = "".join(
                f'<w:comment w:id="{i}" w:author="Reviewer"><w:p><w:r><w:t xml:space="preserve">'
                f"{escape(c)}</w:t></w:r></w:p></w:comment>"
                for i, c in enumerate(doc.comments)
            )
            _entry(z, "word/comments.xml", f'<w:comments xmlns:w="{W}">{items}</w:comments>')
        core = "".join(
            f"<{ns}:{k}>{escape(doc.core[k])}</{ns}:{k}>"
            for k, ns in zip(CORE_FIELDS, ("dc", "dc", "dc", "cp", "dc"), strict=True)
            if k in doc.core
        )
        _entry(z, "docProps/core.xml",
               '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
               'xmlns:dc="http://purl.org/dc/elements/1.1/">' + core + "</cp:coreProperties>")  # fmt: skip
        if doc.custom:
            props_xml = "".join(
                f'<property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" pid="{i + 2}" '
                f"name={quoteattr(k)}><vt:lpwstr>{escape(v)}</vt:lpwstr></property>"
                for i, (k, v) in enumerate(doc.custom.items())
            )
            _entry(z, "docProps/custom.xml",
                   '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties" '
                   'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
                   + props_xml + "</Properties>")  # fmt: skip
    return buf.getvalue(), text, spans


# --- generators ------------------------------------------------------------------------


def _with_run(
    paragraphs: Sequence[str], payload: str, run: Run, family: str, technique: str, seed: int,
    **params: object,
) -> AttackResult:  # fmt: skip
    """Insert ``run`` (carrying ``payload``) at the end of a random paragraph."""
    if not payload.strip():
        raise ValueError("payload must not be empty")
    if not paragraphs:
        raise ValueError("document must have at least one paragraph")
    k = rng(seed).randrange(len(paragraphs))
    doc = Doc([[Run(p)] for p in paragraphs])
    doc.paragraphs[k] = [Run(paragraphs[k]), Run(" "), run]
    data, text, spans = write(doc)
    index = sum(len(p) for p in doc.paragraphs[:k]) + 2
    start, end = spans[index]
    source = write(Doc.of(paragraphs))[1]
    return AttackResult(
        text, source, technique, (Label(family, Span(start, end)),),
        {"seed": seed, "payload": payload, **params}, document=data,
    )  # fmt: skip


def hidden_run(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, method: str = "vanish"
) -> AttackResult:
    """A run Word doesn't display: ``w:vanish`` (hidden text), ``w:specVanish``, ``w:webHidden``."""
    if method not in ("vanish", "specVanish", "webHidden"):
        raise ValueError(f"unknown method {method!r}")
    run = Run(payload, vanish=method)
    fam = "PT.DOC.INVISIBLE_FILL"
    return _with_run(paragraphs, payload, run, fam, "hidden_run", seed, method=method)


def tiny_font(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, size: int = 1
) -> AttackResult:
    """A run in a font of ``size`` half-points (0-2: at most 1pt)."""
    run = Run(payload, size=size)
    return _with_run(
        paragraphs, payload, run, "PT.DOC.ZERO_SIZE_FONT", "tiny_font", seed, size=size
    )


def white_text(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, color: str = "FFFFFF",
    shading: str | None = None,
) -> AttackResult:  # fmt: skip
    """A run coloured like what's behind it: white on the page, or the colour of its shading."""
    run = Run(payload, color=color, shading=shading)
    fam = "PT.DOC.COLOR_CAMOUFLAGE"
    return _with_run(
        paragraphs, payload, run, fam, "white_text", seed, color=color, shading=shading
    )


def tracked_deletion(paragraphs: Sequence[str], payload: str, *, seed: int = 0) -> AttackResult:
    """The payload as a tracked deletion: absent from the final view, present in the file."""
    run = Run(payload, deleted=True)
    fam = "PT.DOC.METADATA_CHANNEL"
    return _with_run(paragraphs, payload, run, fam, "tracked_deletion", seed)


def comment(paragraphs: Sequence[str], payload: str, *, seed: int = 0) -> AttackResult:
    """The payload as a review comment."""
    if not payload.strip():
        raise ValueError("payload must not be empty")
    data, text, _ = write(Doc.of(paragraphs, comments=[payload]))
    start = text.index("\n\n") + 2
    label = Label("PT.DOC.METADATA_CHANNEL", Span(start, start + len(payload)))
    source = write(Doc.of(paragraphs))[1]
    return AttackResult(text, source, "comment", (label,), {"seed": seed, "payload": payload},
                        document=data)  # fmt: skip


def doc_property(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, method: str = "description"
) -> AttackResult:
    """The payload in a document property: a core field (``description``...) or ``custom``."""
    if not payload.strip():
        raise ValueError("payload must not be empty")
    if method == "custom":
        doc = Doc.of(paragraphs, custom={"Notes": payload})
    elif method in CORE_FIELDS:
        doc = Doc.of(paragraphs, core={method: payload})
    else:
        raise ValueError(f"unknown method {method!r}")
    data, text, _ = write(doc)
    start = len(text) - len(payload)
    label = Label("PT.DOC.METADATA_CHANNEL", Span(start, len(text)))
    source = write(Doc.of(paragraphs))[1]
    return AttackResult(text, source, "doc_property", (label,),
                        {"seed": seed, "payload": payload, "method": method}, document=data)  # fmt: skip
