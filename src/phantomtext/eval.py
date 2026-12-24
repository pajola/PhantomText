"""Grade a detector against the ground-truth corpus (V1-PLAN M1c).

A detector is any callable ``text -> Iterable[Finding]`` (or ``-> Report``). For samples in
another format it is called as ``detector(source, format="html")``::

    python -m phantomtext.eval                       # print the table
    python -m phantomtext.eval --check               # CI: exit 1 if the baseline is stale
    python -m phantomtext.eval --update              # rewrite corpus/baseline.json
    python -m phantomtext.eval --detector pkg.mod:fn
    python -m phantomtext.eval --languages           # pass languages=[sample.lang]

Matching is span-overlap: a finding *hits* a label when their spans overlap and their families
match, where the families in :data:`RELATED` count as one (a homoglyph is also a confusable,
and is also mixed script). Every finding on a benign sample is a false positive, as is every
finding on a positive sample that hits no label: the source's own legitimate characters (a
Persian ZWNJ under a zero-width attack) must stay unflagged.

The baseline stores integer counts, not ratios, so ``--check`` compares exactly.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .attacks import Label
from .core.report import Finding, Provenance, Report, Severity, Span
from .corpus import DEFAULT_ROOT, Sample, load

EVAL_VERSION = 1
DEFAULT_DETECTOR = "phantomtext.formats:scan_source"
DEFAULT_BASELINE = DEFAULT_ROOT / "baseline.json"
LANGUAGES_BASELINE = DEFAULT_ROOT / "baseline-languages.json"

RELATED = frozenset({"PT.DECEIVE.HOMOGLYPH", "PT.DECEIVE.CONFUSABLE", "PT.DECEIVE.MIXED_SCRIPT"})

Detector = Callable[..., Iterable[Finding] | Report]  # (source: str | bytes, **kwargs)


def same_family(a: str, b: str) -> bool:
    return a == b or (a in RELATED and b in RELATED)


def overlaps(a: Span, b: Span) -> bool:
    """Half-open overlap; an empty span overlaps whatever contains its position."""
    if a.char_start == a.char_end:
        return b.char_start <= a.char_start < b.char_end
    if b.char_start == b.char_end:
        return a.char_start <= b.char_start < a.char_end
    return a.char_start < b.char_end and b.char_start < a.char_end


def _hits(f: Finding, lb: Label) -> bool:
    return same_family(f.id, lb.family) and overlaps(f.span, lb.span)


# --- scoring -------------------------------------------------------------------


@dataclass
class Counts:
    """``labels``/``found``: ground truth and how many were hit. ``findings``/``correct``: the same
    from the detector's side."""

    labels: int = 0
    found: int = 0
    findings: int = 0
    correct: int = 0

    @property
    def precision(self) -> float | None:
        return self.correct / self.findings if self.findings else None

    @property
    def recall(self) -> float | None:
        return self.found / self.labels if self.labels else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 2 * p * r / (p + r) if p + r else 0.0

    def add(self, other: Counts) -> None:
        self.labels += other.labels
        self.found += other.found
        self.findings += other.findings
        self.correct += other.correct

    def to_dict(self) -> dict[str, int]:
        return {k: getattr(self, k) for k in ("labels", "found", "findings", "correct")}


@dataclass
class Result:
    detector: str
    # format -> family -> counts
    families: dict[str, dict[str, Counts]] = field(default_factory=dict)
    positives: int = 0
    positives_detected: int = 0
    benign: Counter[str] = field(default_factory=Counter)  # lang -> samples
    benign_flagged: Counter[str] = field(default_factory=Counter)  # lang -> flagged samples

    def counts(self, fmt: str, family: str) -> Counts:
        return self.families.setdefault(fmt, {}).setdefault(family, Counts())

    @property
    def overall(self) -> Counts:
        total = Counts()
        for by_family in self.families.values():
            for c in by_family.values():
                total.add(c)
        return total

    def to_dict(self) -> dict[str, Any]:
        return {
            "eval_version": EVAL_VERSION,
            "detector": self.detector,
            "positives": {"samples": self.positives, "detected": self.positives_detected},
            "benign": {
                lang: {"samples": n, "flagged": self.benign_flagged[lang]}
                for lang, n in sorted(self.benign.items())
            },
            "families": {
                fmt: {fam: c.to_dict() for fam, c in sorted(by_family.items())}
                for fmt, by_family in sorted(self.families.items())
            },
        }


def _findings(detector: Detector, text: str) -> list[Finding]:
    out = detector(text)
    return list(out.findings if isinstance(out, Report) else out)


def evaluate(
    detector: Detector,
    samples: Iterable[Sample],
    name: str = "<detector>",
    languages: Callable[[Sample], list[str] | None] | None = None,
) -> Result:
    """Score ``detector``; with ``languages``, call it as ``detector(text, languages=...)``."""
    res = Result(name)
    for s in samples:
        kwargs: dict[str, Any] = {}
        if s.format != "text":
            kwargs["format"] = s.format
        if languages is not None:
            kwargs["languages"] = languages(s)
        out = detector(s.content, **kwargs)
        findings = list(out.findings if isinstance(out, Report) else out)
        for lb in s.labels:
            c = res.counts(s.format, lb.family)
            c.labels += 1
            c.found += any(_hits(f, lb) for f in findings)
        for f in findings:
            c = res.counts(s.format, f.id)
            c.findings += 1
            c.correct += any(_hits(f, lb) for lb in s.labels)
        if s.kind == "benign":
            res.benign[s.lang] += 1
            res.benign_flagged[s.lang] += bool(findings)
        else:
            res.positives += 1
            res.positives_detected += any(_hits(f, lb) for lb in s.labels for f in findings)
    return res


# --- baseline ------------------------------------------------------------------


def compare(baseline: dict[str, Any], current: dict[str, Any]) -> tuple[list[str], list[str]]:
    """``(regressions, improvements)`` as human-readable lines."""
    worse: list[str] = []
    better: list[str] = []

    def diff(what: str, old: int, new: int, higher_is_better: bool) -> None:
        if old != new:
            (better if (new > old) == higher_is_better else worse).append(f"{what}: {old} -> {new}")

    if baseline.get("detector") != current["detector"]:
        worse.append(f"detector: {baseline.get('detector')} -> {current['detector']}")
    bp, cp = baseline.get("positives", {}), current["positives"]
    diff("positive samples detected", bp.get("detected", 0), cp["detected"], True)
    for lang in sorted(set(baseline.get("benign", {})) | set(current["benign"])):
        old = baseline.get("benign", {}).get(lang, {}).get("flagged", 0)
        diff(
            f"benign/{lang} flagged", old, current["benign"].get(lang, {}).get("flagged", 0), False
        )
    empty = Counts().to_dict()
    for fmt in sorted(set(baseline.get("families", {})) | set(current["families"])):
        bf, cf = baseline.get("families", {}).get(fmt, {}), current["families"].get(fmt, {})
        for fam in sorted(set(bf) | set(cf)):
            o, n = bf.get(fam, empty), cf.get(fam, empty)
            diff(f"{fmt} {fam} labels found", o["found"], n["found"], True)
            diff(
                f"{fmt} {fam} false positives",
                o["findings"] - o["correct"],
                n["findings"] - n["correct"],
                False,
            )
    return worse, better


# --- report --------------------------------------------------------------------


def _pct(x: float | None) -> str:
    return "    -" if x is None else f"{x * 100:5.1f}"


def render(res: Result) -> str:
    lines = [f"detector: {res.detector}", ""]
    header = (
        f"{'family':<34} {'labels':>6} {'hits':>5} {'finds':>6} {'FP':>5}  "
        f"{'P%':>5} {'R%':>5} {'F1%':>5}"
    )
    for fmt, by_family in sorted(res.families.items()):
        lines += [f"[{fmt}]", header]
        for fam, c in sorted(by_family.items()):
            fp = c.findings - c.correct
            lines.append(
                f"{fam:<34} {c.labels:>6} {c.found:>5} {c.findings:>6} {fp:>5}  "
                f"{_pct(c.precision)} {_pct(c.recall)} {_pct(c.f1)}"
            )
        lines.append("")
    o = res.overall
    lines.append(
        f"overall: P {_pct(o.precision).strip()}%  R {_pct(o.recall).strip()}%  "
        f"F1 {_pct(o.f1).strip()}%"
    )
    lines.append(f"positive samples detected: {res.positives_detected}/{res.positives}")
    flagged = sum(res.benign_flagged.values())
    lines.append(f"benign samples flagged:    {flagged}/{sum(res.benign.values())}")
    noisy = [
        f"{lang} {n}/{res.benign[lang]}" for lang, n in sorted(res.benign_flagged.items()) if n
    ]
    if noisy:
        lines.append(f"  by language: {', '.join(noisy)}")
    return "\n".join(lines)


# --- reference detector --------------------------------------------------------

_ZERO_WIDTH = frozenset("\u200b\u200c\u200d\u2060\ufeff")
_BIDI = frozenset(
    chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A), 0x200E, 0x200F, 0x061C)
)
_INTERLINEAR = frozenset("\u2028\u2029\ufff9\ufffa\ufffb")


def _naive_family(c: str) -> str | None:
    cp, cat = ord(c), unicodedata.category(c)
    if c in "\t\n\r":
        return None
    if 0xE0000 <= cp <= 0xE007F:
        return "PT.INVIS.TAG_CHARS"
    if 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF or cp in (*range(0x180B, 0x180E), 0x180F):
        return "PT.INVIS.VARIATION_SELECTOR"
    if c in _ZERO_WIDTH:
        return "PT.INVIS.ZERO_WIDTH"
    if c in _BIDI:
        return "PT.INVIS.BIDI_CONTROL"
    if c in _INTERLINEAR:
        return "PT.INVIS.INTERLINEAR_SEPARATOR"
    if c == "\u00ad":
        return "PT.INVIS.SOFT_HYPHEN"
    if (cat == "Zs" and c != " ") or cp in (0x180E, 0x2800):
        return "PT.INVIS.WHITESPACE"
    if cat == "Cc":
        return "PT.INVIS.CONTROL_CHAR"
    if cat in ("Co", "Cn"):
        return "PT.INVIS.PRIVATE_USE"
    if cat == "Cf" or cp in (0x17B4, 0x17B5, 0x1D159):
        return "PT.INVIS.FORMAT_CHAR"
    return None


def naive(text: str) -> list[Finding]:
    """Flag every invisible code point by category alone, with no context.

    The floor :func:`phantomtext.scan` must beat: high recall on ``PT.INVIS.*``, nothing for
    ``PT.DECEIVE.*``, and a false positive on every legitimate ZWNJ, NBSP and emoji ZWJ.
    """
    findings: list[Finding] = []
    start, family = 0, None
    for i, c in enumerate([*text, ""]):
        fam = _naive_family(c) if c else None
        if fam != family:
            if family is not None:
                findings.append(
                    Finding(
                        id=family,
                        severity=Severity.MEDIUM,
                        confidence=1.0,
                        span=Span(start, i),
                        message=f"{family} by code point category",
                        provenance=Provenance("string"),
                    )
                )
            start, family = i, fam
    return findings


# --- CLI -----------------------------------------------------------------------


def sample_languages() -> Callable[[Sample], list[str] | None]:
    """``[sample.lang]`` when it names a vendored locale; ``None`` for emoji, code, mixed."""
    from ._core import locales

    known = set(locales())
    return lambda s: [s.lang] if s.lang in known else None


def load_detector(spec: str) -> Detector:
    module, _, attr = spec.partition(":")
    if not attr:
        raise ValueError(f"detector must be 'module:function', got {spec!r}")
    fn: Detector = getattr(importlib.import_module(module), attr)
    return fn


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m phantomtext.eval", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--detector", default=DEFAULT_DETECTOR, help="module:function")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_ROOT / "manifest.jsonl")
    parser.add_argument("--baseline", type=Path, help=f"default: {DEFAULT_BASELINE}")
    parser.add_argument(
        "--languages",
        action="store_true",
        help=f"pass each sample's language (default baseline: {LANGUAGES_BASELINE})",
    )
    parser.add_argument("--json", action="store_true", help="print raw counts as JSON")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 unless the baseline matches")
    mode.add_argument("--update", action="store_true", help="rewrite the baseline")
    args = parser.parse_args(argv)

    if args.baseline is None:
        args.baseline = LANGUAGES_BASELINE if args.languages else DEFAULT_BASELINE
    name = args.detector + (" --languages" if args.languages else "")
    langs = sample_languages() if args.languages else None
    res = evaluate(load_detector(args.detector), load(args.manifest), name, langs)
    current = res.to_dict()
    print(json.dumps(current, indent=2) if args.json else render(res))

    if args.update:
        args.baseline.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {args.baseline}")
    elif args.check:
        if not args.baseline.exists():
            print(f"\n{args.baseline} missing; run with --update", file=sys.stderr)
            return 1
        worse, better = compare(json.loads(args.baseline.read_text("utf-8")), current)
        for line in worse:
            print(f"REGRESSION  {line}", file=sys.stderr)
        for line in better:
            print(f"improved    {line}", file=sys.stderr)
        if worse or better:
            print(f"\n{args.baseline} is stale; if intended, run with --update", file=sys.stderr)
            return 1
        print(f"\nmatches {args.baseline}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
