"""Generate ``rust/src/tables.rs``: the Unicode tables the kernel reads (V1-PLAN §3a).

- ``RANGES``: one class per code point for stage 2 (families from V1-PLAN §4).
- ``PROPS``: script and letter/mark/emoji flags per code point, for stages 3-4.
- ``COMPOSE``: canonical pairs (base, mark) -> composite, to tell accents from Zalgo.
- ``CONFUSABLE``: UTS#39 intentional confusable pairs plus TAXONOMY's homoglyph pairs, both ways.
- ``LOCALES``: per language, the characters CLDR expects in its text (V1-PLAN §3b).
- ``STYLED_BASE``: styled and fullwidth letters/digits -> the plain one NFKC gives (for sanitize).

General category, decompositions and NFC come from this interpreter's ``unicodedata``, pinned to
:data:`UNICODE_VERSION`. Script and emoji properties come from the vendored files in
``rust/data/ucd/`` (Python has neither); exemplar sets from ``rust/data/cldr/`` (CLDR 46).
The output is reproducible::

    python3.14 rust/tools/gen_tables.py           # rewrite rust/src/tables.rs
    python3.14 rust/tools/gen_tables.py --check   # exit 1 if it is stale
"""

from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

UNICODE_VERSION = "16.0.0"
RUST = Path(__file__).resolve().parents[1]
OUT = RUST / "src" / "tables.rs"
UCD = RUST / "data" / "ucd"
CLDR = RUST / "data" / "cldr"
INTENTIONAL = RUST.parent / "src" / "phantomtext" / "data" / "intentional.txt"

# Class IDs. ``rust/src/lib.rs`` maps each to a family and a default severity.
CLASSES = (
    "NONE",
    "ZERO_WIDTH",
    "BIDI_CONTROL",
    "TAG",
    "VARIATION_SELECTOR",
    "WHITESPACE",
    "SOFT_HYPHEN",
    "INTERLINEAR_ANNOTATION",
    "LINE_SEPARATOR",
    "CONTROL",
    "PRIVATE_USE",
    "FORMAT",
    "BIDI_MARK",
    "STYLED",
    "FULLWIDTH_ALNUM",
    "ENCLOSED",
)
C = {name: i for i, name in enumerate(CLASSES)}

ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF}
BIDI_CONTROL = {*range(0x202A, 0x202F), *range(0x2066, 0x206A)}
# LRM, RLM, ALM: legitimate in mixed-direction text; the kernel judges them in context.
BIDI_MARKS = {0x200E, 0x200F, 0x061C}
FULLWIDTH_ALNUM = {*range(0xFF10, 0xFF1A), *range(0xFF21, 0xFF3B), *range(0xFF41, 0xFF5B)}
SOFT_HYPHEN = {0x00AD, 0x034F, 0x115F, 0x1160, 0x3164, 0xFFA0}
# Prepended concatenation marks (Arabic number signs, Syriac abbreviation, Kaithi/Kirat number
# signs): Cf, but they render visibly over the digits that follow.
# Drawn as nothing, though not Cf: the Khmer inherent vowels and the musical null notehead.
BLANK_SYMBOLS = {0x17B4, 0x17B5, 0x1D159}
BRAILLE_BLANK = 0x2800
MONGOLIAN_SELECTORS = {0x180B, 0x180C, 0x180D, 0x180F}
# NEGATIVE CIRCLED and NEGATIVE SQUARED LATIN CAPITAL LETTERs have no decomposition.
NEGATIVE_LETTERS = {base + i: ord("A") + i for base in (0x1F150, 0x1F170) for i in range(26)}
PREPENDED_MARKS = {*range(0x0600, 0x0606), 0x06DD, 0x070F, 0x0890, 0x0891, 0x08E2, 0x110BD, 0x110CD}
LAYOUT = {0x09, 0x0A, 0x0D}
VISIBLE_SPACES = {0x0020, 0x1680}  # ASCII space; Ogham space mark renders as a dash


def enclosed_base(cp: int) -> int | None:
    """The ASCII letter in a circle or square, or raised or lowered (``\u24d0``, ``\u207f``)."""
    if cp in NEGATIVE_LETTERS:
        return NEGATIVE_LETTERS[cp]
    kind, _, target = unicodedata.decomposition(chr(cp)).partition(" ")
    if kind not in ("<circle>", "<square>", "<super>", "<sub>") or " " in target:
        return None
    base = int(target, 16)
    # Not the ordinal indicators: Spanish and Italian write them.
    return base if base < 0x80 and chr(base).isalpha() and cp not in (0xAA, 0xBA) else None


def classify(cp: int) -> int:
    if cp in BLANK_SYMBOLS:
        return C["FORMAT"]
    if cp == BRAILLE_BLANK:
        return C["WHITESPACE"]
    if cp in MONGOLIAN_SELECTORS:
        return C["VARIATION_SELECTOR"]
    if enclosed_base(cp) is not None:
        return C["ENCLOSED"]
    if cp in LAYOUT or cp in PREPENDED_MARKS:
        return C["NONE"]
    if cp in BIDI_MARKS:
        return C["BIDI_MARK"]
    if cp in FULLWIDTH_ALNUM:
        return C["FULLWIDTH_ALNUM"]
    if unicodedata.decomposition(chr(cp)).startswith("<font>"):
        return C["STYLED"]
    if cp in ZERO_WIDTH:
        return C["ZERO_WIDTH"]
    if cp in BIDI_CONTROL:
        return C["BIDI_CONTROL"]
    if 0xE0000 <= cp <= 0xE007F:
        return C["TAG"]
    if 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF:
        return C["VARIATION_SELECTOR"]
    if 0xFFF9 <= cp <= 0xFFFB:
        return C["INTERLINEAR_ANNOTATION"]
    if cp in (0x2028, 0x2029):
        return C["LINE_SEPARATOR"]
    if cp in SOFT_HYPHEN:
        return C["SOFT_HYPHEN"]
    cat = unicodedata.category(chr(cp))
    if cp == 0x180E or (cat == "Zs" and cp not in VISIBLE_SPACES):
        return C["WHITESPACE"]
    if cat == "Cc":
        return C["CONTROL"]
    if cat in ("Co", "Cn", "Cs"):
        return C["PRIVATE_USE"]
    if cat == "Cf":
        return C["FORMAT"]
    return C["NONE"]


# --- properties -------------------------------------------------------------------

# LOOK_ALIKE: in CONFUSABLE. AMBIGUOUS: a Latin/Greek/Cyrillic letter that mimics a letter of one
# of the other two (an ASCII letter, for Latin) -- it can't tell which script a text is in.
FLAGS = (
    "LETTER", "MARK", "NONSPACING", "EXT_PICT", "EMOJI", "EMOJI_MODIFIER", "LOOK_ALIKE", "AMBIGUOUS"
)  # fmt: skip
LGC = ("Latin", "Greek", "Cyrillic")
F = {name: 1 << i for i, name in enumerate(FLAGS)}
EMOJI_PROPS = {
    "Extended_Pictographic": F["EXT_PICT"],
    "Emoji": F["EMOJI"],
    "Emoji_Modifier": F["EMOJI_MODIFIER"],
}


def _ucd(name: str) -> list[tuple[int, int, str]]:
    rows = []
    for line in (UCD / name).read_text("utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        cps, value = (x.strip() for x in line.split(";"))
        lo, _, hi = cps.partition("..")
        rows.append((int(lo, 16), int(hi or lo, 16), value))
    return rows


def scripts() -> tuple[list[str], dict[int, int]]:
    """Script names (index 0 is Unknown) and the script index of every listed code point."""
    rows = _ucd("Scripts.txt")
    names = ["Unknown", *sorted({v for *_, v in rows})]
    index = {n: i for i, n in enumerate(names)}
    by_cp = {cp: index[v] for lo, hi, v in rows for cp in range(lo, hi + 1)}
    return names, by_cp


def props() -> tuple[list[str], list[tuple[int, int, int, int]]]:
    names, script = scripts()
    emoji = [0] * 0x110000
    for lo, hi, v in _ucd("emoji-data.txt"):
        for cp in range(lo, hi + 1):
            emoji[cp] |= EMOJI_PROPS.get(v, 0)
    look_alikes: dict[int, list[int]] = {}
    for a, b in confusables():
        look_alikes.setdefault(a, []).append(b)

    def name(cp: int) -> str:
        return names[script.get(cp, 0)]

    def ambiguous(cp: int) -> bool:
        return name(cp) in LGC and any(
            name(d) in LGC and name(d) != name(cp) and (name(d) != "Latin" or d < 0x80)
            for d in look_alikes.get(cp, ())
        )

    out: list[tuple[int, int, int, int]] = []
    for cp in range(0x110000):
        cat = unicodedata.category(chr(cp))
        flags = emoji[cp]
        if cat[0] == "L":
            flags |= F["LETTER"]
        if cat[0] == "M":
            flags |= F["MARK"] | (F["NONSPACING"] if cat in ("Mn", "Me") else 0)
        if cp in look_alikes:
            flags |= F["LOOK_ALIKE"] | (F["AMBIGUOUS"] if cat[0] == "L" and ambiguous(cp) else 0)
        sc = script.get(cp, 0)
        if sc == 0 and flags == 0:
            continue
        if out and out[-1][1] == cp - 1 and out[-1][2:] == (sc, flags):
            out[-1] = (out[-1][0], cp, sc, flags)
        else:
            out.append((cp, cp, sc, flags))
    return names, out


def compositions() -> list[tuple[int, int, int]]:
    out = []
    for cp in range(0x110000):
        d = unicodedata.decomposition(chr(cp))
        if not d or d.startswith("<"):
            continue
        parts = [int(x, 16) for x in d.split()]
        if len(parts) == 2 and unicodedata.normalize("NFC", chr(parts[0]) + chr(parts[1])) == chr(
            cp
        ):
            out.append((parts[0], parts[1], cp))
    return sorted(out)


# TAXONOMY.md, PT.DECEIVE.HOMOGLYPH: the Cyrillic/Greek letters it names as look-alikes of Latin.
# UTS#39 intentional.txt lists only some of them (it has Greek Ο for O, but not Cyrillic О).
TAXONOMY_HOMOGLYPHS = (
    "aа eе oо pр cс xх yу iі sѕ jј "
    "AА BВ EЕ KК MМ HН OО PР CС TТ XХ "
    "oο vν pρ uυ iι kκ "
    "AΑ BΒ EΕ ZΖ HΗ IΙ KΚ MΜ NΝ OΟ PΡ TΤ YΥ XΧ"
)


# Cyrillic letters that pass for Latin ones, one way only: `l`, `h` and `d` are too common in
# English words quoted in Cyrillic text to be suspected of imitating these rare letters.
CYRILLIC_FOR_LATIN = "ӏl һh ԁd ԛq ԝw ԚQ ԜW"


def confusables() -> list[tuple[int, int]]:
    pairs = {(ord(a), ord(b)) for a, b in TAXONOMY_HOMOGLYPHS.split()}
    pairs |= {(b, a) for a, b in pairs}
    for line in INTENTIONAL.read_text("utf-8-sig").splitlines():
        fields = line.split("#", 1)[0].split(";")
        if len(fields) != 2:
            continue
        a, b = fields[0].split(), fields[1].split()
        if len(a) == len(b) == 1:
            x, y = int(a[0], 16), int(b[0], 16)
            pairs |= {(x, y), (y, x)}
    pairs |= {(ord(a), ord(b)) for a, b in CYRILLIC_FOR_LATIN.split()}
    return sorted(pairs)


# --- languages (CLDR exemplar sets) -------------------------------------------------

CLDR_SETS = ("exemplarCharacters", "auxiliary", "punctuation", "numbers")
# Hidden characters V1-PLAN §3b/§4 allows for a language that CLDR doesn't list.
EXTRA = {
    "fr": "\u00a0\u202f",  # NBSP before ; : ! ? and in « », narrow NBSP in numbers
    **dict.fromkeys(("de", "nl", "da", "sv", "nb", "fi", "is", "hu"), "\u00ad"),  # compounds
}
# Scripts too large to list letter by letter: a language that uses one accepts all of it.
WHOLE_SCRIPTS = ("Han", "Hangul", "Hiragana", "Katakana")


def parse_unicode_set(text: str) -> set[str]:
    """The CLDR subset of UnicodeSet syntax: literals, ``\\x`` escapes, ``\\uXXXX``,
    ``\\UXXXXXXXX``, ``{sequences}`` and ``a-b`` ranges, inside ``[...]``."""
    s = text.strip()
    if not (s.startswith("[") and s.endswith("]")):
        raise ValueError(f"not a UnicodeSet: {text[:30]!r}")
    s = s[1:-1]

    def one(i: int) -> tuple[str, int]:
        if s[i] != "\\":
            return s[i], i + 1
        if s[i + 1] == "u":
            return chr(int(s[i + 2 : i + 6], 16)), i + 6
        if s[i + 1] == "U":
            return chr(int(s[i + 2 : i + 10], 16)), i + 10
        return s[i + 1], i + 2

    out: set[str] = set()
    i = 0
    while i < len(s):
        if s[i] == " ":
            i += 1
        elif s[i] == "{":
            seq, i = "", i + 1
            while s[i] != "}":
                c, i = one(i)
                seq += c
            out.add(seq)
            i += 1
        else:
            c, i = one(i)
            if i + 1 < len(s) and s[i] == "-":
                d, i = one(i + 1)
                out |= {chr(x) for x in range(ord(c), ord(d) + 1)}
            else:
                out.add(c)
    return out


def locales(
    script_names: list[str], script: dict[int, int]
) -> list[tuple[str, list[int], list[str]]]:
    """``(locale, code points, whole scripts)`` per vendored locale, sorted by name.

    Code points cover every listed item in NFC and NFD, both cases, plus ASCII."""
    out = []
    for path in sorted(CLDR.glob("*.json")):
        data = json.loads(path.read_text("utf-8"))
        loc = next(iter(data["main"]))
        chars = data["main"][loc]["characters"]
        items = set().union(*(parse_unicode_set(chars[k]) for k in CLDR_SETS if k in chars))
        items |= set(EXTRA.get(loc, ""))
        cps = set(range(0x80))
        for item in items:
            for form in (item, item.upper(), item.lower()):
                for norm in ("NFC", "NFD"):
                    cps |= {ord(c) for c in unicodedata.normalize(norm, form)}
        whole = sorted({script_names[script.get(cp, 0)] for cp in cps} & set(WHOLE_SCRIPTS))
        cps = {cp for cp in cps if script_names[script.get(cp, 0)] not in whole}
        out.append((loc, sorted(cps), whole))
    return sorted(out)  # by locale name, for binary search (not by file name: zh-Hant < zh.json)


def _runs(cps: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for cp in cps:
        if out and out[-1][1] == cp - 1:
            out[-1] = (out[-1][0], cp)
        else:
            out.append((cp, cp))
    return out


def ranges() -> list[tuple[int, int, int]]:
    out: list[tuple[int, int, int]] = []
    for cp in range(0x110000):
        cls = classify(cp)
        if cls == C["NONE"]:
            continue
        if out and out[-1][1] == cp - 1 and out[-1][2] == cls:
            out[-1] = (out[-1][0], cp, cls)
        else:
            out.append((cp, cp, cls))
    return out


def _ascii(rows: list[tuple[int, int, int, int]], cp: int) -> tuple[int, int]:
    return next(((sc, fl) for lo, hi, sc, fl in rows if lo <= cp <= hi), (0, 0))


def styled_base() -> list[tuple[int, int]]:
    out = []
    for lo, hi, cls in ranges():
        if cls not in (C["STYLED"], C["FULLWIDTH_ALNUM"], C["ENCLOSED"]):
            continue
        for cp in range(lo, hi + 1):
            if cls == C["ENCLOSED"]:
                letter = enclosed_base(cp)
                assert letter is not None
                out.append((cp, letter))
                continue
            base = unicodedata.normalize("NFKC", chr(cp))
            if len(base) == 1 and base != chr(cp):
                out.append((cp, ord(base)))
    return out


def _const(name: str) -> str:
    return "SC_" + name.upper()


def render() -> str:
    table = ranges()
    script_names, prop_rows = props()
    names, by_cp = scripts()
    locale_rows = locales(names, by_cp)
    lines = [
        "// @generated by rust/tools/gen_tables.py. Do not edit.",
        "#![allow(dead_code)]",
        "",
        f'pub const UNICODE_VERSION: &str = "{UNICODE_VERSION}";',
        "",
        *(f"pub const {name}: u8 = {i};" for i, name in enumerate(CLASSES)),
        "",
        *(f"pub const {name}: u8 = {bit};" for name, bit in F.items()),
        "",
        *(f"pub const {_const(n)}: u8 = {i};" for i, n in enumerate(script_names)),
        "",
        "pub static SCRIPT_NAMES: &[&str] = &[",
        *(f'    "{n}",' for n in script_names),
        "];",
        "",
        "/// `(script, flags)` of each ASCII code point.",
        "pub static ASCII_PROPS: [(u8, u8); 128] = [",
        *(f"    ({_ascii(prop_rows, cp)[0]}, {_ascii(prop_rows, cp)[1]})," for cp in range(128)),
        "];",
        "",
        "/// `(first, last, script, flags)`, sorted and disjoint. Unlisted: `(SC_UNKNOWN, 0)`.",
        "pub static PROPS: &[(u32, u32, u8, u8)] = &[",
        *(f"    (0x{lo:04X}, 0x{hi:04X}, {sc}, {fl})," for lo, hi, sc, fl in prop_rows),
        "];",
        "",
        "/// `(base, mark, composite)`, sorted: canonical compositions NFC performs.",
        "pub static COMPOSE: &[(u32, u32, u32)] = &[",
        *(f"    (0x{b:04X}, 0x{m:04X}, 0x{c:04X})," for b, m, c in compositions()),
        "];",
        "",
        "/// `(locale, expected code point ranges, scripts accepted whole)`, sorted by locale:",
        "/// every character CLDR lists for the language, in NFC and NFD, both cases, plus ASCII.",
        "pub type Locale = (&'static str, &'static [(u32, u32)], &'static [u8]);",
        "pub static LOCALES: &[Locale] = &[",
        *(
            f'    ("{loc}", &[{", ".join(f"(0x{a:04X}, 0x{b:04X})" for a, b in _runs(cps))}], '
            f"&[{', '.join(_const(w) for w in whole)}]),"
            for loc, cps, whole in locale_rows
        ),
        "];",
        "",
        "/// `(styled, plain)`, sorted: what NFKC makes of each styled or fullwidth letter/digit.",
        "pub static STYLED_BASE: &[(u32, u32)] = &[",
        *(f"    (0x{a:04X}, 0x{b:04X})," for a, b in styled_base()),
        "];",
        "",
        "/// `(code point, look-alike)`, sorted: UTS#39 intentional + TAXONOMY homoglyphs.",
        "pub static CONFUSABLE: &[(u32, u32)] = &[",
        *(f"    (0x{a:04X}, 0x{b:04X})," for a, b in confusables()),
        "];",
        "",
        "/// `(first, last, class)`, sorted and disjoint. Code points not listed are `NONE`.",
        "pub static RANGES: &[(u32, u32, u8)] = &[",
        *(f"    (0x{lo:04X}, 0x{hi:04X}, {CLASSES[c]})," for lo, hi, c in table),
        "];",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if unicodedata.unidata_version != UNICODE_VERSION:
        print(
            f"needs Unicode {UNICODE_VERSION}, this Python has {unicodedata.unidata_version}",
            file=sys.stderr,
        )
        return 2
    fresh = render()
    if "--check" in argv:
        if OUT.read_text("utf-8") != fresh:
            print(f"{OUT} is stale; run: python3.14 rust/tools/gen_tables.py", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(fresh, encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
