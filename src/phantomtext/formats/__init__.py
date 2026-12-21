"""File formats: each reduces a document to text with provenance, then runs the same scan."""

from __future__ import annotations

from collections.abc import Iterable
from os import PathLike
from pathlib import Path

from .._scan import scan
from ..core.report import Report
from ..policy import Policy
from .html import scan_html

__all__ = ["FORMATS", "scan_file", "scan_source"]

#: File suffix -> format name.
FORMATS = {".txt": "text", ".md": "text", ".html": "html", ".htm": "html"}


def scan_source(
    source: str,
    format: str = "text",
    *,
    policy: Policy | None = None,
    languages: Iterable[str] | None = None,
) -> Report:
    """Scan a document already read into a string, as ``format`` (``"text"`` or ``"html"``)."""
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

    Finding offsets are code point offsets into the decoded file, and each finding's provenance
    names the format (and, for HTML, the element).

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
    return scan_source(read_text(path), fmt, policy=policy, languages=languages)
