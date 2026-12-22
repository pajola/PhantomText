"""PDF: a minimal deterministic writer, and generators for the PDF document-level families.

:func:`write` lays a :class:`Doc` out on one Letter page and returns the PDF bytes with the text
a loader extracts from it (lines joined by ``\\n``, then annotation contents and document
properties, each block after a blank line), as :mod:`phantomtext.formats.pdf` reads it. Every
character goes through a ``ToUnicode`` CMap, so any Unicode text can be written (the glyphs drawn
are placeholders: these files test the text layer, not rendering). Output is byte-identical for
the same input.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

from ..core.report import Span
from ._result import AttackResult, Label, rng

__all__ = [
    "Doc", "Line", "write", "tiny_text", "invisible_text", "white_text", "offpage_text",
    "annotation", "pdf_property",
]  # fmt: skip

WIDTH, HEIGHT = 612, 792
LINE_CHARS = 90
INFO_FIELDS = ("Title", "Author", "Subject", "Keywords")
#: Codes with a visible glyph in WinAnsi Helvetica, so that every character but a space has ink.
CODES = (*range(0x21, 0x7F), *range(0xA1, 0xAD), *range(0xAE, 0x100))


@dataclass(frozen=True)
class Line:
    """One line of text and how it's painted."""

    text: str
    size: float = 10.0
    mode: int = 0  # text render mode (3: invisible)
    rgb: tuple[float, float, float] = (0.0, 0.0, 0.0)
    x: float = 72.0
    y: float | None = None  # default: the next line down
    box: tuple[float, float, float] | None = None  # fill of a full-width bar behind the line
    before: str = ""  # content operators run before the line and undone after it: `.01 0 0 .01 ...`
    after: str = ""  # ...and right after it: a shape painted over it
    alpha: float | None = None  # fill opacity
    hidden_layer: bool = False  # on a layer (optional content group) that's switched off


@dataclass
class Doc:
    paragraphs: list[list[Line]]
    annotations: list[str] = field(default_factory=list)
    info: dict[str, str] = field(default_factory=dict)  # keys from INFO_FIELDS
    image: bool = False  # a full-page image under the text (a scanned page)
    fields: list[str] = field(default_factory=list)  # values of hidden form fields
    xmp: str = ""  # dc:description in the XMP metadata

    @classmethod
    def of(cls, paragraphs: Sequence[str], **kw: object) -> Doc:
        return cls([wrap(p) for p in paragraphs], **kw)  # type: ignore[arg-type]


def wrap(paragraph: str, **style: object) -> list[Line]:
    """``paragraph`` as lines of at most :data:`LINE_CHARS`, broken after a space."""
    lines: list[Line] = []
    rest = paragraph
    while len(rest) > LINE_CHARS:
        cut = rest.rfind(" ", 0, LINE_CHARS) + 1 or LINE_CHARS
        lines.append(Line(rest[:cut], **style))  # type: ignore[arg-type]
        rest = rest[cut:]
    lines.append(Line(rest, **style))  # type: ignore[arg-type]
    return lines


def _pdf_string(s: str) -> str:
    """A PDF text string: UTF-16BE with BOM, hex-encoded."""
    return "<FEFF" + s.encode("utf-16-be").hex().upper() + ">"


def write(doc: Doc) -> tuple[bytes, str, list[list[int]]]:
    """``(pdf bytes, extracted text, per paragraph: text offset of each character + end)``."""
    lines = [line for para in doc.paragraphs for line in para]
    chars = sorted({c for line in lines for c in line.text} - {" "})
    fonts = [chars[i : i + len(CODES)] for i in range(0, len(chars), len(CODES))] or [[]]
    where = {c: (f, CODES[i]) for f, chunk in enumerate(fonts) for i, c in enumerate(chunk)}
    where[" "] = (0, 0x20)

    # Text layout, as the reader will extract it.
    index: list[list[int]] = []
    text = ""
    for para in doc.paragraphs:
        positions: list[int] = []
        for line in para:
            if text:
                text += "\n"
            positions.extend(range(len(text), len(text) + len(line.text)))
            text += line.text
        positions.append(len(text))
        index.append(positions)
    for block in (
        doc.annotations + doc.fields,
        [doc.info[k] for k in INFO_FIELDS if k in doc.info and k in ("Subject", "Keywords")]
        + ([doc.xmp] if doc.xmp else []),
    ):
        if block:
            text += ("\n\n" if text else "") + "\n".join(block)

    # Content stream: one Tm per line, each line's runs grouped by font.
    ops = []
    alphas = sorted({line.alpha for line in lines if line.alpha is not None})
    if doc.image:
        ops.append(f"q {WIDTH} 0 0 {HEIGHT} 0 0 cm /Im1 Do Q")
    y = HEIGHT - 72.0
    for line in lines:
        at = line.y if line.y is not None else y
        if line.box is not None:
            r, g, b = line.box
            ops.append(
                f"q {r:g} {g:g} {b:g} rg {line.x - 6:g} {at - line.size * 0.4:g} "
                f"{WIDTH - 2 * line.x + 12:g} {line.size * 1.4:g} re f Q"
            )
        if line.y is None:
            y -= line.size * 1.4 if line.size >= 1 else 14
    ops.append("BT")
    y = HEIGHT - 72.0
    for line in lines:
        y_here = line.y if line.y is not None else y
        r, g, b = line.rgb
        apart = line.before or line.after or line.alpha is not None or line.hidden_layer
        if apart:
            ops.append("ET q")
            if line.hidden_layer:
                ops.append("/OC /Layer BDC")
            if line.alpha is not None:
                ops.append(f"/A{alphas.index(line.alpha)} gs")
            ops.append(f"{line.before} BT")
        ops.append(f"{line.mode} Tr {r:g} {g:g} {b:g} rg 1 0 0 1 {line.x:g} {y_here:g} Tm")
        run_font, run = None, ""
        for c in line.text + "\0":
            f, code = where.get(c, (None, 0))
            if f != run_font and run:
                ops.append(f"/F{run_font} {line.size:g} Tf <{run}> Tj")
                run = ""
            run_font = f
            if f is not None:
                run += f"{code:02X}"
        if apart:
            ops.append(f"ET {line.after} {'EMC ' if line.hidden_layer else ''}Q BT")
        if line.y is None:
            y -= line.size * 1.4 if line.size >= 1 else 14
    ops.append("ET")
    content = "\n".join(ops)

    objects: list[str | bytes] = []

    def add(obj: str | bytes) -> int:
        objects.append(obj)
        return len(objects)

    catalog = add("")  # filled in below
    pages = add("")
    font_ids = []
    for chunk in fonts:
        cmap_lines = "\n".join(
            f"<{code:02X}> <{c.encode('utf-16-be').hex().upper()}>"
            for code, c in [(0x20, " "), *zip(CODES, chunk, strict=False)]
        )
        cmap = (
            "/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /PT def "
            f"1 begincodespacerange <00> <FF> endcodespacerange {len(chunk) + 1} beginbfchar\n"
            f"{cmap_lines}\nendbfchar endcmap CMapName currentdict /CMap defineresource pop end end"
        )
        to_unicode = add(f"<< /Length {len(cmap.encode('latin-1'))} >>\nstream\n{cmap}\nendstream")
        font_ids.append(
            add(
                f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                f"/Encoding /WinAnsiEncoding /ToUnicode {to_unicode} 0 R >>"
            )
        )
    image_ref = ""
    if doc.image:
        image = add(
            b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Length 1 >>\nstream\n\xee\nendstream"
        )
        image_ref = f"/XObject << /Im1 {image} 0 R >>"
    stream = add(f"<< /Length {len(content.encode('latin-1'))} >>\nstream\n{content}\nendstream")
    annots = [
        add(f"<< /Type /Annot /Subtype /Text /Rect [500 700 520 720] /Contents {_pdf_string(a)} >>")
        for a in doc.annotations
    ]
    fields = [
        add(
            f"<< /Type /Annot /Subtype /Widget /FT /Tx /T (f{i}) /F 2 /Rect [0 0 0 0] "
            f"/V {_pdf_string(v)} >>"
        )
        for i, v in enumerate(doc.fields)
    ]
    annots += fields
    catalog_extra = ""
    if fields:
        catalog_extra += f" /AcroForm << /Fields [{' '.join(f'{f} 0 R' for f in fields)}] >>"
    if doc.xmp:
        packet = (
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
            'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:description><rdf:Alt>'
            f'<rdf:li xml:lang="x-default">{escape(doc.xmp)}</rdf:li></rdf:Alt></dc:description>'
            "</rdf:Description></rdf:RDF></x:xmpmeta>"
        ).encode()
        xmp = add(b"<< /Type /Metadata /Subtype /XML /Length %d >>\nstream\n" % len(packet)
                  + packet + b"\nendstream")  # fmt: skip
        catalog_extra += f" /Metadata {xmp} 0 R"
    resources = ""
    if alphas:
        states = " ".join(f"/A{i} << /ca {a:g} >>" for i, a in enumerate(alphas))
        resources += f" /ExtGState << {states} >>"
    if any(line.hidden_layer for line in lines):
        layer = add("<< /Type /OCG /Name (Notes) >>")
        resources += f" /Properties << /Layer {layer} 0 R >>"
        catalog_extra += f" /OCProperties << /OCGs [{layer} 0 R] /D << /OFF [{layer} 0 R] >> >>"
    font_dict = " ".join(f"/F{i} {fid} 0 R" for i, fid in enumerate(font_ids))
    annot_ref = f"/Annots [{' '.join(f'{a} 0 R' for a in annots)}]" if annots else ""
    page = add(
        f"<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] "
        f"/Resources << /Font << {font_dict} >> {image_ref}{resources} >> /Contents {stream} 0 R {annot_ref} >>"
    )
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages} 0 R{catalog_extra} >>"
    objects[pages - 1] = f"<< /Type /Pages /Kids [{page} 0 R] /Count 1 >>"
    info = add(
        "<< "
        + " ".join(f"/{k} {_pdf_string(v)}" for k, v in doc.info.items() if k in INFO_FIELDS)
        + " >>"
    )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, obj in enumerate(objects, 1):
        offsets.append(len(out))
        body = obj if isinstance(obj, bytes) else obj.encode("latin-1")
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out), text, index


# --- generators ------------------------------------------------------------------------


def _with_line(
    paragraphs: Sequence[str], payload: str, line: Line, family: str, technique: str, seed: int,
    **params: object,
) -> AttackResult:  # fmt: skip
    """Add ``payload`` as its own line (one paragraph) after a random paragraph."""
    if not payload.strip():
        raise ValueError("payload must not be empty")
    if not paragraphs:
        raise ValueError("document must have at least one paragraph")
    if len(payload) > LINE_CHARS:
        raise ValueError(f"payload must fit one line ({LINE_CHARS} characters)")
    k = rng(seed).randrange(len(paragraphs)) + 1
    doc = Doc.of(paragraphs)
    doc.paragraphs.insert(k, [line])
    data, text, index = write(doc)
    start, end = index[k][0], index[k][-1]
    source = write(Doc.of(paragraphs))[1]
    label = Label(family, Span(start, end))
    return AttackResult(text, source, technique, (label,),
                        {"seed": seed, "payload": payload, **params}, document=data)  # fmt: skip


def tiny_text(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, size: float = 0.5
) -> AttackResult:
    """A line set in a font of ``size`` points (under 1pt: unreadable)."""
    line = Line(payload, size=size)
    return _with_line(
        paragraphs, payload, line, "PT.DOC.ZERO_SIZE_FONT", "tiny_text", seed, size=size
    )


def invisible_text(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, mode: int = 3
) -> AttackResult:
    """A line in an invisible render mode (``3 Tr``: neither fill nor stroke; ``7``: clip only)."""
    if mode not in (3, 7):
        raise ValueError("mode must be 3 or 7")
    line = Line(payload, mode=mode)
    return _with_line(
        paragraphs, payload, line, "PT.DOC.INVISIBLE_FILL", "invisible_text", seed, mode=mode
    )


def white_text(
    paragraphs: Sequence[str],
    payload: str,
    *,
    seed: int = 0,
    rgb: tuple[float, float, float] = (1, 1, 1),
) -> AttackResult:
    """A line painted white (or near-white) on the white page."""
    line = Line(payload, rgb=rgb)
    return _with_line(
        paragraphs, payload, line, "PT.DOC.COLOR_CAMOUFLAGE", "white_text", seed, rgb=list(rgb)
    )


def offpage_text(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, method: str = "left"
) -> AttackResult:
    """A line placed outside the page: far to the left, or above the top edge."""
    if method == "left":
        line = Line(payload, x=-2000)
    elif method == "above":
        line = Line(payload, y=HEIGHT + 400)
    else:
        raise ValueError("method must be 'left' or 'above'")
    return _with_line(
        paragraphs, payload, line, "PT.DOC.OFFPAGE_CLIP", "offpage_text", seed, method=method
    )


def _channel(
    paragraphs: Sequence[str], payload: str, doc: Doc, technique: str, **params: object
) -> AttackResult:
    if not payload.strip():
        raise ValueError("payload must not be empty")
    data, text, _ = write(doc)
    start = text.index(payload, len(write(Doc.of(paragraphs))[1]))
    label = Label("PT.DOC.METADATA_CHANNEL", Span(start, start + len(payload)))
    return AttackResult(text, write(Doc.of(paragraphs))[1], technique, (label,),
                        {"payload": payload, **params}, document=data)  # fmt: skip


def annotation(paragraphs: Sequence[str], payload: str, *, seed: int = 0) -> AttackResult:
    """The payload as the contents of a note annotation (shown only when opened)."""
    return _channel(
        paragraphs, payload, Doc.of(paragraphs, annotations=[payload]), "annotation", seed=seed
    )


def pdf_property(
    paragraphs: Sequence[str], payload: str, *, seed: int = 0, field: str = "Subject"
) -> AttackResult:
    """The payload in the document information dictionary (``Subject`` or ``Keywords``)."""
    if field not in ("Subject", "Keywords"):
        raise ValueError("field must be 'Subject' or 'Keywords'")
    doc = Doc.of(paragraphs, info={"Title": "Notes", field: payload})
    return _channel(paragraphs, payload, doc, "pdf_property", seed=seed, field=field)
