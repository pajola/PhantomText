"""File formats: each reduces a document to text with provenance, then runs the same scan."""

from __future__ import annotations

import codecs
import os
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from os import PathLike
from pathlib import Path

from .._scan import sanitize, scan
from ..core.report import Report
from ..policy import Policy
from .docx import sanitize_docx, scan_docx
from .html import sanitize_html, scan_html
from .markdown import sanitize_markdown, scan_markdown
from .pdf import scan_pdf

__all__ = [
    "BINARY",
    "FORMATS",
    "SKIPPED_DIRS",
    "files",
    "sanitize_file",
    "scan_file",
    "scan_paths",
    "scan_source",
]

#: Directory names a directory walk never enters (hidden directories are skipped too).
SKIPPED_DIRS = frozenset({"node_modules", "__pycache__", "venv", "site-packages", "dist", "build"})

#: File suffix -> format name.
FORMATS = {
    **dict.fromkeys(
        """.txt .rst .tex .log .csv .tsv .json .jsonl .ndjson .ipynb .xml .svg .yaml
        .yml .toml .ini .cfg .conf .srt .vtt .py .pyi .js .mjs .cjs .jsx .ts .tsx .css .scss .java
        .kt .swift .c .h .cc .cpp .hpp .cs .go .rs .rb .php .pl .lua .r .sql .sh .bash .ps1
        .bat""".split(),
        "text",
    ),
    ".md": "markdown",
    ".markdown": "markdown",
    ".html": "html",
    ".htm": "html",
    ".xhtml": "html",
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
    """Scan a document already read, as ``format``: ``str`` for ``"text"``, ``"markdown"`` and
    ``"html"``, ``bytes`` for ``"docx"`` and ``"pdf"``."""
    if format in BINARY:
        if not isinstance(source, bytes):
            raise TypeError(f"{format} takes bytes, not {type(source).__name__}")
        scanner = scan_pdf if format == "pdf" else scan_docx
        return scanner(source, policy=policy, languages=languages)
    if not isinstance(source, str):
        raise TypeError(f"{format} takes str, not {type(source).__name__}")
    if format == "text":
        return scan(source, policy=policy, languages=languages)
    if format == "markdown":
        return scan_markdown(source, policy=policy, languages=languages)
    if format == "html":
        return scan_html(source, policy=policy, languages=languages)
    raise ValueError(f"unknown format {format!r}; expected one of {sorted(set(FORMATS.values()))}")


# UTF-32 first: its little-endian BOM starts with UTF-16's.
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)


def _decode(data: bytes) -> tuple[str, bytes, str]:
    """``(text, BOM, encoding)``. ``BOM + text.encode(encoding, _errors(encoding))`` undoes it,
    but for a UTF-8 BOM, which is dropped."""
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            return data[len(bom) :].decode(encoding, _errors(encoding)), bom, encoding
    return data.decode("utf-8-sig", _errors("utf-8")), b"", "utf-8"


def _errors(encoding: str) -> str:
    return "surrogateescape" if encoding == "utf-8" else "surrogatepass"


def read_text(path: Path) -> str:
    """UTF-8, or the UTF-16/32 a BOM announces (the BOM dropped). Undecodable UTF-8 bytes become
    lone surrogates, which the scan reports as ``PT.INVIS.PRIVATE_USE`` at their offset instead of
    failing the whole file; truncated UTF-16/32 raises ``ValueError``."""
    return _decode(path.read_bytes())[0]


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
    report = scan_source(source, fmt, policy=policy, languages=languages)
    return replace(report, source=str(path))


def sanitize_file(
    src: str | PathLike[str],
    dst: str | PathLike[str],
    *,
    policy: Policy | None = None,
    languages: Iterable[str] | None = None,
) -> Report:
    """Write ``src`` to ``dst`` with what :func:`scan_file` reports undone; return that report.

    Text gets :func:`phantomtext.sanitize`. HTML, also in Markdown, is edited in place (flagged
    characters replaced, hidden text and comments removed, metadata attributes emptied); DOCX has
    hidden runs, tracked deletions, comment text and reported properties removed and flagged
    characters replaced. What the policy turns off or allows, and what ``languages`` accept, is
    kept. PDF is report-only in 1.0 and raises ``ValueError``. ``dst`` may be ``src``.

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
        return replace(report, source=str(src))
    text, bom, encoding = _decode(src.read_bytes())
    if fmt == "markdown":
        out, report = sanitize_markdown(text, policy=policy, languages=languages)
    elif fmt == "html":
        out, report = sanitize_html(text, policy=policy, languages=languages)
    else:
        report = scan(text, policy=policy, languages=languages)
        out = sanitize(text, policy=policy, languages=languages)
    dst.write_bytes(bom + out.encode(encoding, _errors(encoding)))
    return replace(report, source=str(src))


def files(paths: Iterable[str | PathLike[str]], *, every: bool = False) -> Iterator[Path]:
    """The files ``paths`` name: each file as given, and each directory's supported files,
    recursively and sorted, skipping hidden directories and :data:`SKIPPED_DIRS`. With ``every``,
    unsupported files too."""
    for p in map(Path, paths):
        if not p.is_dir():
            yield p
            continue
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIPPED_DIRS)
            for name in sorted(names):
                if every or Path(name).suffix.lower() in FORMATS:
                    yield Path(root) / name


def scan_paths(
    paths: Iterable[str | PathLike[str]],
    *,
    policy: Policy | None = None,
    languages: Iterable[str] | None = None,
    jobs: int = 8,
) -> Iterator[Report]:
    """:func:`scan_file` over files and directories (see :func:`files`), ``jobs`` at a time; reports
    come in path order, each naming its file in ``source``. An unreadable or unsupported file
    raises when its turn comes.

    >>> import phantomtext as pt, tempfile, pathlib
    >>> d = pathlib.Path(tempfile.mkdtemp())
    >>> _ = (d / "a.txt").write_text("clean", encoding="utf-8")
    >>> _ = (d / "b.txt").write_text("pay" + chr(0x200B) + "load", encoding="utf-8")
    >>> [(pathlib.Path(r.source).name, len(r.findings)) for r in pt.scan_paths([d])]
    [('a.txt', 0), ('b.txt', 1)]
    """
    langs = list(languages) if languages is not None else None
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        yield from pool.map(lambda f: scan_file(f, policy=policy, languages=langs), files(paths))
