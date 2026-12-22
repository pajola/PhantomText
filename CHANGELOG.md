# Changelog

PhantomText follows [Semantic Versioning](https://semver.org) as set out in
[ADR-018](docs/decisions/ADR-018-release-policy.md): the API, the `phantomtext` command, the report schema,
family IDs and config keys are stable within a major version; **detection improves in minor releases**,
and each release lists its scores on the ground-truth corpus. Pin a minor (`phantomtext~=1.0.0`) to
freeze results in CI.

## 1.0.0rc1

The first release candidate for 1.0.0.

A rewrite. 0.1 was the experiment code for *The Hidden Threat in Plain Text* (AISec 2025); 1.0 is a
detector you can put in front of a RAG pipeline or a CI job.

### Added
- `scan`, `scan_file`, `scan_paths`, `sanitize`, `sanitize_file`, `Policy`, `Finding`, `Report`,
  `Severity` ([ADR-015](docs/decisions/ADR-015-v1-plan.md)).
- A Rust kernel (abi3 wheels for Linux, macOS and Windows) covering 15 character-level families:
  zero-width, bidi controls, Tags-block and variation-selector smuggling, exotic whitespace, soft
  hyphens, format, control and private-use characters, interlinear annotations, homoglyphs,
  confusables, mixed scripts, Zalgo, styled, circled and raised letters.
- Legitimate-use guards (emoji sequences, Indic/Arabic joiners, Thai word breaks, RTL marks, CJK
  spacing) and `languages=` for 83 CLDR locales.
- Hidden payloads (tags, selector bytes, zero-width binary, ANSI-concealed text) decoded and quoted in
  findings.
- Files: text, Markdown (with its embedded HTML and comments), HTML (hidden elements, tiny fonts, invisible or
  camouflaged text, off-page, comments, metadata; CSS selectors, specificity and `var()`), DOCX (hidden runs, tiny fonts, camouflage, comments, tracked deletions,
  properties), PDF via `pypdfium2` (tiny text, invisible render modes, camouflaged, covered
  or clipped text, hidden layers, off-page, annotations, form fields, properties, XMP; OCR layers recognised).
- `sanitize_file` for text, Markdown, HTML and DOCX (PDF is report-only).
- `Policy`: per-family severity or `off`, a `U+` allowlist, `languages`; `[tool.phantomtext]` or
  `.phantomtext.toml` ([ADR-016](docs/decisions/ADR-016-policy-and-sanitize.md)).
- The `phantomtext` command: `scan`, `sanitize`, `eval`, `attack`; text, JSON and SARIF output;
  `--fail-on`; exit codes 0/1/2 ([ADR-017](docs/decisions/ADR-017-cli-and-batch.md)).
- `phantomtext.attacks`: seeded generators with exact labels for every family above.
- A ground-truth corpus (16 languages plus code, emoji and mixed-script text; text, Markdown, HTML, DOCX, PDF) and `phantomtext eval`.
- Documentation at <https://pajola.github.io/PhantomText/>, with a detection matrix generated from
  the corpus scores.

- UTF-16 and UTF-32 files (by byte order mark), and plain-text scanning of CSV, JSON, XML, YAML, source code
  and other text files.
- Robustness: scan time grows linearly with input size, and damaged files raise `ValueError` (seeded fuzz
  tests).

### Removed
- The 0.1 API (`FileScanner`, `FileSanitizer`, `ContentObfuscator`, `ContentInjector`,
  `phantomtext.legacy`) and its dependencies (PyPDF2, python-docx, beautifulsoup4, lxml, reportlab).
  It remains available as `phantomtext==0.1.1`.

### Detection (corpus: 1,300 samples, 5 formats)
| | precision | recall | positives found | benign flagged |
|---|---|---|---|---|
| without `languages` | 89.6% | 99.3% | 1202/1203 | 16/97 |
| with each sample's `languages` | 98.6% | 97.6% | 1197/1203 | 5/97 |

The benign flags with languages are legitimate content reported by design (a closed modal, an OCR
layer, a review comment, `&nbsp;`); see `docs/roadmap/STATUS.md`.

## 0.1.1

The paper's experiment code (tag `v0.1.1`).
