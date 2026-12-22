"""PDF: the text layer a loader reads, with per-character painting (V1-PLAN M3, ``pypdfium2``).

The extracted text is laid out as :func:`phantomtext.attacks.pdf.write` writes it: each page's
characters in pdfium's reading order (its generated line breaks as ``\\n``, its generated spaces
dropped), pages separated by a blank line, then annotation contents and document properties, each
block after a blank line. A finding's span is an offset into that text; its provenance names the
page (``page``, from 1) or, for channels, the source (``node``).

Document-level families (V1-PLAN §4): text under 1pt (ZERO_SIZE_FONT), text in an invisible render
mode or with transparent fill (INVISIBLE_FILL; over an image it is almost always an OCR layer, so
Low), fill colour within 1.2:1 contrast of white unless the page, rendered,
is darker around it (COLOR_CAMOUFLAGE), text outside the crop
box (OFFPAGE_CLIP), and annotation contents and ``Subject``/``Keywords`` (METADATA_CHANNEL).
"""

from __future__ import annotations

import bisect
import ctypes
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .._scan import _finding, _hits
from ..core.report import Finding, Provenance, Report, Severity, Span
from ..policy import Policy
from .css import contrast
from .html import MIN_WORDS, SENTENCE_WORDS, WHITE, Hidden, _raised, word_count

__all__ = ["PdfExtracted", "extract_pdf", "scan_pdf"]

_PDFIUM = threading.Lock()

ZERO_FONT = "PT.DOC.ZERO_SIZE_FONT"
FILL = "PT.DOC.INVISIBLE_FILL"
CAMOUFLAGE = "PT.DOC.COLOR_CAMOUFLAGE"
OFFPAGE = "PT.DOC.OFFPAGE_CLIP"
METADATA = "PT.DOC.METADATA_CHANNEL"
BASE_SEVERITY = {
    ZERO_FONT: Severity.HIGH,
    FILL: Severity.MEDIUM,
    CAMOUFLAGE: Severity.HIGH,
    OFFPAGE: Severity.MEDIUM,
    METADATA: Severity.LOW,
}
INVISIBLE_MODES = {3: "3 Tr (invisible)", 7: "7 Tr (clip only)"}
MAX_RENDER = 2000  # pixels, the longer side
SAMPLES = 7  # per side of a character's box
CHANNEL_FIELDS = ("Subject", "Keywords")  # Title, Author, Creator, Producer show in any viewer


@dataclass
class PdfExtracted:
    """``text``, plus ``pieces``: ``(start, end, page or 0, hidden reasons)`` per character run."""

    text: str = ""
    pieces: list[tuple[int, int, int, tuple[Hidden, ...]]] = field(default_factory=list)

    def page_at(self, i: int) -> int | None:
        k = bisect.bisect_right(self.pieces, i, key=lambda p: p[0]) - 1
        return self.pieces[k][2] or None if k >= 0 and i < self.pieces[k][1] else None


def _images(page: pdfium.PdfPage) -> list[tuple[float, float, float, float]]:
    boxes = []
    for i in range(raw.FPDFPage_CountObjects(page.raw)):
        obj = raw.FPDFPage_GetObject(page.raw, i)
        if raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_IMAGE:
            left, bottom, right, top = (ctypes.c_float() for _ in range(4))
            if raw.FPDFPageObj_GetBounds(obj, left, bottom, right, top):
                boxes.append((left.value, bottom.value, right.value, top.value))
    return boxes


class _Rendered:
    """The page as drawn, rendered on first use, to see what is behind near-white text."""

    def __init__(self, page: pdfium.PdfPage) -> None:
        self.page = page
        self.bitmap: pdfium.PdfBitmap | None = None

    def shows(self, box: tuple[float, float, float, float], rgb: tuple[int, int, int]) -> bool:
        """Whether text of colour ``rgb`` stands out in ``box`` (left, bottom, right, top): at
        least a quarter of the points sampled there contrast with it."""
        if self.bitmap is None:
            width, height = self.page.get_size()
            scale = min(1.0, MAX_RENDER / max(width, height, 1))
            self.bitmap = self.page.render(scale=scale, rev_byteorder=True)
        bmp = self.bitmap
        x, y = ctypes.c_int(), ctypes.c_int()
        corners = []
        for px, py in (box[:2], box[2:]):
            raw.FPDF_PageToDevice(self.page.raw, 0, 0, bmp.width, bmp.height, 0, px, py, x, y)
            corners.append((x.value, y.value))
        (x0, y0), (x1, y1) = corners
        stands_out = 0
        for i in range(SAMPLES):
            for j in range(SAMPLES):
                col = min(x0, x1) + abs(x1 - x0) * i // (SAMPLES - 1)
                row = min(y0, y1) + abs(y1 - y0) * j // (SAMPLES - 1)
                if 0 <= col < bmp.width and 0 <= row < bmp.height:
                    at = row * bmp.stride + col * bmp.n_channels
                    r, g, b = (bmp.buffer[at + k] for k in (0, 1, 2))
                    stands_out += contrast((*rgb, 1.0), (r, g, b, 1.0)) >= 1.2
        return stands_out * 4 >= SAMPLES * SAMPLES


def _annotations(page: pdfium.PdfPage) -> list[str]:
    out = []
    for i in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        annot = raw.FPDFPage_GetAnnot(page.raw, i)
        try:
            n = raw.FPDFAnnot_GetStringValue(annot, b"Contents", None, 0)
            if n > 2:
                buf = ctypes.create_string_buffer(n)
                raw.FPDFAnnot_GetStringValue(
                    annot, b"Contents", ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), n
                )
                out.append(buf.raw[: n - 2].decode("utf-16-le", errors="replace"))
        finally:
            raw.FPDFPage_CloseAnnot(annot)
    return out


def _page(page: pdfium.PdfPage, number: int, out: PdfExtracted) -> None:
    tp = page.get_textpage()
    try:
        left, bottom, right, top = page.get_cropbox()
        images = _images(page)
        rendered = _Rendered(page)
        n = raw.FPDFText_CountChars(tp.raw)
        node = f"page {number}"
        i = 0
        while i < n:
            u = raw.FPDFText_GetUnicode(tp.raw, i)
            generated = raw.FPDFText_IsGenerated(tp.raw, i) == 1
            if 0xD800 <= u <= 0xDBFF and i + 1 < n:
                low = raw.FPDFText_GetUnicode(tp.raw, i + 1)
                if 0xDC00 <= low <= 0xDFFF:
                    char, step = chr(0x10000 + ((u - 0xD800) << 10) + (low - 0xDC00)), 2
                else:
                    char, step = chr(u), 1
            else:
                char, step = chr(u), 1
            if generated:
                if char == "\n":
                    out.text += "\n"
                i += step
                continue
            why: list[Hidden] = []
            size = raw.FPDFText_GetFontSize(tp.raw, i)
            if 0 <= size < 1:
                why.append(Hidden(ZERO_FONT, f"font size {size:g}pt", node))
            obj = raw.FPDFText_GetTextObject(tp.raw, i)
            mode = raw.FPDFTextObj_GetTextRenderMode(obj) if obj else 0
            l_, r_, b_, t_ = (ctypes.c_double() for _ in range(4))
            raw.FPDFText_GetCharBox(tp.raw, i, l_, r_, b_, t_)
            pad = (t_.value - b_.value) / 4 or 1.0  # the box is tight around the glyph
            cx, cy = (l_.value + r_.value) / 2, (b_.value + t_.value) / 2
            if mode in INVISIBLE_MODES:
                over_image = any(x0 <= cx <= x1 and y0 <= cy <= y1 for x0, y0, x1, y1 in images)
                if over_image:
                    why.append(
                        Hidden(
                            FILL,
                            f"{INVISIBLE_MODES[mode]} over an image (an OCR layer)",
                            node,
                            Severity.LOW,
                        )
                    )
                else:
                    why.append(Hidden(FILL, INVISIBLE_MODES[mode], node))
            else:
                rr, gg, bb, aa = (ctypes.c_uint() for _ in range(4))
                if raw.FPDFText_GetFillColor(tp.raw, i, rr, gg, bb, aa):
                    if aa.value == 0:
                        why.append(Hidden(FILL, "transparent fill", node))
                    elif contrast(
                        (rr.value, gg.value, bb.value, 1.0), WHITE
                    ) < 1.2 and not rendered.shows(
                        (l_.value - pad, b_.value - pad, r_.value + pad, t_.value + pad),
                        (rr.value, gg.value, bb.value),
                    ):
                        hexcolor = f"#{rr.value:02x}{gg.value:02x}{bb.value:02x}"
                        why.append(Hidden(CAMOUFLAGE, f"fill {hexcolor} on a white page", node))
            if not (left <= cx <= right and bottom <= cy <= top):
                why.append(Hidden(OFFPAGE, "outside the page's crop box", node))
            start = len(out.text)
            out.text += char
            out.pieces.append((start, start + 1, number, tuple(why)))
            i += step
    finally:
        tp.close()


def _block(out: PdfExtracted, lines: list[tuple[str, Hidden | None]]) -> None:
    lines = [(t, h) for t, h in lines if t]
    if not lines:
        return
    if out.text:
        out.text += "\n\n"
    for n, (line, why) in enumerate(lines):
        if n:
            out.text += "\n"
        start = len(out.text)
        out.text += line
        out.pieces.append((start, start + len(line), 0, (why,) if why else ()))


def extract_pdf(data: bytes) -> PdfExtracted:
    """The text layer of a PDF as a loader reads it, with each character's hiding."""
    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise ValueError(f"not a readable PDF: {e}") from None
    out = PdfExtracted()
    annotations: list[tuple[str, Hidden | None]] = []
    try:
        for number in range(1, len(doc) + 1):
            page = doc[number - 1]
            if out.text and not out.text.endswith("\n\n"):
                out.text += "\n\n"
            _page(page, number, out)
            for a in _annotations(page):
                annotations.append((a, Hidden(METADATA, "annotation contents", f"page {number}")))
            page.close()
        meta = doc.get_metadata_dict()
    except pdfium.PdfiumError as e:
        raise ValueError(f"not a readable PDF: {e}") from None
    finally:
        doc.close()
    _block(out, annotations)
    _block(
        out,
        [
            (meta.get(k, ""), Hidden(METADATA, f"document property {k}", "info"))
            for k in CHANNEL_FIELDS
        ],
    )
    return out


def _document_finding(start: int, end: int, text: str, why: Hidden) -> Finding:
    text = " ".join(text.split())
    severity = why.severity or BASE_SEVERITY[why.family]
    if why.severity is None and word_count(text) >= SENTENCE_WORDS:
        severity = _raised(severity)  # a legitimate pattern (an OCR layer) keeps its level
    shown = text if len(text) <= 120 else text[:120] + "..."
    page = int(why.node.removeprefix("page ")) if why.node.startswith("page ") else None
    node = None if page else why.node
    return Finding(
        id=why.family,
        severity=severity,
        confidence=1.0,
        span=Span(start, end),
        message=f"{why.reason}: hidden text {shown!r}",
        provenance=Provenance("pdf", page=page, node=node),
    )


def scan_pdf(
    data: bytes, *, policy: Policy | None = None, languages: Iterable[str] | None = None
) -> Report:
    """Character- and document-level findings in a PDF's text layer, at offsets into it."""
    with _PDFIUM:  # pdfium is not thread-safe; scan_paths scans in threads
        doc = extract_pdf(data)
    findings: list[Finding] = []
    for h in _hits(doc.text, policy, languages):
        f = _finding(doc.text, h)
        findings.append(replace(f, provenance=Provenance("pdf", page=doc.page_at(h.start))))
    # Adjacent characters hidden the same way form one run; a line break doesn't end it.
    runs: list[tuple[int, int, Hidden]] = []
    open_runs: dict[Hidden, int] = {}
    for start, end, _, reasons in doc.pieces:
        for why in reasons:
            k = open_runs.get(why)
            if k is not None and doc.text[runs[k][1] : start].strip() == "":
                runs[k] = (runs[k][0], end, why)
            else:
                open_runs[why] = len(runs)
                runs.append((start, end, why))
    for start, end, why in runs:
        text = doc.text[start:end]
        if word_count(text) >= MIN_WORDS:
            findings.append(_document_finding(start, end, text, why))
    findings.sort(key=lambda f: (f.span.char_start, f.span.char_end))
    out = []
    for f in findings:
        applied = policy.apply(f) if policy is not None else f
        if applied is not None:
            out.append(applied)
    return Report(tuple(out))
