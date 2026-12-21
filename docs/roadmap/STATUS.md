# STATUS — Implemented vs Not

What PhantomText can actually do. Update whenever a capability lands. Plan: `V1-PLAN.md` (M0–M5).

**Legend:** ✅ implemented & tested · 🟡 partial · ☐ planned · ⊘ superseded

_Last updated: 2026-12-21 (M3c)._

The 0.1 API (`ContentObfuscator`, `ContentInjector`, `FileScanner`, `FileSanitizer`) still works from
`phantomtext.legacy` with a DeprecationWarning; it is removed in 1.1 (ADR-015). It is not tracked below.

## v1 capabilities
| Capability | Status | Where |
|-----------|:------:|-------|
| Threat taxonomy, 24 family IDs | ✅ | `docs/spec/TAXONOMY.md`, `core/families.py` (ADR-013, ADR-015) |
| `Finding` / `Report` schema, JSON, SARIF | ✅ | `core/report.py` (ADR-014) |
| Rust kernel (PyO3, abi3-py311) + wheels for 7 targets | ✅ | `rust/` — §3a stages 1–4; tables generated from Unicode 16 (`rust/tools/gen_tables.py`, `rust/data/ucd/`) |
| Text-level attack generators (16 techniques) | ✅ | `phantomtext.attacks` (M1a; `private_use` added in M2a) |
| Ground-truth corpus: 19 languages, 77 benign (9 HTML pages, 8 DOCX) + 942 positive | ✅ | `corpus/`, `phantomtext.corpus` (M1b, M3a–c) |
| Eval harness: P/R/F1 per family × format, baseline, CI gate | ✅ | `phantomtext.eval`, `corpus/baseline.json` (M1c) |
| `pt.scan(text)`: every `PT.INVIS.*` family | ✅ | `_scan.py` + kernel (M2a), with legitimate-use guards (M2b) |
| `PT.DECEIVE.*`: zalgo, styled, homoglyph, confusable, mixed script | ✅ | kernel stage 3–4 (M2b) |
| Payload decoding (severity booster, quoted in the message), bidi balance | ✅ | `rust/src/payload.rs`, `scan.rs` (M2) |
| Language acceptance (`languages=`), 83 CLDR locales | ✅ | kernel + `rust/data/cldr/` (M2c) |
| `Policy` (overrides, allowlist, `languages`, TOML discovery) and `sanitize` | ✅ | `policy.py`, `_scan.py`, kernel replacements (M2d, ADR-016) |
| CLI `phantomtext scan\|sanitize\|eval\|attack` | ☐ | M4 (`python -m phantomtext.eval` exists now) |
| `scan_file`: `.txt`/`.md`, `.html`/`.htm`, `.docx` (source or extracted-text offsets, element/part paths) | ✅ | `formats/` (M3a, M3c) |
| HTML document-level families (hidden nodes, zero font, fill, camouflage, off-page, metadata) + generators | ✅ | `formats/html.py`, `formats/css.py`, `attacks/html.py` (M3b) |
| HTML / DOCX sanitize | ☐ | M3 |
| `scan_file` for `.docx`: character-level + hidden runs, tiny font, camouflage, comments/deletions/properties; generators | ✅ | `formats/docx.py`, `attacks/docx.py` (M3c) |
| PDF loader + document-level generators | ☐ | M3d |
| Docs site | ☐ | M5 |
| Fully offline (no runtime network) | ✅ | ADR-004 |

## Corpus coverage
All character-level families and the six HTML document-level families have positives. No generator:
`PT.DECEIVE.MIXED_SCRIPT` (its positives are homoglyph/confusable output); `CMAP_GLYPH_REMAP`,
`OCR_TEXT_MISMATCH`, `OCCLUDED` arrive with DOCX/PDF.

## Current baseline
Two gates, both in CI, over text, HTML and DOCX samples:

| | P | R | positives | benign flagged |
|---|---|---|---|---|
| `corpus/baseline.json` (no languages) | 90.8% | 99.1% | 941/942 | 13/77 |
| `corpus/baseline-languages.json` (`languages=[sample.lang]`) | 98.3% | 97.0% | 937/942 | 4/77 |

Every HTML and DOCX document-level family: 100% recall. The benign flags with languages: `&nbsp;` (en
page), a narrow NBSP (de page), `en-shop`'s legitimately hidden UI, and the English DOCX's review comment
(Low) — all by design.

`sanitize` restores the exact source for 100% of format/private-use/styled/tag/selector attacks, ≥ 90% of
homoglyph/soft-hyphen/whitespace/stego, and reveals (doesn't delete) concealed and annotated text.
