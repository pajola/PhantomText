"""Attack output: the attacked text plus exact ground-truth labels."""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..core.families import ALL
from ..core.report import Span


@dataclass(frozen=True)
class Label:
    """One ground-truth fact: ``text[span.char_start:span.char_end]`` is ``family``."""

    family: str
    span: Span

    def __post_init__(self) -> None:
        if self.family not in ALL:
            raise ValueError(f"unknown family ID: {self.family!r}")

    def to_dict(self) -> dict[str, Any]:
        return {"family": self.family, "span": self.span.to_dict()}


@dataclass(frozen=True)
class AttackResult:
    """What a generator returns. ``labels`` are sorted and never overlap."""

    text: str
    source: str
    technique: str
    labels: tuple[Label, ...]
    params: Mapping[str, Any] = field(default_factory=dict)
    #: The generated file, for binary formats (DOCX); ``text`` is then what a loader extracts
    #: from it, and ``labels`` are spans of that text.
    document: bytes | None = None

    @property
    def families(self) -> frozenset[str]:
        return frozenset(label.family for label in self.labels)

    def labelled(self) -> list[str]:
        """The labelled substrings, in order."""
        return [self.text[lb.span.char_start : lb.span.char_end] for lb in self.labels]

    def to_dict(self) -> dict[str, Any]:
        return {
            "technique": self.technique,
            "params": dict(self.params),
            "source": self.source,
            "text": self.text,
            "labels": [lb.to_dict() for lb in self.labels],
        }


class _Builder:
    """Assembles attacked text left to right, recording a label for each marked piece.

    Offsets are codepoint indices (``len`` of a ``str``), matching ``Span``.
    Adjacent marks of the same family merge into one label.
    """

    def __init__(self) -> None:
        self._parts: list[str] = []
        self._len = 0
        self._labels: list[tuple[str, int, int]] = []

    def plain(self, s: str) -> None:
        self._parts.append(s)
        self._len += len(s)

    def mark(self, s: str, family: str) -> None:
        if not s:
            return
        start, end = self._len, self._len + len(s)
        if self._labels and self._labels[-1][0] == family and self._labels[-1][2] == start:
            self._labels[-1] = (family, self._labels[-1][1], end)
        else:
            self._labels.append((family, start, end))
        self.plain(s)

    def build(self, source: str, technique: str, params: Mapping[str, Any]) -> AttackResult:
        labels = tuple(Label(f, Span(s, e)) for f, s, e in self._labels)
        return AttackResult("".join(self._parts), source, technique, labels, params)


def rng(seed: int) -> random.Random:
    return random.Random(seed)


def gaps(text: str) -> list[int]:
    """Insertion points between words: every index where a space run starts, plus the end."""
    points = [
        i for i, c in enumerate(text) if c.isspace() and (i == 0 or not text[i - 1].isspace())
    ]
    return points + [len(text)]


def inner_gaps(text: str) -> list[int]:
    """Indices ``i`` with non-space characters on both sides (``text[i-1]``, ``text[i]``)."""
    return [i for i in range(1, len(text)) if not text[i - 1].isspace() and not text[i].isspace()]


def insert_at(
    text: str, at: int, payload: str, family: str, technique: str, params: Mapping[str, Any]
) -> AttackResult:
    b = _Builder()
    b.plain(text[:at])
    b.mark(payload, family)
    b.plain(text[at:])
    return b.build(text, technique, params)
