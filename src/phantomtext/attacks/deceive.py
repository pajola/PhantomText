"""Generators for the deceiving character families (``PT.DECEIVE.*``).

Look-alike sets follow ``docs/spec/TAXONOMY.md``; the general confusable pairs
come from the vendored UTS#39 ``intentional.txt``.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from importlib import resources
from random import Random

from ._result import AttackResult, _Builder, rng

# TAXONOMY PT.DECEIVE.HOMOGLYPH: Latin -> Cyrillic / Greek near-identical glyphs.
_CYRILLIC = {
    "a": "а", "e": "е", "o": "о", "p": "р", "c": "с",
    "x": "х", "y": "у", "i": "і", "s": "ѕ", "j": "ј",
    "A": "А", "B": "В", "E": "Е", "K": "К", "M": "М",
    "H": "Н", "O": "О", "P": "Р", "C": "С", "T": "Т",
    "X": "Х",
}  # fmt: skip
_GREEK = {
    "o": "ο", "v": "ν", "p": "ρ", "u": "υ", "i": "ι",
    "A": "Α", "B": "Β", "E": "Ε", "Z": "Ζ", "H": "Η",
    "I": "Ι", "K": "Κ", "M": "Μ", "N": "Ν", "O": "Ο",
    "P": "Ρ", "T": "Τ", "Y": "Υ", "X": "Χ",
}  # fmt: skip
HOMOGLYPHS = {"cyrillic": _CYRILLIC, "greek": _GREEK}

# Combining Diacritical Marks, minus U+034F COMBINING GRAPHEME JOINER (invisible, not a mark).
COMBINING_MARKS = tuple(chr(c) for c in range(0x0300, 0x0370) if c != 0x034F)

_DIGITS = ("ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE")
_MATH_LETTER = re.compile(r"^MATHEMATICAL (.+) (CAPITAL|SMALL) ([A-Z])$")
_MATH_DIGIT = re.compile(r"^MATHEMATICAL (.+) DIGIT ([A-Z]+)$")


def _pick(rate: float, r: Random, eligible: list[int]) -> set[int]:
    if not 0.0 < rate <= 1.0:
        raise ValueError(f"rate must be in (0, 1], got {rate}")
    if not eligible:
        raise ValueError("text has no characters this technique can substitute")
    chosen = {i for i in eligible if r.random() < rate}
    return chosen or {r.choice(eligible)}


def _substitute(
    text: str,
    table: dict[str, list[str]],
    family: str,
    technique: str,
    seed: int,
    rate: float,
    **params: object,
) -> AttackResult:
    r = rng(seed)
    chosen = _pick(rate, r, [i for i, c in enumerate(text) if c in table])
    b = _Builder()
    for i, c in enumerate(text):
        if i in chosen:
            b.mark(r.choice(table[c]), family)
        else:
            b.plain(c)
    return b.build(text, technique, {"seed": seed, "rate": rate, **params})


def homoglyph(
    text: str, *, seed: int = 0, rate: float = 1.0, script: str = "cyrillic"
) -> AttackResult:
    """Swap Latin letters for Cyrillic or Greek look-alikes (``script="mixed"`` uses both)."""
    if script == "mixed":
        sources = list(HOMOGLYPHS.values())
    elif script in HOMOGLYPHS:
        sources = [HOMOGLYPHS[script]]
    else:
        raise ValueError(f"unknown script {script!r}; expected cyrillic, greek or mixed")
    table: dict[str, list[str]] = {}
    for source in sources:
        for latin, glyph in source.items():
            table.setdefault(latin, []).append(glyph)
    return _substitute(text, table, "PT.DECEIVE.HOMOGLYPH", "homoglyph", seed, rate, script=script)


@functools.lru_cache(maxsize=1)
def _intentional() -> dict[str, list[str]]:
    """UTS#39 intentional confusables, single code point pairs, both directions."""
    raw = resources.files("phantomtext.data").joinpath("intentional.txt").read_text("utf-8-sig")
    table: dict[str, list[str]] = {}
    for line in raw.splitlines():
        fields = line.split("#", 1)[0].split(";")
        if len(fields) != 2:
            continue
        left, right = fields[0].split(), fields[1].split()
        if len(left) != 1 or len(right) != 1:
            continue
        a, b = chr(int(left[0], 16)), chr(int(right[0], 16))
        table.setdefault(a, []).append(b)
        table.setdefault(b, []).append(a)
    return table


def confusable(text: str, *, seed: int = 0, rate: float = 1.0) -> AttackResult:
    """Swap characters for UTS#39 intentional confusables, in any script."""
    return _substitute(text, _intentional(), "PT.DECEIVE.CONFUSABLE", "confusable", seed, rate)


def zalgo(
    text: str, *, seed: int = 0, rate: float = 1.0, marks: tuple[int, int] = (3, 8)
) -> AttackResult:
    """Stack ``marks[0]..marks[1]`` combining marks on letters."""
    lo, hi = marks
    if not 1 <= lo <= hi:
        raise ValueError(f"marks must satisfy 1 <= lo <= hi, got {marks}")
    r = rng(seed)
    chosen = _pick(rate, r, [i for i, c in enumerate(text) if c.isalpha()])
    b = _Builder()
    for i, c in enumerate(text):
        b.plain(c)
        if i in chosen:
            stack = "".join(r.choice(COMBINING_MARKS) for _ in range(r.randint(lo, hi)))
            b.mark(stack, "PT.DECEIVE.ZALGO")
    return b.build(text, "zalgo", {"seed": seed, "rate": rate, "marks": [lo, hi]})


@functools.lru_cache(maxsize=1)
def _styles() -> dict[str, dict[str, str]]:
    """Style name -> {ASCII letter/digit: styled code point}, from Unicode character names.

    Unicode leaves holes (e.g. MATHEMATICAL ITALIC SMALL H is U+210E PLANCK CONSTANT,
    outside the block); those letters are simply absent from the style.
    """
    styles: dict[str, dict[str, str]] = {}
    for cp in range(0x1D400, 0x1D800):
        name = unicodedata.name(chr(cp), "")
        if m := _MATH_LETTER.match(name):
            style, case, letter = m.groups()
            key = letter if case == "CAPITAL" else letter.lower()
        elif (m := _MATH_DIGIT.match(name)) and m.group(2) in _DIGITS:
            style, key = m.group(1), str(_DIGITS.index(m.group(2)))
        else:
            continue
        styles.setdefault(style.lower().replace(" ", "-"), {})[key] = chr(cp)
    ascii_alnum = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    styles["fullwidth"] = {c: chr(ord(c) + 0xFEE0) for c in ascii_alnum}
    return styles


def styled_alphanumeric(
    text: str, *, seed: int = 0, rate: float = 1.0, style: str = "bold"
) -> AttackResult:
    """Swap ASCII letters/digits for Mathematical Alphanumeric or Fullwidth forms."""
    styles = _styles()
    if style not in styles:
        raise ValueError(f"unknown style {style!r}; expected one of {sorted(styles)}")
    table = {k: [v] for k, v in styles[style].items()}
    return _substitute(
        text,
        table,
        "PT.DECEIVE.STYLED_ALPHANUMERIC",
        "styled_alphanumeric",
        seed,
        rate,
        style=style,
    )


def styles() -> list[str]:
    """Available ``style`` values for :func:`styled_alphanumeric`."""
    return sorted(_styles())
