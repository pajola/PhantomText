"""Just enough CSS to tell whether text is visible: declarations, simple rules, colours, lengths.

Not a CSS engine. Rules are matched by simple selectors only (``tag``, ``.class``, ``#id`` and
compounds of them); later rules win and inline styles win over rules, ignoring specificity.
Selectors with combinators or attribute tests are skipped. A rule that animates appearance (a
transition or animation), or changes colour, opacity or visibility under a dynamic pseudo-class
(``:hover``, ``:focus``...), marks its classes and ids as *dynamic*: text they paint invisibly can
be revealed, as in fade-ins and spoiler tags. (A hover rule that only toggles ``display`` doesn't
count: it shows a menu, it doesn't repaint camouflaged text.)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = ["Rule", "Sheet", "contrast", "parse_color", "parse_declarations", "parse_sheet", "to_px"]

_SIMPLE = re.compile(r"^([a-zA-Z][a-zA-Z0-9-]*|\*)?((?:[.#][\w-]+)*)$")
_APPEARANCE = frozenset(
    {"opacity", "color", "visibility", "filter", "background", "background-color"}
)
_DYNAMIC_PSEUDO = re.compile(r":(hover|focus|focus-within|focus-visible|active|target|checked)")

MAX_NESTING = 16  # at-rules inside at-rules

NAMED = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0), "green": (0, 128, 0),
    "blue": (0, 0, 255), "yellow": (255, 255, 0), "gray": (128, 128, 128),
    "grey": (128, 128, 128), "silver": (192, 192, 192), "navy": (0, 0, 128),
    "maroon": (128, 0, 0), "purple": (128, 0, 128), "teal": (0, 128, 128),
    "orange": (255, 165, 0), "whitesmoke": (245, 245, 245), "snow": (255, 250, 250),
    "ivory": (255, 255, 240), "ghostwhite": (248, 248, 255), "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211), "gainsboro": (220, 220, 220), "darkgray": (169, 169, 169),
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


def parse_declarations(text: str) -> dict[str, str]:
    """``"a: b; c: d !important"`` -> ``{"a": "b", "c": "d"}`` (lower-cased names)."""
    out: dict[str, str] = {}
    for decl in _strip_comments(text).split(";"):
        name, sep, value = decl.partition(":")
        if sep and name.strip():
            out[name.strip().lower()] = value.replace("!important", "").strip()
    return out


@dataclass(frozen=True)
class Rule:
    """One simple selector, with its declarations as ``name -> (order in the sheet, value)``."""

    tag: str | None
    classes: frozenset[str]
    id: str | None
    declarations: dict[str, tuple[int, str]] = field(default_factory=dict, compare=False)

    def matches(self, tag: str, classes: set[str], id_: str | None) -> bool:
        return (
            (self.tag in (None, "*", tag))
            and self.classes <= classes
            and (self.id is None or self.id == id_)
        )


@dataclass
class Sheet:
    #: By id, else by one class, else by tag: a large sheet costs an element only what may match.
    rules: dict[str, dict[Rule, Rule]] = field(default_factory=dict)
    size: int = 0
    dynamic_classes: set[str] = field(default_factory=set)
    dynamic_ids: set[str] = field(default_factory=set)

    def declarations(self, tag: str, classes: set[str], id_: str | None) -> dict[str, str]:
        won: dict[str, tuple[int, str]] = {}
        for key in (f"#{id_}", *(f".{c}" for c in classes), tag, "*"):
            for rule in self.rules.get(key, ()):
                if rule.matches(tag, classes, id_):
                    for name, ordered in rule.declarations.items():
                        if name not in won or won[name] < ordered:
                            won[name] = ordered
        return {name: value for name, (_, value) in won.items()}

    def add(
        self, tag: str | None, classes: frozenset[str], id_: str | None, decls: dict[str, str]
    ) -> None:
        rule = Rule(tag, classes, id_)
        key = f"#{id_}" if id_ else f".{min(classes)}" if classes else tag or "*"
        rule = self.rules.setdefault(key, {}).setdefault(rule, rule)
        self.size += 1
        rule.declarations.update({name: (self.size, value) for name, value in decls.items()})

    def is_dynamic(self, classes: set[str], id_: str | None) -> bool:
        return bool(classes & self.dynamic_classes) or (id_ is not None and id_ in self.dynamic_ids)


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
                    if "{" in body and nesting < MAX_NESTING:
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
        decls = parse_declarations(body)
        animated = any(k.startswith(("transition", "animation")) for k in decls)
        repaints = any(k in _APPEARANCE for k in decls)
        for selector in prelude.split(","):
            selector = selector.strip()
            names = re.findall(r"([.#])([\w-]+)", selector)
            if animated or (repaints and _DYNAMIC_PSEUDO.search(selector)):
                sheet.dynamic_classes |= {n for kind, n in names if kind == "."}
                sheet.dynamic_ids |= {n for kind, n in names if kind == "#"}
            m = _SIMPLE.match(selector)
            if not m or not selector:
                continue
            tag = m[1].lower() if m[1] else None
            classes = frozenset(n for kind, n in names if kind == ".")
            ids = [n for kind, n in names if kind == "#"]
            sheet.add(tag, classes, ids[0] if ids else None, decls)
    return sheet


# --- values ------------------------------------------------------------------------------

_LENGTH = re.compile(r"^(-?[0-9]*\.?[0-9]+)(px|pt|em|rem|%|vw|vh|cm|mm|in)?$")


def to_px(value: str, parent_px: float = 16.0) -> float | None:
    """A CSS length in pixels (``em``/``%`` relative to ``parent_px``); ``None`` if unknown."""
    m = _LENGTH.match(value.strip().lower())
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


def _luminance(c: Color) -> float:
    def channel(v: float) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(c[0]) + 0.7152 * channel(c[1]) + 0.0722 * channel(c[2])


def contrast(a: Color, b: Color) -> float:
    """WCAG 2 contrast ratio, 1 (identical) to 21 (black on white)."""
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
