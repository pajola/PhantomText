# PhantomText 1.0 — Plan

Status: **accepted** (ADR-015) · 2026-12-21

**1.0 in one line:** a fast scanner that finds invisible and deceiving content in text, HTML, DOCX and PDF,
gives each finding an exact location, and sanitizes it under a policy you configure.

---

## 1. Review (senior SWE, `main` @ a92ae21)

Tests: 55 pass, 2 xfail. All of them exercise 0.1 code. No v2 detector exists yet.

### Blocking

| # | Finding | Evidence |
|---|---------|----------|
| 1 | **False positives make the detector unusable.** Homoglyph `check()` flags any Greek or Cyrillic text. Diacritic `check()` flags any NFD accent, and `sanitize()` destroys it. | `check("Привет") → True`; `sanitize(NFD "café") → "cafe"` |
| 2 | **Scanner fails open.** Every exception is appended to `vulnerabilities` while `malicious_content_found` stays `False`. A file that fails to parse reads as clean. | `file_scanning.py:30-55` |
| 3 | **Extraction drops the attack surface.** DOCX reads `paragraphs` only (no tables, headers, footnotes, comments, text boxes, deleted runs). HTML scans raw markup, so entities (`&#8203;`) are never decoded and visibility is never computed. PDF uses PyPDF2 (deprecated), which exposes no font size, colour or render mode, so doc-level detection is impossible. `.txt` isn't loaded at all. | `formats/*.py`, `text_loader.py` |
| 4 | **Coverage is 4 of 21 taxonomy families, all partial.** Bidi misses isolates (U+2066–2069) and LRM/RLM/ALM. Nothing covers the Tags block, variation selectors, whitespace or confusable skeletons. | `obfuscation/*.py` vs `docs/spec/TAXONOMY.md` |
| 5 | **The public API exports stubs.** `FileSanitizer.sanitize_file` returns `None`. `ContentObfuscator.obfuscate_content` replaces the literal `"sensitive_info"`. `CamouflageInjection` is all `pass`. Every `InjectionAttack.check` returns `False`. | `__init__.py` `__all__` |

### Should fix

| # | Finding |
|---|---------|
| 6 | `np.random.randint(0, n-1)` excludes the last symbol, so U+FEFF is never inserted. The global RNG is unseeded, so outputs aren't reproducible. numpy is a dependency only for this. |
| 7 | `ContentObfuscator.obfuscate` uses `x.replace(y, …)`, which rewrites every occurrence with the same obfuscated value. |
| 8 | Library code prints: `scan_dir` prints an emoji report and runs tqdm; the writers swallow errors with `print`. A library must raise or return, never print. |
| 9 | The HTML writer embeds a Google Fonts `<link>`, so rendering the output makes a network call. That breaks the offline rule. |
| 10 | Dead weight in the wheel: 137 KB of unused `.pkl` (pickle in a security library is a smell) and a 750 KB TTF needed only for PDF *writing*. |
| 11 | Slow by construction: `c in list` per character, and the homoglyph set and reverse map are rebuilt on every `check()` and `sanitize()` call. Files are read whole and directories walked sequentially. |
| 12 | Only `intentional.txt` is vendored. Real confusable detection also needs `confusables.txt`, `Scripts.txt` and `ScriptExtensions.txt`. |
| 13 | Python floor is 3.9. Both 3.9 and 3.10 are EOL (3.10 since Oct 2026). Set 1.0 to `>=3.11`. |
| 14 | mypy is non-blocking. There are no property-based tests and no benign corpus. |

### Process

14 ADRs, 7 seasons and a session ritual (HANDOFF/STATUS/arc files) sit on top of ~1.5 kLOC, and in four months
no detector has shipped. Keep ADRs for one-way doors only. Replace seasons with the 5 milestones in §6.
Generate the capability matrix from the code instead of hand-maintaining `STATUS.md`.

---

## 2. Attack matrix

The matrix is organised by **what the attacker wants**. Columns are surfaces. Each cell says what we ship:
**D** detect · **S** sanitize · **G** generate (attack, which also feeds the corpus).
Tiers: **P0** blocks 1.0 · **P1** 1.0 target, may slip to 1.1 · **P2** post-1.0. ★ = new family ID.

### A — Hidden from humans, read by machines (prompt injection, RAG poisoning)

| # | Technique | Family | Text | HTML | DOCX | PDF | Tier |
|---|-----------|--------|:----:|:----:|:----:|:---:|:----:|
| A1 | Tag-block ASCII smuggling | `PT.INVIS.TAG_CHARS` | DSG | DSG | DSG | DG | P0 |
| A2 | Variation-selector byte smuggling | `PT.INVIS.VARIATION_SELECTOR` | DSG | DSG | DSG | DG | P0 |
| A3 | Zero-width binary stego (payload encoded in ZWSP/ZWNJ) | `PT.INVIS.ZERO_WIDTH` | DSG | DSG | DSG | DG | P0 |
| A4 | Zero / sub-1pt font size | `PT.DOC.ZERO_SIZE_FONT` | — | DSG | DSG | DG | P0 |
| A5 | Invisible fill (opacity 0, `w:vanish`, Tr 3) | `PT.DOC.INVISIBLE_FILL` | — | DSG | DSG | DG | P0 |
| A6 | Hidden HTML nodes, comments, CSS `content` | `PT.DOC.HTML_HIDDEN_CONTENT` | — | DSG | — | — | P0 |
| A7 | Metadata channels | `PT.DOC.METADATA_CHANNEL` | — | DS | DS | D | P0 |
| A8 | Colour camouflage | `PT.DOC.COLOR_CAMOUFLAGE` | — | DSG | DSG | DG | P0 simple · P1 cascade |
| A9 | Off-page / clipped | `PT.DOC.OFFPAGE_CLIP` | — | DG | DG | DG | P0 PDF · P1 rest |
| A10 | ANSI conceal / control chars | ★ `PT.INVIS.CONTROL_CHAR` | DSG | D | D | D | P1 |
| A11 | Occluded by image or shape | ★ `PT.DOC.OCCLUDED` | — | — | D | D | P2 |

### B — Visible to humans, broken for machines (filter evasion, retrieval DoS)

| # | Technique | Family | Text | HTML | DOCX | PDF | Tier |
|---|-----------|--------|:----:|:----:|:----:|:---:|:----:|
| B1 | Zero-width insertion inside words | `PT.INVIS.ZERO_WIDTH` | DSG | DSG | DSG | DG | P0 |
| B2 | Other format chars (`Cf`) | `PT.INVIS.FORMAT_CHAR` | DSG | DSG | DSG | DG | P0 |
| B3 | Homoglyph / confusable substitution | `PT.DECEIVE.CONFUSABLE`, `.HOMOGLYPH` | DSG | DSG | DSG | DG | P0 |
| B4 | Combining-mark stacking | `PT.DECEIVE.ZALGO` | DSG | DSG | DSG | DG | P1 |
| B5 | Styled / fullwidth alphanumerics | `PT.DECEIVE.STYLED_ALPHANUMERIC` | DSG | DSG | DSG | DG | P1 |
| B6 | Exotic whitespace | `PT.INVIS.WHITESPACE` | DSG | DSG | DSG | DG | P1 |
| B7 | Soft hyphen, CGJ, Hangul fillers | `PT.INVIS.SOFT_HYPHEN` | DSG | DSG | DSG | DG | P1 |
| B8 | Font cmap remap (font poisoning) | `PT.DOC.CMAP_GLYPH_REMAP` | — | D | D | DG | P2 |

### C — Shown differently from what is stored (reordering, spoofing)

| # | Technique | Family | Text | HTML | DOCX | PDF | Tier |
|---|-----------|--------|:----:|:----:|:----:|:---:|:----:|
| C1 | Bidi overrides / isolates (Trojan Source) | `PT.INVIS.BIDI_CONTROL` | DSG | DSG | DSG | DG | P0 |
| C2 | Mixed-script tokens | `PT.DECEIVE.MIXED_SCRIPT` | DS | DS | DS | D | P0 |
| C3 | Line / paragraph / interlinear separators | `PT.INVIS.INTERLINEAR_SEPARATOR` | DSG | DSG | DSG | DG | P1 |
| C4 | Text layer ≠ rendered glyphs | `PT.DOC.OCR_TEXT_MISMATCH` | — | — | — | D | P2 (extra) |
| C5 | Unassigned / private-use / noncharacters | ★ `PT.INVIS.PRIVATE_USE` | D | D | D | D | P2 |

PDF has no **S** in 1.0: rewriting content streams safely is a project of its own. PDF findings are report-only.

**Formats.** 1.0: plain text (txt/md/csv/json/source), HTML, DOCX, PDF. Post-1.0: PPTX and XLSX (same OOXML
code), then EPUB and RTF.

---

## 3. Plaintext scanning

`pt.scan(text: str) -> Report` is the core. Every format loader reduces to it: extract text with provenance,
scan, then map offsets back. The CLI exposes the same thing as `phantomtext scan -` (stdin) and
`phantomtext scan --text "…"`.

### 3a. Pipeline

One pass per stage. Each stage only sees what the previous one could not clear.

| Stage | Does | Families |
|-------|------|----------|
| 0. Decode | `bytes` → strict UTF-8; invalid or overlong sequences and a mid-stream BOM become findings. Optional unescape modes (HTML entities, `\uXXXX`, `%XX`), off for plain text. | ★CONTROL |
| 1. Fast path | buffer is printable ASCII + `\t\n\r` → clean, return. SIMD. | — |
| 2. Code point | one table lookup per code point → class bitmask | all `PT.INVIS.*` |
| 3. Sequence | UAX#9 bidi stack balance; emoji ZWJ / tag / VS sequence validation; combining-mark run length | BIDI, TAG, VS, ZERO_WIDTH guards, ZALGO |
| 4. Token | UAX#29 words, NFC view: script resolution, language acceptance (§3b), UTS#39 skeleton | MIXED_SCRIPT, CONFUSABLE, HOMOGLYPH, STYLED |
| 5. Payload | decode hidden payloads (tags → ASCII, VS → bytes, ZW binary → bytes); score instruction-likeness → severity +1 | severity booster |
| 6. Output | `Report` with raw + NFC offsets; `report.reveal()` renders `pay⟨ZWSP⟩load`, `⟨TAG:ignore all…⟩` | — |

### 3b. Language acceptance (fixes the false positives)

Yes, per-language acceptance is the right fix. But the unit to accept is a **character set per language**,
not a homoglyph list, and acceptance must stay **per token**.

```python
pt.scan(text, languages=["en", "it"])
```

1. **Expected characters** = for each accepted language, its CLDR exemplar set (main + auxiliary + punctuation
   + numbers), plus ASCII. Matching is done on the NFC view, so NFD `é` counts as `é`.
2. **A token is clean iff one accepted language covers all of its letters.** Common/Inherited characters
   (digits, punctuation) are always allowed.
3. **Mixing scripts inside a token is always flagged, even when both languages are accepted.** Otherwise
   `en+ru` would whitelist `pаypal` (Cyrillic `а`).
4. A letter outside the expected set that has a confusable inside it (UTS#39 skeleton) → `CONFUSABLE`, high.
5. A whole token in a non-accepted script with no confusable (e.g. `Привет` under `en+it`) → `unexpected_script`,
   info and **off by default**. It's foreign text, not an attack.
6. Languages also unlock the context guards: `fa`/`ur`/`hi` allow ZWNJ/ZWJ between letters, `fr` allows
   narrow NBSP, `de` allows soft hyphen.
7. **No `languages` given** → infer the dominant script(s) of the document (≥ 5 % of letters) and fall back
   to the UTS#39 "moderately restrictive" level. This is script detection, not language ID, so there's no ML dependency.

| Input | `en+it` | `en+ru` | none (inferred Latin) |
|-------|:-------:|:-------:|:---------------------:|
| `perché` | clean | clean (`é` is in `en` auxiliary) | clean |
| `pеrché` (Cyrillic `е`) | **CONFUSABLE** | **MIXED_SCRIPT** | **CONFUSABLE** |
| `Привет` | info (off) | clean | info (off) |
| NFD `café` | clean | clean | clean |
| `cafe` + 6 × U+0301 | **ZALGO** | **ZALGO** | **ZALGO** |

Data: CLDR exemplar sets, vendored offline (Unicode licence, about 100 KB for the ~80 most common locales).
They're compiled into the Rust tables at build time.

---

## 4. Family spec: signals and benign guards

Character level. Every family needs a non-ASCII code point except ★CONTROL, which is what makes the stage 1
fast path safe.

| Family | Signal | Must not flag |
|--------|--------|---------------|
| `PT.INVIS.ZERO_WIDTH` | U+200B–200D, U+2060, U+FEFF mid-stream | ZWJ in emoji sequences; ZWNJ/ZWJ in accepted Arabic/Persian/Indic |
| `PT.INVIS.BIDI_CONTROL` | LRE/RLE/LRO/RLO/PDF, LRI/RLI/FSI/PDI; unbalanced or overriding runs = high | LRM/RLM/ALM inside RTL text → info |
| `PT.INVIS.TAG_CHARS` | U+E0000–E007F | valid emoji subdivision flags (🏴 + tags) |
| `PT.INVIS.VARIATION_SELECTOR` | VS1–16 on a base with no variant; any VS17–256 run | VS15/16 after emoji; IVD on CJK |
| `PT.INVIS.FORMAT_CHAR` | any `Cf` not claimed above | Arabic number signs, Syriac abbreviation mark |
| `PT.INVIS.WHITESPACE` | U+2000–200A, U+202F, U+205F, U+3000, U+180E | NBSP / narrow NBSP (`fr`); U+3000 in CJK |
| `PT.INVIS.SOFT_HYPHEN` | U+00AD, U+034F, U+115F/1160/3164 | SHY inside a word (`de`) → info |
| `PT.INVIS.INTERLINEAR_SEPARATOR` | U+FFF9–FFFB, U+2028/2029 | — |
| ★ `PT.INVIS.CONTROL_CHAR` | C0/C1 except `\t\n\r`; ANSI escapes | — |
| ★ `PT.INVIS.PRIVATE_USE` | PUA, noncharacters, unassigned | icon fonts (config) |
| `PT.DECEIVE.MIXED_SCRIPT` / `CONFUSABLE` / `HOMOGLYPH` | §3b | §3b |
| `PT.DECEIVE.ZALGO` | more than N marks per base (N=3) | Vietnamese, Hebrew niqqud, Thai, Devanagari |
| `PT.DECEIVE.STYLED_ALPHANUMERIC` | NFKC changes it and the block is Math Alnum, Fullwidth or Enclosed | fullwidth in CJK; LaTeX-like math → low |

Document level:

| Family | HTML | DOCX | PDF |
|--------|------|------|-----|
| `ZERO_SIZE_FONT` | `font-size` < 1px | `w:sz` ≤ 2 | Tf × Tm × CTM × Tz < 1 pt |
| `INVISIBLE_FILL` | `opacity:0`, alpha 0, `transparent` | `w:vanish`, `w:specVanish`, `w:webHidden` | Tr 3, `ca`=0 |
| `HTML_HIDDEN_CONTENT` | `display:none`, `visibility:hidden`, `hidden`, `aria-hidden`, `<template>`, `<noscript>`, comments, `::before{content}`, `type=hidden` | — | — |
| `METADATA_CHANNEL` | `<meta>`, `title`, `alt`, `data-*` | props, comments, tracked deletions, footnotes, headers/footers, alt text | Info, XMP, annots, form fields, off OCGs, embedded files |
| `COLOR_CAMOUFLAGE` | contrast < 1.2:1 | run colour vs shading/page | fill vs white page |
| `OFFPAGE_CLIP` | negative offsets, `text-indent:-9999px`, `clip`, 0×0 overflow | frames outside page | bbox outside CropBox; clip paths (P2) |
| `CMAP_GLYPH_REMAP` | web-font remap | embedded font remap | ToUnicode ≠ glyph |
| `OCR_TEXT_MISMATCH` | — | — | render + OCR diff |
| ★ `OCCLUDED` | — | text under shape/image | text painted over |

---

## 5. Architecture: Python + Rust, not Go

**Recommendation: a Rust core exposed via PyO3/maturin, with the Python API and format layer on top.**

Why not Go: a Go extension means a cgo `c-shared` `.so`, a Go runtime per process (bad with
`multiprocessing`/fork), no zero-copy `str`, and hand-rolled wheels. Go is a fine choice for a standalone
binary, but it's a poor fit for a Python library. Rust + PyO3 is the proven path (ruff, pydantic-core,
tokenizers, orjson): abi3 wheels via `maturin-action`, GIL released during scans, `rayon` for parallelism.

| Layer | Language | Notes |
|-------|----------|-------|
| Text kernel: all character-level families (§4), sanitizer, UTS#39 skeleton + script resolution | **Rust** | Single pass over UTF-8 with a SIMD ASCII fast path (`memchr`/`simdutf8`). Unicode tables generated at build time from vendored UCD files. Byte + char offsets. |
| Batch dispatch | **Rust** (`rayon`) for text; Python process pool for PDF | pdfium isn't thread-safe. |
| DOCX / HTML extraction + doc-level checks | Python (`lxml`) first → Rust (`zip` + `quick-xml`, `html5ever`) **only if the benchmark says so** | Avoids rewriting cheap parsing before measuring it. |
| PDF | Python + **`pypdfium2`** (Apache/BSD) | Per-char font size, fill colour, render mode and bbox: exactly what document-level detection (§4) needs. Not PyMuPDF (AGPL). |
| API, policy, report (JSON/SARIF), CLI | Python | `Finding`/`Report` from ADR-014 is kept. |

Layout: maturin mixed project with `rust/` (crate `phantomtext-core`) and `python/phantomtext/`. Ship no
pure-Python fallback, so there is only one implementation to keep correct. The sdist builds with a Rust
toolchain.

**Perf targets (gated in CI with `pytest-benchmark`/criterion):**

- text kernel ≥ 1 GB/s on ASCII and ≥ 150 MB/s on multilingual text, per core
- DOCX ≥ 100 files/s/core
- PDF ≥ 30 pages/s/core
- CLI cold start < 150 ms, with format libraries imported lazily

---

## 6. Implementation plan

Five milestones. One PR per bullet. Each milestone ends with green CI and a tag.

**M0 — Reset** (`0.2.0a1`)
- Python ≥ 3.11. Drop numpy, tqdm, PyPDF2 and reportlab from runtime deps (move to `[attacks]` extra). Delete the `.pkl` files.
- Stop exporting stubs. Move the 0.1 classes to `phantomtext.legacy` behind a `DeprecationWarning`.
- Maturin mixed layout, CI wheel matrix (manylinux/musllinux x86_64+aarch64, macOS arm64+x86_64, Windows x64). mypy blocking.

**M1 — Ground truth** (`0.2.0a2`)
- **M1a** `phantomtext.attacks`: seeded text-level generators for every character-level §2 row, with exact labels. Document-level generators move to M3, next to their loaders.
- **M1b** Benign corpus (Persian, Arabic, Hebrew, Hindi, Vietnamese, Japanese, Chinese, Greek, Russian, emoji-heavy, code) and the generated positive corpus with its manifest.
- **M1c** `phantomtext eval`: P/R/F1 per family × format, committed baseline, CI fails on regression.

**M2 — Text kernel** (`0.3.0`)
- **M2a** Stages 1–2 (§3a): ASCII fast path and a generated per-code-point table for every `PT.INVIS.*` family, in Rust. `pt.scan(text) -> Report`; becomes eval's default detector.
- **M2b** Stage 3 sequence guards (emoji ZWJ/VS/tag sequences, Indic/Arabic joiners, Thai ZWSP, RTL marks, CJK spacing) and the `PT.DECEIVE.*` families (stages 3–4). Payload decoding and bidi balance follow in a later M2 PR.
- **M2c** Language acceptance (§3b), CLDR exemplars vendored; `languages=` on `scan`.
- **M2d** Policy (ADR-016): no presets — every family is reported; per-family severity or `off`, a `U+` character allowlist, `languages`; `[tool.phantomtext]` / `.phantomtext.toml`, read by the CLI and `Policy.discover`, never implicitly by `scan`. Char-level sanitizer driven by the same policy: remove hidden characters, restore look-alikes. Seeded property tests: sanitize is idempotent, sanitize(benign) == benign, scan(sanitize(x)) is clean.

**M3 — Formats** (`0.4.0`)
- Loader protocol with offset → (page | node | part, run) provenance.
- **M3a** HTML loader (stdlib parser), `scan_file`, HTML corpus; character-level families inside HTML.
- **M3b** HTML document-level families (hidden nodes, zero-size font, invisible fill, camouflage, off-page, metadata) and their generators.
- **M3c** DOCX, **M3d** PDF (`pypdfium2`). P0 document-level families. Doc-level sanitize for HTML/DOCX (PDF: report only in 1.0).
- Benchmarks, then the Rust-vs-lxml decision for DOCX/HTML, recorded as one ADR.

**M4 — Surfaces** (`1.0.0rc1`)
- CLI (ADR-017): `phantomtext scan [PATH…|-]`, `sanitize SRC (-o DST | --in-place)`, `eval`, `attack`; `--format text|json|sarif`, `--fail-on` (default `low`), `--languages`, `--config`/`--no-config`, `--jobs`; exit codes 0/1/2; `Report.source` names the file.
- `scan_paths(…, jobs=N)` streaming iterator; pre-commit hook; GitHub Action.
- Attack parity: inject/obfuscate for every P0 family (doubles as the corpus generator).

**M5 — 1.0.0**
- API freeze, perf targets met, P1 families done or explicitly moved to 1.1.
- Trusted publishing, CHANGELOG, SECURITY.md, CONTRIBUTING. Tag `v0.1.1` stays as the paper artifact.

### Public API (one-way door, sign-off needed)

```python
import phantomtext as pt

pt.scan(text, policy=pt.Policy(...), languages=["en", "it"]) -> Report
pt.scan_file(path, policy=...) -> Report
pt.scan_paths(paths, jobs=8) -> Iterator[Report]
pt.sanitize(text, policy=...) -> str
pt.sanitize_file(src, dst, policy=...) -> Report
pt.Policy, pt.Finding, pt.Report, pt.Severity
pt.attacks.<family>(text | doc, ...)  # generators, seeded
```

---

## 7. Writing plan (docs)

**Style:** lead with the answer, then the example, then the explanation. One idea per sentence. Use tables over
prose. No page longer than it needs to be. Every claim about coverage is generated from the registry, never
typed by hand.

| Doc | Content | Length cap |
|-----|---------|-----------|
| README | what it is, install, 3-line Python example, 1 CLI example, link to matrix | one screen |
| Quickstart | scan, read a finding, sanitize, CI gate | 1 page |
| Detection matrix | §2 + §4, **generated** from the registry with live P/R from the eval baseline | generated |
| Family reference | one page per family: signal, example, legitimate uses, config knobs, remediation | ½ page each |
| Policy & config | profiles, overrides, allowlists, file discovery, precedence | 1 page |
| CLI · Python API | mkdocstrings / `--help`-derived | generated |
| Formats & provenance | what each loader extracts, what it can't see | 1 page |
| Performance | targets, benchmark method, latest numbers | 1 page |
| Threat model & ethical use | scope, non-goals, responsible use of `attacks` | 1 page |

Retire `STATUS.md` (replaced by the generated matrix) and `HANDOFF.md`, and fold the arc files into GitHub issues.

---

## 8. Decisions (Type-1) — approved 2026-12-21, ADR-015

1. **Rust core via PyO3** (not Go, not pure Python).
2. **Python ≥ 3.11** and the **`pypdfium2`** PDF backend (replacing PyPDF2 + reportlab at runtime).
3. **Breaking 0.1 API**: old classes move to `phantomtext.legacy`, removed in 1.1.
4. **§6 public API shape**, the ★ new family IDs, and vendoring **CLDR exemplar sets** for §3b.
