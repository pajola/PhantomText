# STATUS — Implemented vs Not

What PhantomText can actually do. Update whenever a capability lands. Plan: `V1-PLAN.md` (M0–M5).

**Legend:** ✅ implemented & tested · 🟡 partial · ☐ planned · ⊘ superseded

_Last updated: 2026-12-21 (M1c)._

The 0.1 API (`ContentObfuscator`, `ContentInjector`, `FileScanner`, `FileSanitizer`) still works from
`phantomtext.legacy` with a DeprecationWarning; it is removed in 1.1 (ADR-015). It is not tracked below.

## v1 capabilities
| Capability | Status | Where |
|-----------|:------:|-------|
| Threat taxonomy, 24 family IDs | ✅ | `docs/spec/TAXONOMY.md`, `core/families.py` (ADR-013, ADR-015) |
| `Finding` / `Report` schema, JSON, SARIF | ✅ | `core/report.py` (ADR-014) |
| Rust kernel (PyO3, abi3-py311) + wheels for 7 targets | 🟡 | `rust/` — skeleton only (`is_plain_ascii`); detection lands in M2 |
| Text-level attack generators (15 techniques) | ✅ | `phantomtext.attacks` (M1a) |
| Ground-truth corpus: 19 languages, 60 benign + 559 positive | ✅ | `corpus/`, `phantomtext.corpus` (M1b) |
| Eval harness: P/R/F1 per family × format, baseline, CI gate | ✅ | `phantomtext.eval`, `corpus/baseline.json` (M1c) |
| Plaintext detector + language acceptance | ☐ | M2 |
| Public API `scan` / `sanitize` / `Policy` | ☐ | M2–M3 |
| CLI `phantomtext scan\|sanitize\|eval\|attack` | ☐ | M4 (`python -m phantomtext.eval` exists now) |
| HTML / DOCX / PDF loaders + document-level generators | ☐ | M3 |
| Docs site | ☐ | M5 |
| Fully offline (no runtime network) | ✅ | ADR-004 |

## Corpus coverage
22 of 24 family IDs have positives. No generator: `PT.INVIS.PRIVATE_USE`, `PT.DECEIVE.MIXED_SCRIPT`
(its positives are homoglyph/confusable output). `PT.DOC.*` positives arrive with M3.

## Current baseline
`corpus/baseline.json` grades `phantomtext.eval:naive`, a category-only reference detector: 100% recall on
every `PT.INVIS.*` family, nothing on `PT.DECEIVE.*`, 18/60 benign samples flagged. The M2 detector
replaces it as the default and must beat it.
