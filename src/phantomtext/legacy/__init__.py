"""The PhantomText 0.1 API, kept for one release (ADR-015).

Deprecated: importing anything from here emits a ``DeprecationWarning``. It is
removed in 1.1. Needs the ``legacy`` extra: ``pip install "phantomtext[legacy]"``.
"""

from __future__ import annotations

import warnings

warnings.warn(
    "phantomtext.legacy is the 0.1 API; it is deprecated and will be removed in 1.1.",
    DeprecationWarning,
    stacklevel=2,
)

from .content_injection import ContentInjector  # noqa: E402
from .content_obfuscation import ContentObfuscator  # noqa: E402
from .file_sanitization import FileSanitizer  # noqa: E402
from .file_scanning import FileScanner  # noqa: E402

__all__ = ["ContentInjector", "ContentObfuscator", "FileScanner", "FileSanitizer"]
