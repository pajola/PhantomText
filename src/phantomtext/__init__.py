"""PhantomText — find invisible and deceiving content in text and documents.

>>> import phantomtext as pt
>>> pt.scan("hello\u202eworld").findings[0].id
'PT.INVIS.BIDI_CONTROL'

``scan_file`` and ``scan_paths`` read text, Markdown, HTML, DOCX and PDF; ``sanitize_file``
rewrites all but PDF. The ``phantomtext`` command wraps them (``phantomtext --help``).
The 0.1 API (``FileScanner``, ``ContentObfuscator``...) was removed in 1.0 (ADR-018); it stays
available as ``phantomtext==0.1.1``.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version
from typing import Any

from ._scan import sanitize, scan
from .core.report import Finding, Report, Severity
from .formats import sanitize_file, scan_file, scan_paths
from .policy import Policy

try:
    __version__ = _version("phantomtext")
except PackageNotFoundError:  # package is not installed (e.g. running from source)
    __version__ = "0.0.0"

__author__ = "Luca Pajola"
__email__ = "lucapajola94@gmail.com"

__all__ = [
    "Finding", "Policy", "Report", "Severity", "sanitize", "sanitize_file", "scan", "scan_file",
    "scan_paths",
]  # fmt: skip

_REMOVED = {"ContentInjector", "ContentObfuscator", "FileScanner", "FileSanitizer"}


def __getattr__(name: str) -> Any:
    if name in _REMOVED:
        raise AttributeError(
            f"phantomtext.{name} is the 0.1 API, removed in 1.0: use phantomtext.scan_file / "
            f"sanitize_file, or pin phantomtext==0.1.1"
        )
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
