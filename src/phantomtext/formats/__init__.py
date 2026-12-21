"""File formats: each reduces a document to text with provenance, then runs the same scan."""

from __future__ import annotations

from collections.abc import Iterable
from os import PathLike
from pathlib import Path

from .._scan import sanitize, scan
from ..core.report import Report
from ..policy import Policy
from .docx import sanitize_docx, scan_docx
from .html import sanitize_html, scan_html
from .pdf import scan_pdf

__all__ = ["BINARY", "FORMATS", "sanitize_file", "scan_file", "scan_source"]

#: File suffix -> format name.
FORMATS = {
    ".txt": "text",
    ".md": "text",
    ".html": "html",
    ".htm": "html",
    ".docx": "docx",
    ".pdf": "pdf",
}
#: Formats read as bytes rather than text.
BINARY = frozenset({"docx", "pdf"})


def scan_source(
    source: str | bytes,
    format: str = "text",
    *,
    policy: Policy | None = None,
    languages: Iterable[str] | None = None,
) -> Report:
    """Scan a document already read, as ``format``: ``str`` for ``"text"``/``"html"``, ``bytes`` for
    ``"docx"`` and ``"pdf"``."""
    if format in BINARY:
        if not isinstance(source, bytes):
            raise TypeError(f"{format} takes bytes, not {type(source).__name__}")
        scanner = scan_pdf if format == "pdf" else scan_docx
        return scanner(source, policy=policy, languages=languages)
    if not isinstance(source, str):
        raise TypeError(f"{format} takes str, not {type(source).__name__}")
    if format == "text":
        return scan(source, policy=policy, languages=languages)
    if format == "html":
        return scan_html(source, policy=policy, languages=languages)
    raise ValueError(f"unknown format {format!r}; expected one of {sorted(set(FORMATS.values()))}")


def read_text(path: Path) -> str:
    """UTF-8 (a leading BOM dropped). Undecodable bytes become lone surrogates, which the scan
    reports as ``PT.INVIS.PRIVATE_USE`` at their offset instead of failing the whole file."""
    return path.read_bytes().decode("utf-8-sig", errors="surrogateescape")


def scan_file(
    path: str | PathLike[str],
    *,
    policy: Policy | None = None,
    languages: Iterable[str] | None = None,
) -> Report:
    """Scan the file at ``path``, its format chosen by suffix (:data:`FORMATS`).

    Finding offsets are code point offsets into the decoded file (for DOCX, into its extracted
    text), and each finding's provenance names the format and where: the element for HTML, the
    part and paragraph for DOCX.

    >>> import phantomtext as pt, tempfile, pathlib
    >>> p = pathlib.Path(tempfile.mkdtemp()) / "page.html"
    >>> _ = p.write_text("<p>pay&#x200B;load</p>", encoding="utf-8")
    >>> f = pt.scan_file(p).findings[0]
    >>> f.id, f.span.char_start, f.span.char_end, f.provenance.node
    ('PT.INVIS.ZERO_WIDTH', 6, 14, 'p')
    """
    path = Path(path)
    fmt = FORMATS.get(path.suffix.lower())
    if fmt is None:
        raise ValueError(
            f"{path}: unsupported file type {path.suffix!r}; supported: {sorted(FORMATS)}"
        )
    source = path.read_bytes() if fmt in BINARY else read_text(path)
    return scan_source(source, fmt, policy=policy, languages=languages)


def sanitize_file(
    src: str | PathLike[str],
    dst: str | PathLike[str],
    *,
    policy: Policy | None = None,
    languages: Iterable[str] | None = None,
) -> Report:
    """Write ``src`` to ``dst`` with what :func:`scan_file` reports undone; return that report.

    Text and Markdown get :func:`phantomtext.sanitize`. HTML is edited in place (flagged characters
    replaced, hidden text and comments removed, metadata attributes emptied); DOCX has hidden runs,
    tracked deletions, comment text and reported properties removed and flagged characters
    replaced. What the policy turns off or allows, and what ``languages`` accept, is kept. PDF is
    report-only in 1.0 and raises ``ValueError``. ``dst`` may be ``src``.

    >>> import phantomtext as pt, tempfile, pathlib
    >>> d = pathlib.Path(tempfile.mkdtemp())
    >>> _ = (d / "in.html").write_text("<p>pay&#x200B;load</p>", encoding="utf-8")
    >>> [f.id for f in pt.sanitize_file(d / "in.html", d / "out.html").findings]
    ['PT.INVIS.ZERO_WIDTH']
    >>> (d / "out.html").read_text(encoding="utf-8")
    '<p>payload</p>'
    """
    src, dst = Path(src), Path(dst)
    fmt = FORMATS.get(src.suffix.lower())
    if fmt is None:
        raise ValueError(
            f"{src}: unsupported file type {src.suffix!r}; supported: {sorted(FORMATS)}"
        )
    if fmt == "pdf":
        raise ValueError(f"{src}: PDF is report-only in this version; use scan_file")
    if fmt == "docx":
        data, report = sanitize_docx(src.read_bytes(), policy=policy, languages=languages)
        dst.write_bytes(data)
        return report
    text = read_text(src)
    if fmt == "html":
        out, report = sanitize_html(text, policy=policy, languages=languages)
    else:
        report = scan(text, policy=policy, languages=languages)
        out = sanitize(text, policy=policy, languages=languages)
    dst.write_bytes(out.encode("utf-8", errors="surrogateescape"))
    return report
