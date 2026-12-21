# STATUS — Implemented vs Not

What PhantomText can actually do. Update whenever a capability lands. Plan: `V1-PLAN.md` (M0–M5).

**Legend:** ✅ implemented & tested · 🟡 partial · ☐ planned · ⊘ superseded

_Last updated: 2026-12-21 (M2a)._

The 0.1 API (`ContentObfuscator`, `ContentInjector`, `FileScanner`, `FileSanitizer`) still works from
`phantomtext.legacy` with a DeprecationWarning; it is removed in 1.1 (ADR-015). It is not tracked below.

## v1 capabilities
| Capability | Status | Where |
|-----------|:------:|-------|
| Threat taxonomy, 24 family IDs | ✅ | `docs/spec/TAXONOMY.md`, `core/families.py` (ADR-013, ADR-015) |
| `Finding` / `Report` schema, JSON, SARIF | ✅ | `core/report.py` (ADR-014) |
| Rust kernel (PyO3, abi3-py311) + wheels for 7 targets | ✅ | `rust/` — ASCII fast path + generated Unicode 16 class table (`rust/tools/gen_tables.py`) |
| Text-level attack generators (16 techniques) | ✅ | `phantomtext.attacks` (M1a; `private_use` added in M2a) |
| Ground-truth corpus: 19 languages, 60 benign + 600 positive | ✅ | `corpus/`, `phantomtext.corpus` (M1b) |
| Eval harness: P/R/F1 per family × format, baseline, CI gate | ✅ | `phantomtext.eval`, `corpus/baseline.json` (M1c) |
| `pt.scan(text)`: every `PT.INVIS.*` family, code point stage | ✅ | `_scan.py` + kernel (M2a) — no context guards yet |
| Sequence checks + `PT.DECEIVE.*` | ☐ | M2b |
| Language acceptance (`languages=`) | ☐ | M2c |
| `Policy`, `sanitize` | ☐ | M2d |
| CLI `phantomtext scan\|sanitize\|eval\|attack` | ☐ | M4 (`python -m phantomtext.eval` exists now) |
| HTML / DOCX / PDF loaders + document-level generators | ☐ | M3 |
| Docs site | ☐ | M5 |
| Fully offline (no runtime network) | ✅ | ADR-004 |

## Corpus coverage
23 of 24 family IDs have positives. No generator: `PT.DECEIVE.MIXED_SCRIPT` (its positives are
homoglyph/confusable output). `PT.DOC.*` positives arrive with M3.

## Current baseline
`corpus/baseline.json` grades `phantomtext:scan`: 100% recall on every `PT.INVIS.*` family, nothing yet on
`PT.DECEIVE.*` (M2b), 15/60 benign samples flagged (de, emoji, fa, fr, hi, ja, th — the legitimate uses M2b
and M2c guard). The category-only `phantomtext.eval:naive` reference flags 18/60.
