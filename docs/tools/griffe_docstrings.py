"""Griffe extension: our reST-flavoured docstrings as Markdown for the API page.

Doctests become ``pycon`` blocks (else ``[('a', 1)]`` reads as a link) and roles such as
``:func:`x``` become plain code.
"""

from __future__ import annotations

import re
from typing import Any

import griffe

_DOCTEST = re.compile(r"^>>> .*(?:\n.+)*", re.M)
_ROLE = re.compile(r":(?:func|class|meth|data|mod|attr):`~?([^`]+)`")


def to_markdown(text: str) -> str:
    text = _ROLE.sub(r"`\1`", text).replace("\\ ", "")  # "\\ " is reST's no-space separator
    return _DOCTEST.sub(lambda m: f"\n```pycon\n{m[0]}\n```\n", text)


class Docstrings(griffe.Extension):
    def on_object(self, *, obj: griffe.Object, **kwargs: Any) -> None:
        if obj.docstring:
            obj.docstring.value = to_markdown(obj.docstring.value)
