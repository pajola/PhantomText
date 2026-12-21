# ADR-017 — Batch scanning and the command line (M4 gate)

- **Status:** Accepted (2026-12-21)
- **Deciders:** Luca (maintainer), assistant
- **Plan:** `docs/roadmap/V1-PLAN.md` §6 (M4), ADR-015 (names), ADR-014 (report schema), ADR-016 (policy)

## Context

M4 makes PhantomText usable without writing Python: `phantomtext scan|sanitize|eval|attack`, JSON and
SARIF output, exit codes for CI. Four things in it end up in users' scripts and pipelines, so they are
one-way doors.

## Q1 — Which file a report is for (`scan_paths`, and every multi-file output)

ADR-015 fixed `scan_paths(paths, jobs=8) -> Iterator[Report]`, but a `Report` doesn't say which file it
belongs to.

| Option | Meaning |
|---|---|
| **A (rec.)** | Add an optional `source: str \| None` to `Report` (schema `1.0` → `1.1`, additive: old readers ignore it, old reports load with `None`). `scan_file`/`scan_paths` fill it with the path; `scan(text)` leaves it `None`. SARIF puts it in `artifactLocation.uri`. |
| B | `scan_paths` yields `(path, Report)` pairs; `Report` unchanged. JSON/SARIF writers carry the path separately. |
| C | Keep `Iterator[Report]` in input order; callers zip it with their paths. |

A is the only one where a saved report still says what it describes. **Reverse:** removing a schema
field after 1.0 is breaking; adding it is not.

## Q2 — Exit codes and the default `--fail-on`

| Option | Meaning |
|---|---|
| **A (rec.)** | `0` nothing reported at or above `--fail-on`; `1` something was; `2` usage error or a file that couldn't be read. Default `--fail-on low`: **any finding fails**, consistent with "report everything" (ADR-016); pipelines that only want the serious ones pass `--fail-on medium`. |
| B | Same codes, default `--fail-on high`. |
| C | Same codes, default `--fail-on medium`. |

**Reverse:** changing the default after 1.0 silently turns red pipelines green or the other way round.

## Q3 — Machine-readable output

| Option | Meaning |
|---|---|
| **A (rec.)** | `--format text` (default; human, invisible characters shown as `⟨ZWSP⟩`, `⟨U+E0041⟩`), `--format json` (one JSON document: `{"schema_version", "reports": [Report, …]}`), `--format sarif` (one SARIF 2.1.0 log, one run, a result per finding with its file). |
| B | As A, but `json` is JSON Lines: one `Report` per line, streamed as files finish. |
| C | Offer both `json` and `jsonl`. |

One document is what most consumers (`jq`, CI uploaders) expect; JSON Lines streams better for huge
batches and can be added later as `jsonl` without breaking A. **Reverse:** the `json` shape is frozen at 1.0.

## Q4 — Commands and flags

| Option | Meaning |
|---|---|
| **A (rec.)** | `phantomtext scan [PATH…\|-]` — files, directories (recursive; skips hidden directories and `.git`, `node_modules`, `.venv`, `__pycache__`), or stdin as text. `phantomtext sanitize SRC (-o DST \| --in-place)` — never overwrites without `--in-place`. Shared flags: `--format`, `--fail-on`, `--languages en,it`, `--config FILE` / `--no-config` (otherwise `Policy.discover` from the first path), `--jobs N`. Plus `phantomtext eval` and `phantomtext attack TECHNIQUE`. |
| B | As A, but `sanitize` overwrites in place by default and `--dry-run` previews. |
| C | As A, but directories are only scanned with `-r/--recursive`. |

**Reverse:** command and flag names are frozen at 1.0; new flags are free.

## Decision (2026-12-21)

All four as recommended:

1. `Report.source: str | None` (schema 1.1, additive); `scan_file`/`scan_paths` set it.
2. Exit codes `0`/`1`/`2`; `--fail-on low` by default (any finding fails).
3. `--format text|json|sarif`; `json` is one document `{"schema_version", "reports": [...]}`.
4. `phantomtext scan [PATH…|-]` (recursive, vendor/hidden directories skipped), `phantomtext sanitize SRC
   (-o DST | --in-place)`, `eval`, `attack`; flags `--format`, `--fail-on`, `--languages`,
   `--config`/`--no-config`, `--jobs`.

## Consequences

- ADR-014's schema gains one optional field; `SCHEMA_VERSION` becomes `"1.1"`.
- `scan_paths` keeps ADR-015's signature and is now useful on its own.
- The CLI is a `[project.scripts]` entry point over the public API — no logic of its own.
