# STATUS — Implemented vs Not

What PhantomText can actually do. Update whenever a capability lands. Plan: `V1-PLAN.md` (M0–M5).

**Legend:** ✅ implemented & tested · 🟡 partial · ☐ planned · ⊘ superseded

_Last updated: 2026-12-22 (hardening 2)._

The 0.1 API (`ContentObfuscator`, `ContentInjector`, `FileScanner`, `FileSanitizer`, `phantomtext.legacy`) was
removed in 1.0 (ADR-018); `phantomtext==0.1.1` keeps it.

## v1 capabilities
| Capability | Status | Where |
|-----------|:------:|-------|
| Threat taxonomy, 24 family IDs | ✅ | `docs/spec/TAXONOMY.md`, `core/families.py` (ADR-013, ADR-015) |
| `Finding` / `Report` schema, JSON, SARIF | ✅ | `core/report.py` (ADR-014) |
| Rust kernel (PyO3, abi3-py311) + wheels for 7 targets | ✅ | `rust/` — §3a stages 1–4; tables generated from Unicode 16 (`rust/tools/gen_tables.py`, `rust/data/ucd/`) |
| Text-level attack generators (16 techniques) | ✅ | `phantomtext.attacks` (M1a; `private_use` added in M2a) |
| Ground-truth corpus: 16 languages plus code, emoji and mixed-script text, 98 benign (2 Markdown, 10 HTML, 9 DOCX, 12 PDF) + 1203 positive | ✅ | `corpus/`, `phantomtext.corpus` (M1b, M3a–d) |
| Eval harness: P/R/F1 per family × format, baseline, CI gate | ✅ | `phantomtext.eval`, `corpus/baseline.json` (M1c) |
| `pt.scan(text)`: every `PT.INVIS.*` family | ✅ | `_scan.py` + kernel (M2a), with legitimate-use guards (M2b) |
| `PT.DECEIVE.*`: zalgo, styled, homoglyph, confusable, mixed script | ✅ | kernel stage 3–4 (M2b) |
| Payload decoding (severity booster, quoted in the message), bidi balance | ✅ | `rust/src/payload.rs`, `scan.rs` (M2) |
| Language acceptance (`languages=`), 83 CLDR locales | ✅ | kernel + `rust/data/cldr/` (M2c) |
| `Policy` (overrides, allowlist, `languages`, TOML discovery) and `sanitize` | ✅ | `policy.py`, `_scan.py`, kernel replacements (M2d, ADR-016) |
| CLI `phantomtext scan\|sanitize\|eval\|attack`, text/JSON/SARIF, `--fail-on`, exit codes 0/1/2 | ✅ | `cli.py`, ADR-017 (M4) |
| `scan_file`: `.txt`/`.md` and 51 other text types, UTF-16/32, `.html`/`.htm`, `.docx`, `.pdf` (source or extracted-text offsets; element, part or page) | ✅ | `formats/` (M3a–d) |
| HTML document-level families (hidden nodes, zero font, fill, camouflage, off-page, metadata) + generators | ✅ | `formats/html.py`, `formats/css.py`, `attacks/html.py` (M3b) |
| `sanitize_file`: text, Markdown, HTML (in-place edits), DOCX (XML rewrite); PDF report-only | ✅ | `formats/` (M3e) |
| `scan_paths` (batch, threaded) and `Report.source` (schema 1.1) | ✅ | ADR-017 (M4) |
| `scan_file` for `.docx`: character-level + hidden runs, tiny font, camouflage, comments/deletions/properties; generators | ✅ | `formats/docx.py`, `attacks/docx.py` (M3c) |
| `scan_file` for `.pdf` (pypdfium2): character-level + tiny text, invisible render modes (OCR layers Low), white text, off-page, annotations/properties; generators | ✅ | `formats/pdf.py`, `attacks/pdf.py` (M3d) |
| Release pipeline (tag → CI → approved trusted publishing), CHANGELOG, RELEASING | ✅ | `ci.yml`, ADR-018 (M5a) |
| Docs site (mkdocs Material, generated detection matrix, Pages deploy) | ✅ | `mkdocs.yml`, `docs/*.md` (M5b) |
| Hardening 2: CSS selectors/cascade/`var()`, transforms, clipping; HTML in Markdown; DOCX backgrounds (cells, shapes, theme), frames, scaling; PDF pages rendered (covered, clipped, hidden layers), form fields, XMP; blank symbols, enclosed letters | ✅ | `formats/`, kernel, `tests/test_hiding_tricks.py`, `tests/test_review_33.py` |
| Fully offline (no runtime network) | ✅ | ADR-004 |

## Corpus coverage
All character-level families and seven document-level families have positives. No generator:
`PT.DECEIVE.MIXED_SCRIPT` (its positives are homoglyph/confusable output); `CMAP_GLYPH_REMAP`,
`OCR_TEXT_MISMATCH` are reserved, not detected. Known misses: `docs/formats.md`.

## Current baseline
Two gates, both in CI, over text, Markdown, HTML, DOCX and PDF samples:

| | P | R | positives | benign flagged |
|---|---|---|---|---|
| `corpus/baseline.json` (no languages) | 89.6% | 99.3% | 1202/1203 | 16/98 |
| `corpus/baseline-languages.json` (`languages=[sample.lang]`) | 98.6% | 97.6% | 1197/1203 | 5/98 |

Every HTML, DOCX and PDF document-level family: 100% recall. Benign flags with languages are all by
design: `&nbsp;` (en page), a narrow NBSP (de page), `en-shop`'s hidden UI, the English DOCX's review
comment, and the scanned PDF's OCR layer (Low).

`sanitize` restores the exact source for 100% of format/private-use/styled/tag/selector attacks, ≥ 90% of
homoglyph/soft-hyphen/whitespace/stego, and reveals (doesn't delete) concealed and annotated text.
