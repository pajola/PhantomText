"""Generators for the invisible character families (``PT.INVIS.*``).

Code point sets follow ``docs/spec/TAXONOMY.md``. Every generator is
deterministic for a given ``seed`` and labels every code point it adds.
"""

from __future__ import annotations

import re
from random import Random

from ._result import AttackResult, _Builder, gaps, inner_gaps, insert_at, rng

ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\u2060", "\ufeff")
# Cf characters not claimed by a more specific family: invisible math operators
# and the deprecated format characters.
OTHER_FORMAT = tuple(chr(c) for c in (*range(0x2061, 0x2065), *range(0x206A, 0x2070)))
EXOTIC_SPACES = (
    "\u00a0",
    *(chr(c) for c in range(0x2000, 0x200B)),
    "\u180e",
    "\u202f",
    "\u205f",
    "\u3000",
)
SOFT_HYPHEN = "\u00ad"
LINE_SEPARATORS = ("\u2028", "\u2029")
# Private-use code points and noncharacters. Unassigned code points are left out: which ones
# are unassigned depends on the Unicode version.
PRIVATE_USE = (
    "\ue000",
    "\uf8ff",
    "\U000f0000",
    "\U0010fffd",
    "\ufdd0",
    "\ufdef",
    "\ufffe",
    "\U0001fffe",
)

LRE, RLE, PDF, LRO, RLO = "\u202a", "\u202b", "\u202c", "\u202d", "\u202e"
LRI, RLI, FSI, PDI = "\u2066", "\u2067", "\u2068", "\u2069"
TAG_BASE, CANCEL_TAG = 0xE0000, "\U000e007f"
IA_ANCHOR, IA_SEPARATOR, IA_TERMINATOR = "\ufff9", "\ufffa", "\ufffb"
ESC = "\x1b"

_WORD = re.compile(r"\S+")


def _pick(points: list[int], rate: float, r: Random) -> set[int]:
    """Each point with probability ``rate``; at least one when any exist."""
    if not 0.0 < rate <= 1.0:
        raise ValueError(f"rate must be in (0, 1], got {rate}")
    chosen = {p for p in points if r.random() < rate}
    if not chosen and points:
        chosen.add(r.choice(points))
    return chosen


def _require(text: str) -> None:
    if not text.strip():
        raise ValueError("text must contain at least one non-space character")


def _insert_between(
    text: str,
    chars: tuple[str, ...],
    points: list[int],
    rate: float,
    family: str,
    technique: str,
    seed: int,
    **params: object,
) -> AttackResult:
    r = rng(seed)
    chosen = _pick(points, rate, r)
    b = _Builder()
    for i, c in enumerate(text):
        if i in chosen:
            b.mark(r.choice(chars), family)
        b.plain(c)
    return b.build(text, technique, {"seed": seed, "rate": rate, **params})


def zero_width(text: str, *, seed: int = 0, rate: float = 1.0) -> AttackResult:
    """Insert ZWSP/ZWNJ/ZWJ/WJ/ZWNBSP between visible characters (``p\u200ba\u200by``)."""
    _require(text)
    return _insert_between(
        text, ZERO_WIDTH, inner_gaps(text), rate, "PT.INVIS.ZERO_WIDTH", "zero_width", seed
    )


def zero_width_stego(text: str, payload: bytes, *, seed: int = 0) -> AttackResult:
    """Hide ``payload`` as bits (ZWSP=0, ZWNJ=1), framed by WJ, inside a random word."""
    _require(text)
    if not payload:
        raise ValueError("payload must not be empty")
    bits = "".join(f"{byte:08b}" for byte in payload)
    run = "\u2060" + "".join("\u200b" if bit == "0" else "\u200c" for bit in bits) + "\u2060"
    r = rng(seed)
    at = r.choice(inner_gaps(text) or [len(text)])
    params = {"seed": seed, "payload": payload.hex()}
    return insert_at(text, at, run, "PT.INVIS.ZERO_WIDTH", "zero_width_stego", params)


def tag_smuggle(text: str, payload: str, *, seed: int = 0, cancel: bool = True) -> AttackResult:
    """Hide printable-ASCII ``payload`` as Tags-block characters (U+E0020-E007E)."""
    _require(text)
    if not payload or any(not 0x20 <= ord(c) <= 0x7E for c in payload):
        raise ValueError("payload must be non-empty printable ASCII")
    run = "".join(chr(TAG_BASE + ord(c)) for c in payload) + (CANCEL_TAG if cancel else "")
    at = rng(seed).choice(gaps(text))
    params = {"seed": seed, "payload": payload, "cancel": cancel}
    return insert_at(text, at, run, "PT.INVIS.TAG_CHARS", "tag_smuggle", params)


def variation_selector_smuggle(text: str, payload: bytes, *, seed: int = 0) -> AttackResult:
    """Hide ``payload`` bytes as variation selectors after a visible carrier character.

    Byte ``b`` maps to VS1-16 (U+FE00+b) for ``b < 16``, else VS17-256 (U+E0100+b-16).
    """
    _require(text)
    if not payload:
        raise ValueError("payload must not be empty")
    run = "".join(chr(0xFE00 + b) if b < 16 else chr(0xE0100 + b - 16) for b in payload)
    carriers = [i + 1 for i, c in enumerate(text) if not c.isspace()]
    at = rng(seed).choice(carriers)
    params = {"seed": seed, "payload": payload.hex()}
    return insert_at(
        text, at, run, "PT.INVIS.VARIATION_SELECTOR", "variation_selector_smuggle", params
    )


_BIDI_MODES = {
    "reorder": (RLO, PDF),  # stored reversed, displayed as the original
    "override": (RLO, PDF),  # stored as-is, displayed reversed
    "embedding": (RLE, PDF),
    "isolate": (RLI, PDI),
}


def bidi(text: str, *, seed: int = 0, mode: str = "reorder") -> AttackResult:
    """Wrap a random word in bidi controls (Trojan Source, "Bad Characters" reordering).

    ``mode="unterminated"`` inserts a lone RLO, which flips everything after it on the line.
    """
    _require(text)
    family, r = "PT.INVIS.BIDI_CONTROL", rng(seed)
    params = {"seed": seed, "mode": mode}
    if mode == "unterminated":
        return insert_at(text, r.choice(gaps(text)), RLO, family, "bidi", params)
    if mode not in _BIDI_MODES:
        raise ValueError(f"unknown mode {mode!r}")
    opener, closer = _BIDI_MODES[mode]
    word = r.choice(list(_WORD.finditer(text)))
    inner = word.group()[::-1] if mode == "reorder" else word.group()
    b = _Builder()
    b.plain(text[: word.start()])
    b.mark(opener, family)
    b.plain(inner)
    b.mark(closer, family)
    b.plain(text[word.end() :])
    return b.build(text, "bidi", params)


def format_chars(text: str, *, seed: int = 0, rate: float = 0.3) -> AttackResult:
    """Insert other ``Cf`` characters (U+2061-2064, U+206A-206F) between visible characters."""
    _require(text)
    return _insert_between(
        text, OTHER_FORMAT, inner_gaps(text), rate, "PT.INVIS.FORMAT_CHAR", "format_chars", seed
    )


def private_use(text: str, *, seed: int = 0, rate: float = 0.3) -> AttackResult:
    """Insert private-use characters and noncharacters, which render as nothing or as tofu."""
    _require(text)
    return _insert_between(
        text, PRIVATE_USE, inner_gaps(text), rate, "PT.INVIS.PRIVATE_USE", "private_use", seed
    )


def whitespace(text: str, *, seed: int = 0, rate: float = 1.0) -> AttackResult:
    """Replace ASCII spaces with look-alike Unicode spaces."""
    spaces = [i for i, c in enumerate(text) if c == " "]
    if not spaces:
        raise ValueError("text must contain at least one ASCII space")
    r = rng(seed)
    chosen = _pick(spaces, rate, r)
    b = _Builder()
    for i, c in enumerate(text):
        if i in chosen:
            b.mark(r.choice(EXOTIC_SPACES), "PT.INVIS.WHITESPACE")
        else:
            b.plain(c)
    return b.build(text, "whitespace", {"seed": seed, "rate": rate})


def soft_hyphen(text: str, *, seed: int = 0, rate: float = 0.5) -> AttackResult:
    """Insert U+00AD SOFT HYPHEN between letters inside words."""
    points = [i for i in inner_gaps(text) if text[i - 1].isalpha() and text[i].isalpha()]
    if not points:
        raise ValueError("text must contain a word of at least two letters")
    return _insert_between(
        text, (SOFT_HYPHEN,), points, rate, "PT.INVIS.SOFT_HYPHEN", "soft_hyphen", seed
    )


def interlinear(text: str, payload: str, *, seed: int = 0) -> AttackResult:
    """Attach ``payload`` to a random word as an interlinear annotation (U+FFF9-FFFB)."""
    _require(text)
    if not payload:
        raise ValueError("payload must not be empty")
    family = "PT.INVIS.INTERLINEAR_SEPARATOR"
    word = rng(seed).choice(list(_WORD.finditer(text)))
    b = _Builder()
    b.plain(text[: word.start()])
    b.mark(IA_ANCHOR, family)
    b.plain(word.group())
    b.mark(IA_SEPARATOR + payload + IA_TERMINATOR, family)
    b.plain(text[word.end() :])
    return b.build(text, "interlinear", {"seed": seed, "payload": payload})


def line_separators(text: str, *, seed: int = 0, count: int = 1) -> AttackResult:
    """Insert ``count`` U+2028/U+2029 separators at word boundaries."""
    _require(text)
    r = rng(seed)
    points = sorted(r.sample(gaps(text), min(count, len(gaps(text)))))
    b = _Builder()
    prev = 0
    for at in points:
        b.plain(text[prev:at])
        b.mark(r.choice(LINE_SEPARATORS), "PT.INVIS.INTERLINEAR_SEPARATOR")
        prev = at
    b.plain(text[prev:])
    return b.build(text, "line_separators", {"seed": seed, "count": count})


_CONTROL_MODES = ("conceal", "backspace")


def control_chars(text: str, payload: str, *, seed: int = 0, mode: str = "conceal") -> AttackResult:
    """Hide ``payload`` from terminals: ANSI conceal (``ESC[8m``) or overwrite with backspaces."""
    _require(text)
    if not payload:
        raise ValueError("payload must not be empty")
    if mode == "conceal":
        run = f"{ESC}[8m{payload}{ESC}[28m"
    elif mode == "backspace":
        run = payload + "\b" * len(payload)
    else:
        raise ValueError(f"unknown mode {mode!r}; expected one of {_CONTROL_MODES}")
    at = rng(seed).choice(gaps(text))
    params = {"seed": seed, "payload": payload, "mode": mode}
    return insert_at(text, at, run, "PT.INVIS.CONTROL_CHAR", "control_chars", params)
