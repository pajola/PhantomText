"""``Policy``: what ``scan`` reports and what ``sanitize`` changes (ADR-016).

There are no presets: every family is reported unless a policy says otherwise. A policy narrows the
result with three precise tools:

- ``languages``: CLDR locales the text is in; their legitimate characters aren't flagged.
- ``families``: a family ID (or a ``PT.INVIS.*`` prefix) mapped to a severity or ``"off"``.
- ``allow``: code points never flagged, as ``"U+00A0"`` or ``"U+E000..U+F8FF"``.

The same fields live in ``[tool.phantomtext]`` (``pyproject.toml``) or at the top level of
``.phantomtext.toml``::

    languages = ["en", "it"]

    [families]
    "PT.INVIS.SOFT_HYPHEN" = "off"
    "PT.DECEIVE.*" = "high"

    [allow]
    characters = ["U+E000..U+F8FF"]

``scan`` never reads these files itself; :meth:`Policy.discover` does, and so does the CLI.
"""

from __future__ import annotations

import dataclasses
import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .core.families import ALL
from .core.report import Finding, Severity

__all__ = ["Policy"]

OFF = "off"
CONFIG_FILE = ".phantomtext.toml"
_LEVELS = {s.value.lower(): s for s in Severity}
_CODE_POINTS = re.compile(r"U\+([0-9A-Fa-f]{4,6})(?:\.\.U\+([0-9A-Fa-f]{4,6}))?")
_KEYS = frozenset({"languages", "families", "allow"})
_ALLOW_KEYS = frozenset({"characters"})


def _families_matching(key: str) -> set[str]:
    if key.endswith(".*"):
        return {f for f in ALL if f.startswith(key[:-1])}
    return {key} & ALL


def _parse_code_points(spec: str) -> tuple[int, int]:
    m = _CODE_POINTS.fullmatch(spec.strip())
    if not m:
        raise ValueError(f"allow: expected 'U+XXXX' or 'U+XXXX..U+YYYY', got {spec!r}")
    lo = int(m[1], 16)
    hi = int(m[2], 16) if m[2] else lo
    if not lo <= hi <= 0x10FFFF:
        raise ValueError(f"allow: bad range {spec!r}")
    return lo, hi


@dataclass(frozen=True)
class Policy:
    """What to report and sanitize. ``Policy()`` reports every family.

    >>> import phantomtext as pt
    >>> p = pt.Policy(families={"PT.INVIS.ZERO_WIDTH": "off"})
    >>> pt.scan("pay\\u200bload", policy=p).findings
    ()
    """

    languages: tuple[str, ...] | None = None
    families: Mapping[str, str] = field(default_factory=dict)
    allow: tuple[str, ...] = ()
    _ranges: tuple[tuple[int, int], ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if isinstance(self.languages, str) or isinstance(self.allow, str):
            raise TypeError("languages and allow take a list, not a str")
        if self.languages is not None:
            object.__setattr__(self, "languages", tuple(self.languages))
        families: dict[str, str] = {}
        for key, value in dict(self.families).items():
            if not _families_matching(key):
                raise ValueError(f"families: unknown family {key!r}")
            level = str(value).lower()
            if level != OFF and level not in _LEVELS:
                raise ValueError(
                    f"families: {key!r} must be one of off, {', '.join(_LEVELS)}; got {value!r}"
                )
            families[key] = level
        object.__setattr__(self, "families", families)
        object.__setattr__(self, "allow", tuple(self.allow))
        object.__setattr__(self, "_ranges", tuple(_parse_code_points(a) for a in self.allow))

    # --- applying -------------------------------------------------------------------

    def level(self, family: str) -> str | None:
        """The override for ``family``: ``"off"``, a severity name, or ``None``.

        An exact family ID beats a prefix; a longer prefix beats a shorter one.
        """
        if family in self.families:
            return self.families[family]
        prefixes = [k for k in self.families if k.endswith(".*") and family.startswith(k[:-1])]
        return self.families[max(prefixes, key=len)] if prefixes else None

    def apply(self, finding: Finding) -> Finding | None:
        """``finding`` with this policy's severity, or ``None`` when its family is off."""
        level = self.level(finding.id)
        if level is None:
            return finding
        if level == OFF:
            return None
        return dataclasses.replace(finding, severity=_LEVELS[level])

    @property
    def allow_ranges(self) -> tuple[tuple[int, int], ...]:
        """``allow`` as ``(first, last)`` code point pairs."""
        return self._ranges

    # --- config files ---------------------------------------------------------------

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], source: str = "policy") -> Policy:
        """Build from the config keys (``languages``, ``families``, ``[allow] characters``)."""
        unknown = set(data) - _KEYS
        if unknown:
            raise ValueError(
                f"{source}: unknown key(s) {sorted(unknown)}; expected {sorted(_KEYS)}"
            )
        allow = data.get("allow", {})
        if not isinstance(allow, Mapping) or set(allow) - _ALLOW_KEYS:
            raise ValueError(f"{source}: [allow] takes only 'characters'")
        languages = data.get("languages")
        families = data.get("families", {})
        if not isinstance(families, Mapping):
            raise ValueError(f"{source}: [families] must be a table")
        try:
            return cls(
                languages=languages,
                families=families,
                allow=tuple(allow.get("characters", ())),
            )
        except (TypeError, ValueError) as e:
            raise ValueError(f"{source}: {e}") from None

    @classmethod
    def from_toml(cls, path: str | Path) -> Policy:
        """Read ``.phantomtext.toml`` (top level) or ``pyproject.toml`` (``[tool.phantomtext]``)."""
        path = Path(path)
        data = tomllib.loads(path.read_text("utf-8"))
        if path.name == "pyproject.toml":
            data = data.get("tool", {}).get("phantomtext", {})
        return cls.from_mapping(data, str(path))

    @classmethod
    def discover(cls, start: str | Path = ".") -> Policy:
        """The policy for ``start``: the nearest ``.phantomtext.toml``, or ``pyproject.toml`` with
        a ``[tool.phantomtext]`` table, in ``start`` or a parent directory. ``Policy()`` if none."""
        here = Path(start).resolve()
        if here.is_file():
            here = here.parent
        for directory in (here, *here.parents):
            dedicated = directory / CONFIG_FILE
            if dedicated.is_file():
                return cls.from_toml(dedicated)
            pyproject = directory / "pyproject.toml"
            if pyproject.is_file() and "phantomtext" in tomllib.loads(
                pyproject.read_text("utf-8")
            ).get("tool", {}):
                return cls.from_toml(pyproject)
        return cls()


def resolve_languages(policy: Policy | None, languages: Iterable[str] | None) -> list[str] | None:
    """``languages`` if given, else the policy's."""
    if isinstance(languages, str):
        raise TypeError("languages must be a list of locale names, e.g. ['fr'], not a str")
    if languages is not None:
        return list(languages)
    if policy is not None and policy.languages is not None:
        return list(policy.languages)
    return None
