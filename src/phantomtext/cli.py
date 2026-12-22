"""The ``phantomtext`` command (ADR-017): ``scan``, ``sanitize``, ``eval``, ``attack``.

A thin layer over the public API: every decision is made by :func:`phantomtext.scan_file` and
friends; this module only reads arguments, picks a policy, and prints.

Exit codes: ``0`` nothing reported at or above ``--fail-on`` (default ``low``: any finding), ``1``
something was, ``2`` a usage error or a file that couldn't be read.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, TextIO

from . import __version__, attacks
from ._scan import scan
from .core.report import Report, Severity, sarif_log
from .corpus import is_hidden
from .formats import BINARY, FORMATS, files, read_text, sanitize_file, scan_file
from .policy import Policy

__all__ = ["main", "reveal"]

ORDER = [Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]
LEVELS = {s.value.lower(): s for s in ORDER}
NAMES = {
    0x200B: "ZWSP", 0x200C: "ZWNJ", 0x200D: "ZWJ", 0x2060: "WJ", 0xFEFF: "BOM",
    0x200E: "LRM", 0x200F: "RLM", 0x061C: "ALM", 0x202A: "LRE", 0x202B: "RLE", 0x202C: "PDF",
    0x202D: "LRO", 0x202E: "RLO", 0x2066: "LRI", 0x2067: "RLI", 0x2068: "FSI", 0x2069: "PDI",
    0x00A0: "NBSP", 0x202F: "NNBSP", 0x00AD: "SHY", 0x2028: "LS", 0x2029: "PS",
    0x1B: "ESC", 0x08: "BS", 0x00: "NUL",
}  # fmt: skip


def reveal(text: str) -> str:
    """``text`` with every invisible character spelled out: ``pay⟨ZWSP⟩load``, ``⟨U+E0041⟩``."""
    return "".join(
        f"⟨{NAMES.get(ord(c), f'U+{ord(c):04X}')}⟩" if is_hidden(c) or ord(c) in NAMES else c
        for c in text
    )


# --- policy --------------------------------------------------------------------------------


def _policy(args: argparse.Namespace, first: str | None) -> Policy:
    if args.config:
        return Policy.from_toml(args.config)
    if args.no_config:
        return Policy()
    start = Path(first) if first and first != "-" else Path.cwd()
    return Policy.discover(start)


def _languages(args: argparse.Namespace) -> list[str] | None:
    return [x.strip() for x in args.languages.split(",") if x.strip()] if args.languages else None


# --- scanning --------------------------------------------------------------------------------


def _unsupported(root: Path, found: Sequence[Path]) -> int:
    return sum(1 for _ in files([root], every=True)) - len(found)


def _scan_all(
    paths: Sequence[str], policy: Policy, languages: list[str] | None, jobs: int, err: TextIO,
    stdin: dict[str, str],
) -> tuple[list[Report], int]:  # fmt: skip
    """Reports in path order, and how many files couldn't be scanned (each said on ``err``).
    Text read from stdin is kept in ``stdin["-"]`` for the renderer."""
    targets: list[Path | str] = []
    for p in paths:
        if p == "-":
            targets.append("-")
        elif not Path(p).exists():
            print(f"phantomtext: {p}: no such file or directory", file=err)
            targets.append(Path(p))
        else:
            found = list(files([p]))
            targets.extend(found)
            if Path(p).is_dir() and (skipped := _unsupported(Path(p), found)):
                word = "file" if skipped == 1 else "files"
                print(
                    f"phantomtext: {p}: {skipped} {word} of unsupported types not scanned", file=err
                )

    def one(target: Path | str) -> Report | Exception:
        try:
            if target == "-":
                stdin["-"] = sys.stdin.read()
                return replace(scan(stdin["-"], policy=policy, languages=languages), source="-")
            return scan_file(target, policy=policy, languages=languages)
        except (OSError, ValueError) as e:
            return e
        except Exception as e:  # a bug on one file must not hide the findings in the others
            return RuntimeError(f"internal error: {type(e).__name__}: {e}")

    reports, errors = [], 0
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        for target, result in zip(targets, pool.map(one, targets), strict=True):
            if isinstance(result, Exception):
                errors += 1
                if not (isinstance(result, FileNotFoundError) and not Path(target).exists()):
                    print(f"phantomtext: {target}: {result}", file=err)
            else:
                reports.append(result)
    return reports, errors


def _location(report: Report, f: Any, sources: dict[str, str]) -> tuple[str, str | None]:
    """``(path:line:col, revealed line)`` for text and HTML; the part or page otherwise."""
    path = report.source or "<text>"
    prov = f.provenance
    text = sources.get(path)
    if text is not None and prov.source_kind in ("string", "html"):
        start = f.span.char_start
        line = text.count("\n", 0, start) + 1
        line_start = text.rfind("\n", 0, start) + 1
        line_end = text.find("\n", start)
        line_end = len(text) if line_end < 0 else line_end
        col = start - line_start + 1
        a, b = max(line_start, start - 40), min(line_end, f.span.char_end + 40)
        snippet = (
            ("…" if a > line_start else "") + reveal(text[a:b]) + ("…" if b < line_end else "")
        )
        return f"{path}:{line}:{col}", snippet
    where = f"page {prov.page}" if prov.page else (prov.node or prov.source_kind)
    if prov.run is not None:
        where += f", paragraph {prov.run + 1}"
    return f"{path} ({where})", None


def _print_text(reports: list[Report], out: TextIO, sources: dict[str, str]) -> None:
    for r in reports:
        if (
            r.source
            and r.source != "-"
            and FORMATS.get(Path(r.source).suffix.lower()) not in BINARY
        ):
            try:
                sources[r.source] = read_text(Path(r.source))
            except OSError:
                pass
    counts = dict.fromkeys(ORDER, 0)
    for r in reports:
        for f in r.findings:
            counts[f.severity] += 1
            where, snippet = _location(r, f, sources)
            print(f"{where}: {f.id} [{f.severity.value}] {reveal(f.message)}", file=out)
            if snippet is not None:
                print(f"    | {snippet}", file=out)
    total = sum(counts.values())
    n = len(reports)
    files_word = "file" if n == 1 else "files"
    if total:
        parts = ", ".join(f"{counts[s]} {s.value.lower()}" for s in reversed(ORDER) if counts[s])
        print(
            f"{total} finding{'s' if total != 1 else ''} ({parts}) in {n} {files_word}.", file=out
        )
    else:
        print(f"No findings in {n} {files_word}.", file=out)


def _emit(
    reports: list[Report], fmt: str, out: TextIO, sources: dict[str, str] | None = None
) -> None:
    if fmt == "json":
        doc = {"schema_version": Report().schema_version, "reports": [r.to_dict() for r in reports]}
        json.dump(doc, out, ensure_ascii=True, indent=2)
        out.write("\n")
    elif fmt == "sarif":
        json.dump(sarif_log(reports), out, ensure_ascii=True, indent=2)
        out.write("\n")
    else:
        _print_text(reports, out, dict(sources or {}))


def _failed(reports: list[Report], fail_on: str) -> bool:
    floor = ORDER.index(LEVELS[fail_on])
    return any(ORDER.index(f.severity) >= floor for r in reports for f in r.findings)


def cmd_scan(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    paths = args.paths or ["-"]
    policy = _policy(args, paths[0])
    stdin: dict[str, str] = {}
    reports, errors = _scan_all(paths, policy, _languages(args), args.jobs, err, stdin)
    _emit(reports, args.format, out, stdin)
    if errors:
        return 2
    return 1 if _failed(reports, args.fail_on) else 0


def cmd_sanitize(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    dst = args.src if args.in_place else args.output
    policy = _policy(args, args.src)
    try:
        report = sanitize_file(args.src, dst, policy=policy, languages=_languages(args))
    except (OSError, ValueError) as e:
        print(f"phantomtext: {args.src}: {e}", file=err)
        return 2
    if args.format == "text":
        n = len(report.findings)
        print(f"{args.src} -> {dst}: {n} finding{'s' if n != 1 else ''} undone.", file=out)
    else:
        _emit([report], args.format, out)
    return 0


def cmd_attack(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if args.technique not in attacks.TECHNIQUES:
        print(
            f"phantomtext: unknown technique {args.technique!r}; one of {sorted(attacks.TECHNIQUES)}",
            file=err,
        )
        return 2
    text = args.text if args.text is not None else sys.stdin.read()
    call: list[Any] = [text]
    if args.technique in attacks.PAYLOAD:
        if args.payload is None:
            print(f"phantomtext: {args.technique} needs --payload", file=err)
            return 2
        binary = args.technique in ("zero_width_stego", "variation_selector_smuggle")
        call.append(args.payload.encode() if binary else args.payload)
    try:
        result = attacks.TECHNIQUES[args.technique](*call, seed=args.seed)
    except ValueError as e:
        print(f"phantomtext: {e}", file=err)
        return 2
    if args.json:
        json.dump(result.to_dict(), out, ensure_ascii=True, indent=2)
        out.write("\n")
    else:
        out.write(result.text)
    return 0


def cmd_eval(argv: Sequence[str]) -> int:
    from . import eval as evaluation

    return evaluation.main(list(argv))


# --- arguments -------------------------------------------------------------------------------


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--format", choices=["text", "json", "sarif"], default="text")
    p.add_argument("--languages", metavar="LANGS", help="CLDR locales the text is in, e.g. en,it")
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--config", metavar="FILE", help=".phantomtext.toml or pyproject.toml to use"
    )
    group.add_argument("--no-config", action="store_true", help="ignore configuration files")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="phantomtext",
        description="Find invisible and deceiving content in text and documents.",
    )
    root.add_argument("--version", action="version", version=f"phantomtext {__version__}")
    sub = root.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser("scan", help="report hidden and deceptive content")
    scan_p.add_argument(
        "paths", nargs="*", metavar="PATH", help="files, directories, or - for stdin"
    )
    _common(scan_p)
    scan_p.add_argument(
        "--fail-on",
        choices=list(LEVELS),
        default="low",
        help="lowest severity that fails (default: low)",
    )
    scan_p.add_argument("--jobs", type=int, default=8)
    scan_p.set_defaults(run=cmd_scan)

    san = sub.add_parser("sanitize", help="write a copy with what scan reports undone")
    san.add_argument("src", metavar="SRC")
    where = san.add_mutually_exclusive_group(required=True)
    where.add_argument("-o", "--output", metavar="DST")
    where.add_argument("--in-place", action="store_true")
    _common(san)
    san.set_defaults(run=cmd_sanitize)

    # `eval` hands its arguments to phantomtext.eval (see main); listed here for --help.
    sub.add_parser("eval", help="grade a detector against the corpus (phantomtext eval --help)")

    att = sub.add_parser("attack", help="apply an attack technique to text (stdin or --text)")
    att.add_argument("technique", metavar="TECHNIQUE", help=", ".join(sorted(attacks.TECHNIQUES)))
    att.add_argument("--text")
    att.add_argument("--payload")
    att.add_argument("--seed", type=int, default=0)
    att.add_argument("--json", action="store_true", help="print the result with its labels")
    att.set_defaults(run=cmd_attack)
    return root


def main(
    argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["eval"]:
        return cmd_eval(argv[1:])
    args = parser().parse_args(argv)
    out, err = out or sys.stdout, err or sys.stderr
    try:
        return int(args.run(args, out, err))
    except ValueError as e:  # a bad config file or option value
        print(f"phantomtext: {e}", file=err)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
