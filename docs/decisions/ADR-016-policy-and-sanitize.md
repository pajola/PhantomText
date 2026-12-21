# ADR-016 — Policy, config file, and sanitize semantics (M2d gate)

- **Status:** Accepted (2026-12-21)
- **Deciders:** Luca (maintainer), assistant
- **Plan:** `docs/roadmap/V1-PLAN.md` §6 (M2d), ADR-015 (API names)

## Context

ADR-015 fixed the names `Policy`, `scan(text, policy=...)`, `sanitize(text, policy=...) -> str`. What a
policy *contains*, how users write it down, and what `sanitize` does are still open. All three end up in
users' repos and CI, so they are one-way doors. Four questions, each with a recommendation.

Today `scan()` reports every finding, each with a default severity (TAXONOMY): Critical (bidi overrides,
tags), High (zero-width, interlinear, control, homoglyph, styled), Medium (whitespace, soft hyphen,
selectors, zalgo, confusable, mixed script), Low (format chars, private use, bidi marks).

## Q1 — Presets, and what `scan()` reports by default

| Option | Meaning |
|---|---|
| A | Presets as severity floors (`strict` ≥ Low, `balanced` ≥ Medium, `permissive` ≥ High), default `balanced`. |
| B | Presets as family on/off sets. |
| **Chosen: no presets** | `scan()` always runs and reports **every family**. Noise is controlled only by the precise tools: `languages` (legitimate uses per language), per-family `off`, and the character allowlist (Q3). |

Tiers make sense when a stronger scan costs more. Here it doesn't: the kernel checks every family in the
same single pass, and dropping findings afterwards is free, so a weaker default would only trade security
for nothing. Severity stays on every finding for CI gating (`--fail-on`).
**Reverse:** adding presets later is additive (a `preset=` key); removing families from the default
after 1.0 would not be.

## Q2 — Config file and discovery

| Option | Meaning |
|---|---|
| **A (rec.)** | `[tool.phantomtext]` in `pyproject.toml`, or the same keys at the top level of `.phantomtext.toml`. Read with stdlib `tomllib` (no dependency). Found by walking up from the scanned path; `.phantomtext.toml` wins over `pyproject.toml`. **Only the CLI and `Policy.discover(path)` read files; `pt.scan()` never does** — a library call stays a pure function of its arguments. |
| B | As A, but `pt.scan()` also auto-discovers config from the working directory. |
| C | `.phantomtext.toml` only. |

B makes results depend on where the process happens to run, which is hard to debug and breaks ADR-002's
string-first purity. **Reverse:** file names and keys are frozen in users' repos at 1.0.

## Q3 — How overrides and allowlists are written

```toml
[tool.phantomtext]
languages = ["en", "it"]

[tool.phantomtext.families]          # family ID (or "PT.INVIS.*") -> severity or "off"
"PT.INVIS.SOFT_HYPHEN" = "off"
"PT.DECEIVE.ZALGO" = "high"

[tool.phantomtext.allow]
characters = ["U+00A0", "U+E000..U+F8FF"]   # never flagged, by any family
```

| Option | Meaning |
|---|---|
| **A (rec.)** | Exactly the above: per-family severity or `off` (prefix wildcards `PT.INVIS.*` allowed), and a character allowlist of `U+XXXX` / `U+XXXX..U+YYYY`. Script acceptance stays with `languages`. The same fields exist on `Policy(...)` in Python. |
| B | A, plus `allow.scripts = ["Cyrillic"]` separate from `languages`. |
| C | A, but characters written literally (`" "`) instead of `U+` notation. |

A keeps one way to accept a script (`languages`, which already knows what each language legitimately
uses). `U+` notation is visible in a diff; literal invisible characters are not. B or `allow.strings` can be
added later without breaking anyone. **Reverse:** key names are frozen at 1.0; additions are free.

## Q4 — What `sanitize` does

| Option | Meaning |
|---|---|
| **A (rec.)** | Acts only on what the policy reports (so legitimate uses survive), per family: **remove** invisible characters (zero-width, bidi, tags, selectors, format, control incl. whole ANSI sequences, interlinear, private use); **replace** look-alikes with what they imitate (exotic spaces → ASCII space, homoglyph/confusable → the look-alike from the table, styled → NFKC, soft hyphen → removed, zalgo → drop the uncomposable marks). Returns `str`. |
| B | Remove only; look-alike letters are reported but left in place. |
| C | Replace every flagged character with U+FFFD (keeps length and offsets). |

A gives text a reader and a model read the same way, which is the point. C can come later as
`sanitize(..., mode="mark")` without breaking A. Properties tested with Hypothesis (V1-PLAN M2d): idempotent,
`sanitize(benign) == benign` under its languages, `scan(sanitize(x))` clean under the same policy.
**Reverse:** output text changes are breaking for anyone who stored sanitized text.

## Decision (2026-12-21)

Q1: no presets, every family reported by default. Q2, Q3, Q4: option A.

## Consequences

- `Policy(languages=None, families={}, allow=())`, `Policy.discover(path)`, and `scan`/`sanitize` taking
  `policy=` (a `Policy`). No new dependencies (`tomllib` is stdlib).
- `scan()`'s output doesn't change from today; eval baselines stay as they are.
- Document-level families (M3) join the default "everything" when their loaders land.
