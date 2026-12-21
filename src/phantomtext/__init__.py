"""PhantomText — find invisible and deceiving content in text and documents.

>>> import phantomtext as pt
>>> pt.scan("hello\u202eworld").findings[0].id
'PT.INVIS.BIDI_CONTROL'

The rest of the 1.0 API (``sanitize``, ``Policy``, files) lands across M2–M4 (V1-PLAN).
The 0.1 classes live in :mod:`phantomtext.legacy` until 1.1.
"""

from __future__ import annotations

from importlib import import_module
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version
from typing import Any

from ._scan import scan
from .core.report import Finding, Report, Severity

try:
    __version__ = _version("phantomtext")
except PackageNotFoundError:  # package is not installed (e.g. running from source)
    __version__ = "0.0.0"

__author__ = "Luca Pajola"
__email__ = "lucapajola94@gmail.com"

__all__ = ["Finding", "Report", "Severity", "scan"]

_LEGACY_NAMES = {"ContentInjector", "ContentObfuscator", "FileScanner", "FileSanitizer"}


def __getattr__(name: str) -> Any:
    # 0.1 compatibility: ``phantomtext.FileScanner`` still resolves, via legacy.
    if name in _LEGACY_NAMES:
        return getattr(import_module(".legacy", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
