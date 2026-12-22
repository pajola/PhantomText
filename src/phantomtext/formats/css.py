"""Just enough CSS to tell whether text is visible: declarations, rules, colours, lengths.

Not a CSS engine. Selectors are compounds of ``tag``, ``.class``, ``#id`` and ``[attribute]``
joined by descendant and child combinators; the cascade follows ``!important``, specificity and
order. Selectors with sibling combinators or pseudo-classes are skipped (``:root`` is ``html``).
Custom properties are inherited and ``var()`` is resolved. A rule that animates appearance (a
transition or animation), or changes colour, opacity or visibility under a dynamic pseudo-class
(``:hover``, ``:focus``...), marks its classes and ids as *dynamic*: text they paint invisibly can
be revealed, as in fade-ins and spoiler tags. (A hover rule that only toggles ``display`` doesn't
count: it shows a menu, it doesn't repaint camouflaged text.)
"""

from __future__ import annotations

import colorsys
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

__all__ = [
    "Element", "Rule", "Sheet", "blend", "contrast", "parse_color", "parse_declarations",
    "parse_selector", "parse_sheet", "resolve", "split", "to_px",
]  # fmt: skip

_APPEARANCE = frozenset(
    {"opacity", "color", "visibility", "filter", "background", "background-color"}
)
_DYNAMIC_PSEUDO = re.compile(r":(hover|focus|focus-within|focus-visible|active|target|checked)")

_PRINT = re.compile(r"@media\s+(?:only\s+)?print\b[^,]*$", re.I)  # not what a screen shows

MAX_NESTING = 16  # at-rules inside at-rules
MAX_COMPOUNDS = 12  # in one selector
MAX_TESTS = 5_000_000  # selectors tried over a document: a guard against hostile style sheets
MAX_VALUE = 1000  # characters of a value after var() is resolved

Weight = tuple[bool, tuple[int, int, int], int]  # important, specificity, order

NAMED = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0),
    "blue": (0, 0, 255), "yellow": (255, 255, 0), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "silver": (192, 192, 192), "navy": (0, 0, 128),
    "maroon": (128, 0, 0), "purple": (128, 0, 128), "teal": (0, 128, 128),
    "orange": (255, 165, 0), "whitesmoke": (245, 245, 245), "snow": (255, 250, 250),
    "ivory": (255, 255, 240), "ghostwhite": (248, 248, 255), "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211), "gainsboro": (220, 220, 220), "darkgray": (169, 169, 169),
    "floralwhite": (255, 250, 240), "mintcream": (245, 255, 250), "azure": (240, 255, 255),
    "aliceblue": (240, 248, 255), "seashell": (255, 245, 238), "honeydew": (240, 255, 240),
    "linen": (250, 240, 230), "lavenderblush": (255, 240, 245), "oldlace": (253, 245, 230),
    "lightyellow": (255, 255, 224), "lightcyan": (224, 255, 255), "lavender": (230, 230, 250),
    "cornsilk": (255, 248, 220), "beige": (245, 245, 220), "darkblue": (0, 0, 139),
    "darkgreen": (0, 100, 0), "darkred": (139, 0, 0), "dimgray": (105, 105, 105),
    "dimgrey": (105, 105, 105), "darkgrey": (169, 169, 169), "darkslategray": (47, 79, 79),
    "midnightblue": (25, 25, 112), "indigo": (75, 0, 130), "olive": (128, 128, 0),
}  # fmt: skip

Color = tuple[float, float, float, float]  # r, g, b in 0-255, alpha in 0-1


def _strip_comments(css: str) -> str:
    out, at = [], 0
    while (start := css.find("/*", at)) >= 0:
        out.append(css[at:start])
        end = css.find("*/", start + 2)
        if end < 0:  # an unclosed comment runs to the end
            return "".join(out)
        at = end + 2
    return "".join([*out, css[at:]])


def _declarations(text: str) -> dict[str, tuple[bool, str]]:
    """``name -> (important, value)``; the last declaration of a name wins, unless an earlier one
    is ``!important`` and it isn't. Custom properties (``--x``) keep their case."""
    out: dict[str, tuple[bool, str]] = {}
    for decl in _strip_comments(text).split(";"):
        name, sep, value = decl.partition(":")
        name = name.strip()
        if not sep or not name:
            continue
        name = name if name.startswith("--") else name.lower()
        head, bang, tail = value.rpartition("!")
        important = bool(bang) and tail.strip().lower() == "important"
        if important or not out.get(name, (False, ""))[0]:
            out[name] = (important, (head if important else value).strip())
    return out


def parse_declarations(text: str) -> dict[str, str]:
    """``"a: b; c: d !important"`` -> ``{"a": "b", "c": "d"}`` (lower-cased names)."""
    return {name: value for name, (_, value) in _declarations(text).items()}


@dataclass(frozen=True)
class Element:
    """What selectors can test about an element."""

    tag: str
    classes: frozenset[str] = frozenset()
    id: str | None = None
    attrs: dict[str, str | None] = field(default_factory=dict, hash=False)


@dataclass(frozen=True)
class Compound:
    """``tag.class#id[name=value]``: ``attrs`` holds ``(name, operator or "", value)``."""

    tag: str | None = None
    classes: frozenset[str] = frozenset()
    ids: frozenset[str] = frozenset()
    attrs: tuple[tuple[str, str, str], ...] = ()

    def matches(self, el: Element) -> bool:
        return (
            self.tag in (None, "*", el.tag)
            and self.classes <= el.classes
            and (not self.ids or self.ids == {el.id})
            and all(_attribute(el.attrs, *test) for test in self.attrs)
        )


def _attribute(attrs: dict[str, str | None], name: str, op: str, want: str) -> bool:
    if name not in attrs:
        return False
    if not op:
        return True
    have = attrs[name] or ""
    if op == "=":
        return have == want
    if op == "~=":
        return want in have.split()
    if op == "|=":
        return have == want or have.startswith(want + "-")
    if not want:
        return False
    return {"^=": have.startswith, "$=": have.endswith, "*=": have.__contains__}[op](want)


@dataclass(frozen=True)
class Rule:
    """A selector: the element it styles (``subject``), and leftwards from it, the combinator
    (``" "`` or ``">"``) and compound its ancestors must match. ``declarations`` map a name to
    ``(weight, value)``; the greatest weight wins."""

    subject: Compound
    ancestors: tuple[tuple[str, Compound], ...] = ()
    declarations: dict[str, tuple[Weight, str]] = field(default_factory=dict, compare=False)

    def matches(self, path: Sequence[Element]) -> bool:
        """Whether the last element of ``path`` (outermost first) matches."""
        if not self.subject.matches(path[-1]):
            return False
        at = [len(path) - 1]  # where the compound to the right can sit
        for combinator, compound in self.ancestors:
            candidates = [i - 1 for i in at] if combinator == ">" else range(max(at))
            at = [i for i in candidates if i >= 0 and compound.matches(path[i])]
            if not at:
                return False
        return True

    @property
    def specificity(self) -> tuple[int, int, int]:
        parts = [self.subject, *(c for _, c in self.ancestors)]
        return (
            sum(len(c.ids) for c in parts),
            sum(len(c.classes) + len(c.attrs) for c in parts),
            sum(c.tag not in (None, "*") for c in parts),
        )


@dataclass
class Sheet:
    #: By id, else by one class, else by tag: a large sheet costs an element only what may match.
    rules: dict[str, dict[Rule, Rule]] = field(default_factory=dict)
    size: int = 0
    tests: int = 0
    dynamic_classes: set[str] = field(default_factory=set)
    dynamic_ids: set[str] = field(default_factory=set)

    def declarations(self, path: Sequence[Element], inline: str = "") -> dict[str, str]:
        """The winning declarations for the last element of ``path``, with its inline style."""
        el = path[-1]
        won: dict[str, tuple[Weight, str]] = {}
        for key in (f"#{el.id}", *(f".{c}" for c in el.classes), el.tag, "*"):
            bucket = self.rules.get(key, {})
            self.tests += len(bucket)
            if self.tests > MAX_TESTS:
                raise ValueError("style sheet too complex to evaluate")
            for rule in bucket:
                if rule.matches(path):
                    for name, weighed in rule.declarations.items():
                        if name not in won or won[name][0] < weighed[0]:
                            won[name] = weighed
        out = {name: value for name, (_, value) in won.items()}
        for name, (important, value) in _declarations(inline).items() if inline else ():
            if important or name not in won or not won[name][0][0]:
                out[name] = value
        return out

    def add(self, rule: Rule, decls: dict[str, tuple[bool, str]]) -> None:
        s = rule.subject
        key = (
            f"#{min(s.ids)}" if s.ids else f".{min(s.classes)}" if s.classes else s.tag or "*"
        )  # fmt: skip
        rule = self.rules.setdefault(key, {}).setdefault(rule, rule)
        self.size += 1
        for name, (important, value) in decls.items():
            weight = (important, rule.specificity, self.size)
            if name not in rule.declarations or rule.declarations[name][0] < weight:
                rule.declarations[name] = (weight, value)

    def is_dynamic(self, el: Element) -> bool:
        return bool(el.classes & self.dynamic_classes) or el.id in self.dynamic_ids


_COMPOUND = re.compile(
    r"""([a-zA-Z][\w-]*|\*)?((?:[.#][\w-]+|\[[^\[\]]*\]|:root)*)""", re.ASCII
)  # fmt: skip
_PART = re.compile(r"([.#])([\w-]+)|\[([^\[\]]*)\]|(:root)", re.ASCII)
_TEST = re.compile(
    r"""\s*([\w:-]+)\s*(?:([~|^$*]?=)\s*(?:"([^"]*)"|'([^']*)'|([^\s"']+)))?\s*[iIsS]?\s*"""
)


def _compound(text: str) -> Compound | None:
    m = _COMPOUND.fullmatch(text)
    if not m or not text:
        return None
    tag = m[1].lower() if m[1] else None
    classes: set[str] = set()
    ids: set[str] = set()
    attrs: list[tuple[str, str, str]] = []
    for kind, name, test, root in _PART.findall(m[2]):
        if root:
            tag = tag or "html"
        elif kind:
            (classes if kind == "." else ids).add(name)
        else:
            t = _TEST.fullmatch(test)
            if not t:
                return None
            attrs.append((t[1].lower(), t[2] or "", t[3] or t[4] or t[5] or ""))
    return Compound(tag, frozenset(classes), frozenset(ids), tuple(attrs))


def split(text: str, separators: str) -> list[str]:
    """``text`` split at any of ``separators`` outside brackets, parentheses and quotes, with the
    separators kept as items."""
    out, depth, quote, start = [], 0, "", 0
    for i, c in enumerate(text):
        if quote:
            quote = "" if c == quote else quote
        elif c in "\"'":
            quote = c
        elif c in "[(":
            depth += 1
        elif c in ")]":
            depth = max(depth - 1, 0)
        elif c in separators and depth == 0:
            out += [text[start:i], c]
            start = i + 1
    return [*out, text[start:]]


def parse_selector(text: str) -> Rule | None:
    """A complex selector, or ``None`` if it uses anything this module doesn't evaluate."""
    compounds: list[Compound] = []
    combinators: list[str] = []
    pending = ""
    for token in split(text.strip(), " \t\n\r\f>+~"):
        if token in ("+", "~"):
            return None
        if token == ">":
            pending = ">"
        elif not token.strip():
            pending = pending or " "
        else:
            compound = _compound(token)
            if compound is None or len(compounds) >= MAX_COMPOUNDS:
                return None
            if compounds:
                combinators.append(pending or " ")
            compounds.append(compound)
            pending = ""
    if not compounds or pending == ">":
        return None
    *left, subject = compounds
    return Rule(subject, tuple(zip(reversed(combinators), reversed(left), strict=True)))


def _blocks(css: str, nesting: int = 0) -> list[tuple[str, str]]:
    """Top-level ``(prelude, body)`` pairs; an at-rule's nested rules are flattened in."""
    out: list[tuple[str, str]] = []
    depth, start, prelude, begin = 0, 0, "", 0  # begin: where the next prelude starts
    for i, c in enumerate(css):
        if c == "{":
            if depth == 0:
                prelude, start = css[begin:i].strip(), i + 1
            depth += 1
        elif c == "}" and depth:
            depth -= 1
            if depth == 0:
                body = css[start:i]
                if prelude.startswith("@"):
                    if "{" in body and nesting < MAX_NESTING and not _PRINT.match(prelude):
                        out.extend(_blocks(body, nesting + 1))
                else:
                    out.append((prelude, body))
                begin = i + 1
        elif c == ";" and depth == 0:
            begin = i + 1
    return out


def parse_sheet(css: str, sheet: Sheet | None = None) -> Sheet:
    """Add the rules of a ``<style>`` block to ``sheet``."""
    sheet = sheet or Sheet()
    for prelude, body in _blocks(_strip_comments(css)):
        decls = _declarations(body)
        animated = any(k.startswith(("transition", "animation")) for k in decls)
        repaints = any(k in _APPEARANCE for k in decls)
        for selector in split(prelude, ",")[::2]:
            if animated or (repaints and _DYNAMIC_PSEUDO.search(selector)):
                names = re.findall(r"([.#])([\w-]+)", selector)
                sheet.dynamic_classes |= {n for kind, n in names if kind == "."}
                sheet.dynamic_ids |= {n for kind, n in names if kind == "#"}
            rule = parse_selector(selector)
            if rule is not None:
                sheet.add(rule, decls)
    return sheet


# --- values ------------------------------------------------------------------------------

_LENGTH = re.compile(r"^(-?[0-9]*\.?[0-9]+)(px|pt|em|rem|%|vw|vh|cm|mm|in)?$")


def to_px(value: str, parent_px: float = 16.0) -> float | None:
    """A CSS length in pixels (``em``/``%`` relative to ``parent_px``); ``None`` if unknown."""
    value = value.strip().lower()
    if value.startswith("calc(") and value.endswith(")"):
        value = value[5:-1].strip()  # a lone length; real arithmetic isn't evaluated
    m = _LENGTH.match(value)
    if not m:
        return None
    n, unit = float(m[1]), m[2] or "px"
    if m[2] is None and n != 0:
        return None  # unitless lengths are invalid CSS (except 0)
    factor = {
        "px": 1.0, "pt": 4 / 3, "em": parent_px, "rem": 16.0, "%": parent_px / 100,
        "vw": 12.8, "vh": 7.2, "cm": 96 / 2.54, "mm": 96 / 25.4, "in": 96.0,
    }[unit]  # fmt: skip
    return n * factor


def resolve(value: str, variables: dict[str, str]) -> str:
    """``value`` with each ``var(--x, fallback)`` replaced; an unknown one becomes empty."""
    for _ in range(20):
        start = value.rfind("var(")  # the innermost of nested ones, or the last
        if start < 0:
            break
        end = value.find(")", start)
        if end < 0:
            break
        name, _, fallback = value[start + 4 : end].partition(",")
        value = value[:start] + variables.get(name.strip(), fallback.strip()) + value[end + 1 :]
        if len(value) > MAX_VALUE:
            return ""
    return value


def _number(text: str, whole: float = 1.0) -> float:
    """A number, percentage (of ``whole``), angle in degrees or ``none``."""
    if text == "none":
        return 0.0
    for unit, factor in (("%", whole / 100), ("deg", 1.0), ("turn", 360.0)):
        if text.endswith(unit):
            return float(text[: -len(unit)]) * factor
    return float(text)


def _from_function(name: str, args: list[str]) -> tuple[float, float, float] | None:
    """``hsl()``, ``hwb()``, ``oklab()`` and ``oklch()`` as r, g, b in 0-255."""
    if name in ("hsl", "hwb"):
        hue, b, c = _number(args[0]), _number(args[1], 1.0), _number(args[2], 1.0)
        b, c = (x / 100 if not a.endswith("%") else x for x, a in ((b, args[1]), (c, args[2])))
        if name == "hsl":
            r, g, bl = colorsys.hls_to_rgb(hue / 360 % 1, min(max(c, 0), 1), min(max(b, 0), 1))
        else:
            total = max(b + c, 1.0)
            pure = colorsys.hls_to_rgb(hue / 360 % 1, 0.5, 1.0)
            r, g, bl = (x * (1 - (b + c) / total) + b / total for x in pure)
        return r * 255, g * 255, bl * 255
    if name in ("oklab", "oklch"):
        light, x, y = _number(args[0]), _number(args[1], 0.4), _number(args[2], 0.4)
        if name == "oklch":
            x, y = x * math.cos(math.radians(y)), x * math.sin(math.radians(y))
        lms = (
            (light + 0.3963377774 * x + 0.2158037573 * y) ** 3,
            (light - 0.1055613458 * x - 0.0638541728 * y) ** 3,
            (light - 0.0894841775 * x - 1.2914855480 * y) ** 3,
        )
        linear = [
            sum(k * v for k, v in zip(row, lms, strict=True))
            for row in (
                (4.0767416621, -3.3077115913, 0.2309699292),
                (-1.2684380046, 2.6097574011, -0.3413193965),
                (-0.0041960863, -0.7034186147, 1.7076147010),
            )
        ]
        srgb = [
            12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055
            for v in (min(max(v, 0.0), 1.0) for v in linear)
        ]
        return srgb[0] * 255, srgb[1] * 255, srgb[2] * 255
    return None


def parse_color(value: str) -> Color | None:
    v = value.strip().lower()
    if v == "transparent":
        return (0, 0, 0, 0.0)
    if v in NAMED:
        return (*NAMED[v], 1.0)
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) in (6, 8) and all(c in "0123456789abcdef" for c in h):
            alpha = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)
        return None
    m = re.match(r"rgba?\(([^)]*)\)", v)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m[1].strip()) if p]
        try:
            rgb = [float(p[:-1]) * 2.55 if p.endswith("%") else float(p) for p in parts[:3]]
            raw = parts[3] if len(parts) > 3 else "1"
            a = float(raw[:-1]) / 100 if raw.endswith("%") else float(raw)
        except ValueError:
            return None
        if len(rgb) == 3:
            return (rgb[0], rgb[1], rgb[2], a)
        return None
    m = re.match(r"(hsl|hwb|oklab|oklch)a?\(([^)]*)\)", v)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m[2].strip()) if p]
        try:
            color = _from_function(m[1], parts)
            alpha = _number(parts[3]) if len(parts) > 3 else 1.0
        except (ValueError, IndexError, OverflowError):
            return None
        return (*color, alpha) if color else None
    return None


def blend(top: Color, under: Color) -> Color:
    """``top`` over an opaque ``under``."""
    a = min(max(top[3], 0.0), 1.0)
    r, g, b = (t * a + u * (1 - a) for t, u in zip(top[:3], under[:3], strict=True))
    return (r, g, b, 1.0)


def _luminance(c: Color) -> float:
    def channel(v: float) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(c[0]) + 0.7152 * channel(c[1]) + 0.0722 * channel(c[2])


def contrast(a: Color, b: Color) -> float:
    """WCAG 2 contrast ratio, 1 (identical) to 21 (black on white)."""
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
