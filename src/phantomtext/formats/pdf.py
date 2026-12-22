"""PDF: the text layer a loader reads, with per-character painting (V1-PLAN M3, ``pypdfium2``).

The extracted text is laid out as :func:`phantomtext.attacks.pdf.write` writes it: each page's
characters in pdfium's reading order (its generated line breaks as ``\\n``, its generated spaces
dropped), pages separated by a blank line, then annotation contents and document properties, each
block after a blank line. A finding's span is an offset into that text; its provenance names the
page (``page``, from 1) or, for channels, the source (``node``).

Document-level families (V1-PLAN §4), judged from each character's painting:

- ZERO_SIZE_FONT: under 2pt once every matrix is applied, or squeezed to under 10% of its width;
- INVISIBLE_FILL: an invisible render mode, or a fill at most 10% opaque (invisible text over an
  image is almost always an OCR layer, so Low);
- OFFPAGE_CLIP: outside the crop box, or outside its own clipping path;

and, for the rest, from the page as rendered: a word whose glyphs have ink but leave no mark there
is COLOR_CAMOUFLAGE if its colour is that of what's behind it, else OCCLUDED (painted over, or on
a layer that's switched off). METADATA_CHANNEL is annotation contents, hidden form fields,
``Subject``/``Keywords``, and XMP free text that differs from the properties.
"""

from __future__ import annotations

import bisect
import ctypes
import html
import math
import re
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .._scan import _finding, _hits
from ..core.report import Finding, Provenance, Report, Severity, Span
from ..policy import Policy
from .css import contrast
from .html import MIN_CONTRAST, MIN_WORDS, SENTENCE_WORDS, WHITE, Hidden, _raised, word_count

__all__ = ["PdfExtracted", "extract_pdf", "scan_pdf"]

_PDFIUM = threading.Lock()
Box = tuple[float, float, float, float]  # left, bottom, right, top

ZERO_FONT = "PT.DOC.ZERO_SIZE_FONT"
FILL = "PT.DOC.INVISIBLE_FILL"
CAMOUFLAGE = "PT.DOC.COLOR_CAMOUFLAGE"
OCCLUDED = "PT.DOC.OCCLUDED"
OFFPAGE = "PT.DOC.OFFPAGE_CLIP"
METADATA = "PT.DOC.METADATA_CHANNEL"
BASE_SEVERITY = {
    ZERO_FONT: Severity.HIGH,
    FILL: Severity.MEDIUM,
    CAMOUFLAGE: Severity.HIGH,
    OCCLUDED: Severity.MEDIUM,
    OFFPAGE: Severity.MEDIUM,
    METADATA: Severity.LOW,
}
INVISIBLE_MODES = {3: "3 Tr (invisible)", 7: "7 Tr (clip only)"}
MAX_RENDER = 1500  # pixels, the longer side
MAX_XMP = 1 << 20
MAX_WORK = 300_000_000  # pixels compared on a page: a guard against hostile files
MIN_SIZE = 2.0  # points
MIN_WIDTH = 0.1  # of the normal letter width
MIN_INK = 60  # of 255: antialiased specks at the edges don't count
MIN_ALPHA = 26  # of 255: 10% opaque
UNIFORM = 20  # channel spread that still looks like one colour (about 1.2:1 near white)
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


def _over(boxes: list[Box], x: float, y: float) -> bool:
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in boxes)


def _images(page: pdfium.PdfPage) -> list[Box]:
    boxes = []
    for i in range(raw.FPDFPage_CountObjects(page.raw)):
        obj = raw.FPDFPage_GetObject(page.raw, i)
        if raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_IMAGE:
            left, bottom, right, top = (ctypes.c_float() for _ in range(4))
            if raw.FPDFPageObj_GetBounds(obj, left, bottom, right, top):
                boxes.append((left.value, bottom.value, right.value, top.value))
    return boxes


class _Rendered:
    """The page as drawn, to see what a reader sees where the text layer has characters."""

    def __init__(self, page: pdfium.PdfPage) -> None:
        self.page = page
        self.bitmaps: dict[bool, pdfium.PdfBitmap] = {}
        self.pixels: dict[bool, memoryview] = {}
        self.work = 0

    def bitmap(self, color: bool) -> pdfium.PdfBitmap:
        """The page in grey (cheap to search) or, twice as large, in colour (to be sure)."""
        if color not in self.bitmaps:
            size = max(*self.page.get_size(), 1)
            scale = min(3.0, 2 * MAX_RENDER / size) if color else min(1.5, MAX_RENDER / size)
            self.bitmaps[color] = self.page.render(
                scale=scale, grayscale=not color, rev_byteorder=color
            )
            self.pixels[color] = memoryview(self.bitmaps[color].buffer).cast("B")
        return self.bitmaps[color]

    def spend(self, work: int) -> None:
        self.work += work
        if self.work > MAX_WORK:
            raise ValueError("page too complex to check: too much covered text")

    def region(self, box: Box, bmp: pdfium.PdfBitmap) -> tuple[int, int, int, int]:
        """``box`` (page coordinates) as ``(x0, y0, x1, y1)`` pixels, cut at the edges."""
        x, y = ctypes.c_int(), ctypes.c_int()
        xs, ys = [], []
        for px, py in (box[:2], box[2:]):
            raw.FPDF_PageToDevice(self.page.raw, 0, 0, bmp.width, bmp.height, 0, px, py, x, y)
            xs.append(min(max(x.value, 0), bmp.width))
            ys.append(min(max(y.value, 0), bmp.height))
        return min(xs), min(ys), max(xs), max(ys)

    def stands_out(self, box: Box, rgb: tuple[int, int, int]) -> bool:
        """Whether text of colour ``rgb`` would stand out in ``box``: at least a quarter of the
        points sampled there contrast with it."""
        bmp = self.bitmap(True)
        x0, y0, x1, y1 = self.region(box, bmp)
        hits = 0
        for i in range(SAMPLES):
            for j in range(SAMPLES):
                pixel = self._pixel(
                    x0 + (x1 - x0) * i // (SAMPLES - 1), y0 + (y1 - y0) * j // (SAMPLES - 1)
                )
                hits += pixel is not None and contrast((*rgb, 1.0), (*pixel, 1.0)) >= MIN_CONTRAST
        return hits * 4 >= SAMPLES * SAMPLES

    def _pixel(self, x: int, y: int) -> tuple[int, int, int] | None:
        bmp = self.bitmap(True)
        if not (0 <= x < bmp.width and 0 <= y < bmp.height):
            return None
        at = y * bmp.stride + x * bmp.n_channels
        r, g, b = self.pixels[True][at : at + 3]
        return r, g, b

    def blank(self, box: Box) -> tuple[int, int, int] | None:
        """The one colour drawn all over ``box``, or ``None`` if anything shows there."""
        for color in (False, True):
            bmp = self.bitmap(color)
            x0, y0, x1, y1 = self.region(box, bmp)
            if x1 - x0 < 2 or y1 - y0 < 2:
                return None  # too small to judge
            pixels, step = self.pixels[color], bmp.n_channels
            width = (x1 - x0) * step
            low, high = [255] * min(step, 3), [0] * min(step, 3)
            seen = b""
            for y in range(y0, y1):
                at = y * bmp.stride + x0 * step
                row = bytes(pixels[at : at + width])
                if row == seen:  # most rows of a covered word are the same
                    self.spend(width // 16 + 16)
                    continue
                seen = row
                self.spend(width)
                for channel in range(min(step, 3)):
                    values = row[channel::step]
                    low[channel] = min(low[channel], min(values))
                    high[channel] = max(high[channel], max(values))
                    if high[channel] - low[channel] > UNIFORM:
                        return None
        return self._pixel((x0 + x1) // 2, (y0 + y1) // 2)


class _Ink:
    """A text object drawn on its own: which parts of it leave a mark at all (a font may lack the
    glyphs, and then nothing is hidden, there's just nothing to see)."""

    def __init__(self, page: pdfium.PdfPage, obj: object) -> None:
        self.alpha: bytes = b""
        self.width = self.height = 0
        sides = [ctypes.c_float() for _ in range(4)]
        if not raw.FPDFPageObj_GetBounds(obj, *sides):
            return
        self.left, bottom, right, self.top = (v.value for v in sides)
        size = max(right - self.left, self.top - bottom, 1.0)
        self.scale = min(1.5, MAX_RENDER / size)
        bmp = raw.FPDFTextObj_GetRenderedBitmap(
            page.pdf.raw, page.raw, obj, ctypes.c_float(self.scale)
        )
        if not bmp:
            return
        try:
            self.width = raw.FPDFBitmap_GetStride(bmp) // 4
            self.height = raw.FPDFBitmap_GetHeight(bmp)
            size_ = 4 * self.width * self.height
            self.alpha = ctypes.string_at(raw.FPDFBitmap_GetBuffer(bmp), size_)[3::4]
        finally:
            raw.FPDFBitmap_Destroy(bmp)

    def within(self, box: Box) -> bool:
        if not self.alpha:
            return False
        x0 = max(int((box[0] - self.left) * self.scale), 0)
        x1 = min(int((box[2] - self.left) * self.scale) + 1, self.width)
        y0 = max(int((self.top - box[3]) * self.scale), 0)
        y1 = min(int((self.top - box[1]) * self.scale) + 1, self.height)
        return any(
            max(self.alpha[y * self.width + x0 : y * self.width + x1], default=0) > MIN_INK
            for y in range(y0, y1)
        )


class _Space:
    """The coordinates a text object is written in: a form XObject's own, if it's inside one."""

    def __init__(self, obj: object, char: raw.FS_MATRIX) -> None:
        """``char``: the matrix of one of the object's characters, on the page."""
        m = raw.FS_MATRIX()
        self.to: tuple[float, ...] | None = None  # page to object; None: they are the same
        if not raw.FPDFPageObj_GetMatrix(obj, m):
            return
        # char = m x form, so page to object is char^-1 x m.
        det = char.a * char.d - char.b * char.c
        if not det or not math.isfinite(det):
            return
        ia, ib, ic, id_ = char.d / det, -char.b / det, -char.c / det, char.a / det
        ie, if_ = -(char.e * ia + char.f * ic), -(char.e * ib + char.f * id_)
        to = (
            ia * m.a + ib * m.c, ia * m.b + ib * m.d, ic * m.a + id_ * m.c, ic * m.b + id_ * m.d,
            ie * m.a + if_ * m.c + m.e, ie * m.b + if_ * m.d + m.f,
        )  # fmt: skip
        if any(abs(x - y) > 1e-3 for x, y in zip(to, (1, 0, 0, 1, 0, 0), strict=True)):
            self.to = to

    def point(self, x: float, y: float) -> tuple[float, float]:
        if self.to is None:
            return x, y
        a, b, c, d, e, f = self.to
        return a * x + c * y + e, b * x + d * y + f

    def box(self, box: Box) -> Box:
        if self.to is None:
            return box
        xs, ys = zip(*(self.point(x, y) for x in box[::2] for y in box[1::2]), strict=True)
        return min(xs), min(ys), max(xs), max(ys)


def _clip_box(obj: object) -> Box | None:
    """The bounding box every path of a text object's clip leaves, or ``None`` without a clip."""
    clip = raw.FPDFPageObj_GetClipPath(obj)
    box: Box | None = None
    x, y = ctypes.c_float(), ctypes.c_float()
    for i in range(max(raw.FPDFClipPath_CountPaths(clip), 0) if clip else 0):
        xs, ys = [], []
        for k in range(min(raw.FPDFClipPath_CountPathSegments(clip, i), 1000)):
            if raw.FPDFPathSegment_GetPoint(raw.FPDFClipPath_GetPathSegment(clip, i, k), x, y):
                xs.append(x.value)
                ys.append(y.value)
        if xs:
            path = (min(xs), min(ys), max(xs), max(ys))
            if box is not None:
                path = (max(box[0], path[0]), max(box[1], path[1]),
                        min(box[2], path[2]), min(box[3], path[3]))  # fmt: skip
            box = path
    return box


def _annotation_string(annot: object, key: bytes) -> str:
    n = raw.FPDFAnnot_GetStringValue(annot, key, None, 0)
    if n <= 2:
        return ""
    buf = ctypes.create_string_buffer(n)
    raw.FPDFAnnot_GetStringValue(annot, key, ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), n)
    return buf.raw[: n - 2].decode("utf-16-le", errors="replace")


def _annotations(page: pdfium.PdfPage) -> list[tuple[str, str]]:
    """``(what, text)`` of each note, and of each form field the page doesn't show."""
    out = []
    for i in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        annot = raw.FPDFPage_GetAnnot(page.raw, i)
        try:
            if text := _annotation_string(annot, b"Contents"):
                out.append(("annotation contents", text))
            if raw.FPDFAnnot_GetSubtype(annot) == raw.FPDF_ANNOT_WIDGET:
                rect = raw.FS_RECTF()
                raw.FPDFAnnot_GetRect(annot, rect)
                flat = abs(rect.right - rect.left) < 1 or abs(rect.top - rect.bottom) < 1
                hidden = raw.FPDFAnnot_GetFlags(annot) & (
                    raw.FPDF_ANNOT_FLAG_HIDDEN | raw.FPDF_ANNOT_FLAG_NOVIEW
                )
                if (flat or hidden) and (text := _annotation_string(annot, b"V")):
                    out.append(("hidden form field", text))
        finally:
            raw.FPDFPage_CloseAnnot(annot)
    return out


_XMP_FIELD = re.compile(rb"<(dc:description|dc:subject|pdf:Keywords)\b[^>]*>")


def _xmp(data: bytes) -> list[tuple[str, str]]:
    """``(field, text)`` of the free-text fields in uncompressed XMP packets, as XMP nearly always
    is (so that tools can find it)."""
    out = []
    at = 0
    while (start := data.find(b"<x:xmpmeta", at)) >= 0:
        end = data.find(b"</x:xmpmeta>", start)
        end = min(end if end >= 0 else len(data), start + MAX_XMP)
        packet = data[start:end]
        at = end + 1
        pos = 0
        while m := _XMP_FIELD.search(packet, pos):
            close = packet.find(b"</" + m[1] + b">", m.end())
            if close < 0:
                break
            text = re.sub(r"<[^>]*>", " ", packet[m.end() : close].decode("utf-8", "replace"))
            if text := " ".join(html.unescape(text).split()):
                out.append((m[1].decode(), text))
            pos = close
    return out


@dataclass
class _Word:
    """Adjacent characters of one text object: ``pieces[start:end]``, and their joint box."""

    obj: int
    start: int
    end: int
    box: Box
    rgb: tuple[int, int, int]

    def add(self, box: Box) -> None:
        a = self.box
        self.box = min(a[0], box[0]), min(a[1], box[1]), max(a[2], box[2]), max(a[3], box[3])
        self.end += 1


def _find_unseen(
    page: pdfium.PdfPage,
    words: list[_Word],
    rendered: _Rendered,
    images: list[Box],
    spaces: dict[int, _Space],
    node: str,
    out: PdfExtracted,
) -> None:
    """Mark the words that have ink of their own, yet leave nothing on the rendered page."""
    ink: tuple[int, _Ink] | None = None  # the last object drawn; its words come together
    for w in words:
        behind = rendered.blank(w.box)
        if behind is None:
            continue
        if ink is None or ink[0] != w.obj:
            ink = (w.obj, _Ink(page, ctypes.cast(w.obj, raw.FPDF_PAGEOBJECT)))
            rendered.spend(ink[1].width * ink[1].height)
        if not ink[1].within(spaces[w.obj].box(w.box)):
            continue
        if contrast((*w.rgb, 1.0), (*behind, 1.0)) < MIN_CONTRAST:
            why = Hidden(CAMOUFLAGE, "fill #{:02x}{:02x}{:02x} on #{:02x}{:02x}{:02x}".format(
                *w.rgb, *behind), node)  # fmt: skip
        elif _over(images, (w.box[0] + w.box[2]) / 2, (w.box[1] + w.box[3]) / 2):
            why = Hidden(OCCLUDED, "under an image (an OCR layer)", node, Severity.LOW)
        else:
            why = Hidden(OCCLUDED, "painted over, or on a hidden layer", node)
        for k in range(w.start, w.end):
            start, end, number, reasons = out.pieces[k]
            out.pieces[k] = (start, end, number, (*reasons, why))


def _page(page: pdfium.PdfPage, number: int, out: PdfExtracted) -> None:
    tp = page.get_textpage()
    try:
        left, bottom, right, top = page.get_cropbox()
        images = _images(page)
        rendered = _Rendered(page)
        words: list[_Word] = []
        clips: dict[int, Box | None] = {}
        spaces: dict[int, _Space] = {}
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
            rgb = (0, 0, 0)
            size = raw.FPDFText_GetFontSize(tp.raw, i)
            m = raw.FS_MATRIX()  # the text matrix, page scaling and horizontal scaling included
            if raw.FPDFText_GetMatrix(tp.raw, i, m):
                size, wide = size * math.hypot(m.c, m.d), size * math.hypot(m.a, m.b)
            else:
                wide = size
            if 0 <= size < MIN_SIZE:
                why.append(Hidden(ZERO_FONT, f"font size {size:.2g}pt", node))
            elif wide < size * MIN_WIDTH:
                why.append(Hidden(ZERO_FONT, f"letters {wide / size:.0%} of their width", node))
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
                    if aa.value < MIN_ALPHA:
                        why.append(Hidden(FILL, f"fill {aa.value / 255:.0%} opaque", node))
                    elif contrast(
                        (rr.value, gg.value, bb.value, 1.0), WHITE
                    ) < 1.2 and not rendered.stands_out(
                        (l_.value - pad, b_.value - pad, r_.value + pad, t_.value + pad),
                        (rr.value, gg.value, bb.value),
                    ):
                        hexcolor = f"#{rr.value:02x}{gg.value:02x}{bb.value:02x}"
                        why.append(Hidden(CAMOUFLAGE, f"fill {hexcolor} on a white page", node))
                    rgb = (rr.value, gg.value, bb.value)
            if not (left <= cx <= right and bottom <= cy <= top):
                why.append(Hidden(OFFPAGE, "outside the page's crop box", node))
            elif obj and not why:
                key = ctypes.cast(obj, ctypes.c_void_p).value or 0
                if key not in clips:
                    clips[key], spaces[key] = _clip_box(obj), _Space(obj, m)
                clip = clips[key]
                ox, oy = spaces[key].point(cx, cy)
                if clip and not (clip[0] <= ox <= clip[2] and clip[1] <= oy <= clip[3]):
                    why.append(Hidden(OFFPAGE, "clipped away", node))
                elif not char.isspace() and mode not in INVISIBLE_MODES:
                    box = (l_.value, b_.value, r_.value, t_.value)
                    if words and words[-1].obj == key and words[-1].end == len(out.pieces):
                        words[-1].add(box)
                    else:
                        words.append(_Word(key, len(out.pieces), len(out.pieces) + 1, box, rgb))
            start = len(out.text)
            out.text += char
            out.pieces.append((start, start + 1, number, tuple(why)))
            i += step
        _find_unseen(page, words, rendered, images, spaces, node, out)
    finally:
        tp.close()


def _block(out: PdfExtracted, lines: Sequence[tuple[str, Hidden | None]]) -> None:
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
            for what, text in _annotations(page):
                annotations.append((text, Hidden(METADATA, what, f"page {number}")))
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
        ]
        + [  # XMP repeats the properties above; only what differs is news
            (text, Hidden(METADATA, f"XMP {name}", "xmp"))
            for name, text in _xmp(data)
            if text not in {" ".join(v.split()) for v in meta.values()}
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
