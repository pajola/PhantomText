# Decision Log

## Part 1 — ADR index (Type-1 decisions)

One-way doors. Every one is an Architecture Decision Record requiring maintainer sign-off. Status values:
**Proposed** (awaiting maintainer) · **Accepted** · **Rejected** · **Superseded by ADR-xxx**.

| ADR | Title | Status | Date |
|-----|-------|--------|------|
| [001](ADR-001-src-layout.md) | `src/` repository layout | Accepted | 2026-08-03 |
| [002](ADR-002-string-first-api.md) | String-first core API | Accepted | 2026-08-03 |
| [003](ADR-003-build-tooling.md) | uv + PEP 621 build & tooling | Accepted | 2026-08-03 |
| [004](ADR-004-dependencies.md) | Batteries-included dependencies | Accepted | 2026-08-03 |
| [005](ADR-005-arc-workflow.md) | Per-arc branches & PRs | Accepted (amended by 010) | 2026-08-03 |
| [006](ADR-006-build-backend.md) | Build backend: Hatchling | Accepted | 2026-08-04 |
| [007](ADR-007-attack-base-hierarchy.md) | Attack base-class hierarchy | Accepted | 2026-08-04 |
| [008](ADR-008-offline-homoglyph-data.md) | Offline homoglyph data | Accepted | 2026-08-05 |
| [009](ADR-009-supersede-arc-103.md) | Supersede ARC-103 (string-first public API) | Accepted | 2026-09-10 |
| [010](ADR-010-tiered-decisions.md) | Tiered decisions, unblocked handoffs, review-queue cap | Accepted | 2026-09-10 |
| [011](ADR-011-detection-first-ground-truth.md) | Detection-first roadmap; no detector without ground truth | Accepted | 2026-09-10 |
| [012](ADR-012-clean-room-core.md) | Clean-room rewrite of the core | Accepted | 2026-09-10 |
| [013](ADR-013-family-id-naming-scheme.md) | Taxonomy family ID naming scheme (`PT.<CLASS>.<FAMILY>`) | Accepted | 2026-09-11 |
| [014](ADR-014-finding-schema.md) | `Finding`/`Report` schema, JSON shape, SARIF mapping, severity/confidence model | Accepted | 2026-09-11 |

## Part 2 — Type-2 log (two-way doors)

Reversible decisions the assistant made without a sign-off gate, per ADR-010. One line each, newest last.
The maintainer may veto any of these at PR review — that is the intended safety net.

Format: `YYYY-MM-DD — [T2] <decision> — <one-line rationale>`

- 2026-09-10 — [T2] Season numbering continues from 2 rather than restarting after the re-cut — keeps the ADR trail and PR history legible against the roadmap.
- 2026-09-10 — [T2] The 0.1 audit bug list is carried in HANDOFF as prospective corpus samples rather than as an open bug list — under ADR-012 the code they describe will not exist.
- 2026-09-11 — [T2] ARC-201 taxonomy is a hand-written Markdown doc (`docs/spec/TAXONOMY.md`) with a fixed per-entry field structure, not YAML + generated docs — the arc is explicitly no-code/no-detectors, and a consistently-structured Markdown entry converts trivially to YAML later if ARC-301's registry needs it.
- 2026-09-11 — [T2] Default severity scale is 4-level (Critical/High/Medium/Low) — maps cleanly onto SARIF's error/warning/note bucketing (plus none for suppressed) and gives ARC-304's per-family policy overrides enough granularity across dozens of families without overloading a 3-level scale.
- 2026-09-11 — [T2] Mixed-script restriction levels follow UTS #39 verbatim (ASCII-Only … Unrestricted) rather than a PhantomText subset — keeps the taxonomy citation-grounded; any user-facing simplification belongs in ARC-304's policy layer, not in the taxonomy definitions.
- 2026-09-11 — [T2] `PT.DOC.*` initially drafted as 16 family IDs against the arc's 8 scope bullets (vs. the ~1:1 mapping used for `PT.INVIS.*`/`PT.DECEIVE.*`) — several bullets (HTML hidden-node techniques, metadata channels) bundle mechanisms with materially different legitimacy and severity profiles that a single family would flatten. Flagged prominently in `TAXONOMY.md`'s scope note for maintainer veto at PR review, per ADR-010's safety net. **Superseded same day, see next line.**
- 2026-09-11 — [T2] `PT.DOC.*` collapsed back to 8 IDs, 1:1 with the arc's scope bullets, on maintainer review of PR #10 — the flagged expansion above was vetoed. Each collapsed family still documents its distinct sub-mechanisms and their differing legitimate-use/severity profiles in prose; the collapse changes ID count, not analysis depth. Establishes a working preference toward fewer, coarser family IDs unless corpus/detector evidence demands a split — worth weighing against the two still-open candidate splits inside `PT.INVIS.*` noted in `TAXONOMY.md`'s "Open items" section.
- 2026-09-11 — [T2] ARC-202 (D5): `Finding`/`Report` live in `src/phantomtext/core/report.py`, alongside `core/base.py` from ARC-101 — internal module layout, freely revisable.
- 2026-09-11 — [T2] ARC-202 (D6): implemented as a frozen stdlib `@dataclass`, not a validation library (e.g. pydantic) — adding one would itself be a Type-1 dependency change under CLAUDE.md; dataclasses are sufficient for a fixed field set with no runtime schema evolution. **Amended during implementation:** dropped the planned `slots=True` — combining it with `frozen=True` hits a real CPython bug (confirmed on 3.12.13) where setting an unknown attribute raises a confusing internal `TypeError` instead of `FrozenInstanceError`. Not worth a memory-layout optimization for that failure mode; `frozen=True` alone gives clean errors in both cases.
- 2026-09-11 — [T2] ARC-202 (D7): family-`id` field is validated by a regex format check (`PT\.[A-Z]+\.[A-Z_]+`), not a generated enum/literal from `TAXONOMY.md` — the taxonomy doc is hand-written Markdown (ARC-201 T2), not a machine-readable source an enum could be generated from yet; revisit if/when that changes.
- 2026-12-21 — [T2] M0: maturin keeps `python-source = "src"` instead of moving to `python/` — less churn; same wheel.
- 2026-12-21 — [T2] M0: PyO3 bindings sit behind a `python` Cargo feature so `cargo test` and a future pure-Rust CLI need no interpreter.
- 2026-12-21 — [T2] M0: the extra is named `legacy` (not `attacks`): it carries the 0.1 deps; `attacks` arrives with the rewritten generators in M1.
- 2026-12-21 — [T2] M0: legacy zero-width obfuscator now picks from all 5 symbols (was `randint(0, n-1)`, which never emitted U+FEFF) while swapping numpy for stdlib `random`.
- 2026-12-21 — [T2] M0: deleted `test_stubs_xfail.py` — it pinned stubs in code now frozen for removal; they will never be implemented.
- 2026-12-21 — [T2] M0: `Severity(str, Enum)` keeps `noqa: UP042` — moving to `StrEnum` changes `str()` output of a schema type; decide with the M2 kernel.
- 2026-12-21 — [T2] M0: PyO3 0.25 → 0.30 (MSRV 1.85) — 0.25.1 is in range of GHSA-36hh-v3qg-5jq4 and GHSA-chgr-c6px-7xpp (both fixed in 0.29.0); no code changes needed.
- 2026-12-21 — [T2] M1 split into M1a (generators), M1b (corpus), M1c (eval); document-level generators move to M3 — they need the M3 loaders to be checked, and three PRs keep each review small.
- 2026-12-21 — [T2] M1a: generators are Python, not Rust — they produce test data, not the scan hot path.
- 2026-12-21 — [T2] M1a: labels cover only added or substituted code points (zalgo: the marks, not the base; bidi: the controls, not the reordered word); M1c matches findings to labels by span overlap.
- 2026-12-21 — [T2] M1a: `homoglyph` labels `PT.DECEIVE.HOMOGLYPH`, `confusable` labels `PT.DECEIVE.CONFUSABLE`; how eval credits CONFUSABLE findings on HOMOGLYPH labels (TAXONOMY: HOMOGLYPH ⊂ CONFUSABLE) is settled in M1c.
- 2026-12-21 — [T2] M1a: no `mixed_script` generator — matrix row C2 is detect/sanitize only; its positives are homoglyph/confusable output.
- 2026-12-21 — [T2] M1a: `core/families.py` is the one in-code list of family IDs; `Label` rejects anything outside it.
- 2026-12-21 — [T2] M1b: benign text is original writing per language, not copied from published sources — no licensing question for a committed corpus (the one exception, Genesis 1:1 in he/01, is public domain).
- 2026-12-21 — [T2] M1b: invisible characters are `\u`-escaped in `benign/*.txt` and `manifest.jsonl`; everything else stays literal — every hidden character shows in a diff, the rest stays readable.
- 2026-12-21 — [T2] M1b: the generated manifest is committed (marked linguist-generated) and a test fails when it drifts — corpus changes show up in review.
- 2026-12-21 — [T2] M1b: per-sample seed/variant/rate/payload come from CRC32(`technique|source_id`) — adding a paragraph never reshuffles existing samples.
- 2026-12-21 — [T2] M1b: corpus tooling lives in `phantomtext.corpus` (in the package) — M1c's eval reads the same `Sample` type.
- 2026-12-21 — [T2] M1c: a finding hits a label when spans overlap (half-open) and families match; HOMOGLYPH, CONFUSABLE and MIXED_SCRIPT credit each other — TAXONOMY nests them, and a detector shouldn't lose recall for naming the broader family.
- 2026-12-21 — [T2] M1c: precision counts findings, recall counts labels, independently — several findings on one label (a split ANSI sequence) are all correct; one finding spanning two labels hits both.
- 2026-12-21 — [T2] M1c: every finding on a positive sample that hits no label is a false positive — the source's legitimate characters (Persian ZWNJ, emoji ZWJ) must stay unflagged even inside an attack.
- 2026-12-21 — [T2] M1c: `corpus/baseline.json` stores integer counts and `--check` requires an exact match, failing on improvements too — the baseline can't silently fall behind and every score change shows in the PR diff. It's an internal CI file, not a user-facing format.
- 2026-12-21 — [T2] M1c: the baseline grades `phantomtext.eval:naive` (category-only, no context) until M2 — exercises the harness on real numbers and is the floor the detector must beat.
- 2026-12-21 — [T2] M1c: eval is `python -m phantomtext.eval` only; the `phantomtext eval` console script waits for the M4 CLI.
- 2026-12-21 — [T2] M2 split into M2a (code point stage + `scan`), M2b (sequence checks + DECEIVE families), M2c (language acceptance), M2d (Policy + sanitizer; Type-1 gate for the config format) — one PR each, like M1.
- 2026-12-21 — [T2] M2a: the class table is generated from Python 3.14's `unicodedata` (Unicode 16.0.0) by `rust/tools/gen_tables.py` and committed as `rust/src/tables.rs` — no download, no new crate; a test fails when it drifts (runs only where Python's Unicode version matches).
- 2026-12-21 — [T2] M2a: not flagged at the code point stage: LRM/RLM/ALM (judged in context in M2b), prepended concatenation marks (U+0600–0605 etc. render visibly), Ogham space mark, a leading BOM.
- 2026-12-21 — [T2] M2a: NBSP is `PT.INVIS.WHITESPACE` like the other Zs spaces; the French-typography guard is M2c's job, not a hole in the table.
- 2026-12-21 — [T2] M2a: default severities for the ADR-015 families: `CONTROL_CHAR` High (hides text from terminals), `PRIVATE_USE` Low (icon fonts are common). U+FFA0 (halfwidth Hangul filler) joins the Hangul fillers in `SOFT_HYPHEN`.
- 2026-12-21 — [T2] M2a: an ANSI CSI/OSC escape is one `CONTROL_CHAR` finding, capped at 256 bytes; adjacent code points of one family merge into one finding with the run's highest severity.
- 2026-12-21 — [T2] M2a: lone surrogates (possible in a Python `str`, impossible in Rust) are replaced by U+FFFD for the kernel and reported as `PRIVATE_USE` at their true offsets.
- 2026-12-21 — [T2] M2a: `private_use` generator added (PUA + noncharacters, not unassigned code points, which depend on the Unicode version) so `PRIVATE_USE` has ground truth (rule 7). Corpus grows by 41 samples; none existing change.
- 2026-12-21 — [T2] M2a: `scan(text)` ships without `policy`/`languages` — both are keyword additions in M2c/M2d, so the approved signature isn't broken by adding them later.
- 2026-12-21 — [T2] M2b: vendored `Scripts.txt` and `emoji-data.txt` (Unicode 16.0.0, unmodified, Unicode License v3) under `rust/data/ucd/`; read only by the table generator. Python's `unicodedata` has neither property.
- 2026-12-21 — [T2] M2b: legitimate-use guards without `languages=`: emoji ZWJ/VS15-16/keycap/tag-flag sequences, IVS after Han, single ZWNJ/ZWJ between letters of one joining script (Arabic, Syriac, NKo, Mongolian, Indic), ZWSP between Thai/Lao/Khmer/Myanmar/Tibetan letters, LRM/RLM/ALM when the text has RTL letters, U+3000 and fullwidth alnum next to CJK. Script-based, so a ZWNJ an attacker drops inside a Persian word is missed (93.6% ZERO_WIDTH recall); M2c's languages narrow it.
- 2026-12-21 — [T2] M2b: Zalgo = a U+0300–036F mark that doesn't compose canonically with its base (NFC's own rule; NFD Vietnamese/French stay clean), or more than 3 nonspacing marks on one base.
- 2026-12-21 — [T2] M2b: tokens are letter/mark runs; transparent invisibles and styled letters don't split them. A word mixing scripts outside UTS#39 "highly restrictive" sets is flagged: letters foreign to the word's script (most unambiguous letters, else the document's) become HOMOGLYPH (Latin/Greek/Cyrillic look-alike), CONFUSABLE (other look-alike) or MIXED_SCRIPT. A whole word of look-alikes in another of Latin/Greek/Cyrillic is HOMOGLYPH.
- 2026-12-21 — [T2] M2b: look-alike pairs = UTS#39 `intentional.txt` + the Cyrillic/Greek pairs TAXONOMY's HOMOGLYPH entry names (intentional.txt lacks e.g. Cyrillic о); for Latin, only ASCII counts as a look-alike target, so `Москва` (к~ĸ, в~ʙ) stays clean.
- 2026-12-21 — [T2] M2b: the document's dominant script counts only unambiguous letters, so a text with most letters swapped for look-alikes still reads as Latin.
- 2026-12-21 — [T2] M2b: performance: a one-pass allocation-free "can anything fire?" check returns most single-language text clean; otherwise a lazily built two-level lookup table replaces binary searches. ~800 MB/s ASCII, ~180 MB/s accented Latin, 37–220 MB/s per corpus language, 71 MB/s worst case (three scripts + emoji per sentence). `[tool.uv] cache-keys` now include `rust/src/**/*.rs`, so `uv sync` rebuilds after Rust edits.
- 2026-12-21 — [T2] M2b: deferred to a later M2 PR: payload decoding as a severity booster (§3a stage 5), bidi stack balance (all embeddings/isolates stay Critical), StandardizedVariants for VS1–14.
- 2026-12-21 — [T2] M2c: vendored CLDR 46 `characters.json` for 83 locales (`rust/data/cldr/`, unmodified, Unicode License v3); a locale's expected characters = main + auxiliary + punctuation + numbers, in NFC and NFD, both cases, plus ASCII. Han/Hangul/Hiragana/Katakana are accepted whole rather than listed.
- 2026-12-21 — [T2] M2c: with `languages=`, a hidden character is legitimate only if an accepted locale lists it and its context rule holds (joiners between letters of a joining script, ZWSP in unspaced scripts, soft hyphen between letters, spaces anywhere). CLDR lists ZWNJ/ZWJ for Arabic too (auxiliary), so Arabic gets them; the earlier "fa yes, ar no" guess is dropped in favour of the data.
- 2026-12-21 — [T2] M2c: hidden characters V1-PLAN names but CLDR omits are added explicitly in `gen_tables.EXTRA`: NBSP + narrow NBSP for fr; soft hyphen for de, nl, da, sv, nb, fi, is, hu (compounding languages).
- 2026-12-21 — [T2] M2c: a word one accepted locale covers entirely is clean, unless it mixes scripts (§3b rule 3 — ASCII is in every locale, so coverage alone would excuse `сoк` with a Latin o). A foreign letter that an accepted locale lists (non-ASCII) is MIXED_SCRIPT rather than HOMOGLYPH. §3b rule 5 (`unexpected_script`, info, off by default) isn't implemented: it has no family ID and is off anyway.
- 2026-12-21 — [T2] M2c: `languages` is keyword-only on `scan` (approved examples use the keyword; relaxing it later doesn't break anyone); `fr-CA` falls back to `fr`; unknown names raise ValueError; a `str` raises TypeError (it would iterate as letters).
- 2026-12-21 — [T2] M2c: eval `--languages` passes `[sample.lang]` (None for emoji/code/mixed) and gates against its own `corpus/baseline-languages.json`; the default baseline is unchanged.
- 2026-12-21 — [T2] M2 leftovers: stage 5 payload decoding in Rust (`rust/src/payload.rs`): tags → ASCII, selector runs → UTF-8 bytes, WJ-framed ZWSP/ZWNJ bits → UTF-8, interlinear annotation text, ANSI-concealed (`ESC[8m`) and backspace-erased text. A payload that reads as words (≥ 4 chars, ≥ half letters, no controls) raises the hit's severity one level. No instruction keyword list: hidden readable text is the signal, and keyword lists are easy to dodge.
- 2026-12-21 — [T2] M2 leftovers: the decoded text goes in `Finding.message` (`…; hidden text: '…'`, first 120 characters) — no schema change (ADR-014 stays as is). A structured field would be a Type-1 schema addition; propose it with M4's report work if users need it.
- 2026-12-21 — [T2] M2 leftovers: bidi severity from a UAX#9-style stack per paragraph: overrides (LRO/RLO) and any opener/closer without its partner stay Critical; balanced embeddings and isolates are High. Detection is unchanged — only severity.
- 2026-12-21 — [T2] M2d: `sanitize` details under ADR-016 Q4: U+2028/2029 become `\n`; interlinear annotations and ANSI-concealed or backspaced text are revealed (markers removed, text kept) — what a reader sees and what a model reads end up the same; mixed-script letters with no look-alike stay. Homoglyphs are restored to the look-alike in the document's dominant script (ASCII for Latin).
- 2026-12-21 — [T2] M2d: property tests (idempotent, `sanitize(benign) == benign`, `scan(sanitize(x))` clean) use a seeded generator, not Hypothesis: no new dev dependency, and CLAUDE.md requires deterministic tests. Per-technique exact-restore floors are asserted over the corpus.
- 2026-12-21 — [T2] M2d: context rules step over hidden characters of another class to find a neighbour (a U+2061 between `❤` and its VS16 no longer makes the VS16 suspicious); same-class neighbours still count (two joiners stay suspicious). Eval: false positives down (ZERO_WIDTH 21 → 11, VS 2 → 0, HOMOGLYPH 5 → 2, SOFT_HYPHEN with languages 5 → 0); recall unchanged.
- 2026-12-21 — [T2] M2d: styled letters count as the script of the letter they imitate, and a Zalgo mark is judged against what its base becomes after sanitize — both found by the idempotence property.
- 2026-12-21 — [T2] M2d: every hidden character in `src/` and `tests/` is now a `\u` escape (10 files carried raw ones since M1); a test keeps it that way.
- 2026-12-21 — [T2] M3 split: M3a HTML loader + `scan_file` + HTML corpus (character-level families inside HTML); M3b HTML document-level families; M3c DOCX; M3d PDF — one PR each.
- 2026-12-21 — [T2] M3a: HTML is parsed with the stdlib `html.parser` (no dependency). Text of every element except `script`/`style`; inline elements join, block elements break with `\n`, so a word split by `<b>` or `<span>` stays one word. Comments, attributes and hidden-element semantics are M3b.
- 2026-12-21 — [T2] M3a: a finding in a file is located by code point offsets into the decoded *source* (an entity `&#x200B;` spans its 8 characters) and `Provenance(source_kind, node=<CSS-like element path>)` — the Loader mapping ADR-014 reserved `node` for; no schema change.
- 2026-12-21 — [T2] M3a: numeric character references decode as browsers do (HTML5 §13.2.5.80), not as `html.unescape`: noncharacters and controls are kept (unescape drops `&#xFFFE;`, which would hide it from the scan), 0x80–0x9F map through windows-1252.
- 2026-12-21 — [T2] M3a: files decode as UTF-8 (BOM dropped); undecodable bytes become lone surrogates, reported as `PT.INVIS.PRIVATE_USE` at their offset instead of failing the file. Charset sniffing is out of scope for 1.0.
- 2026-12-21 — [T2] M3a: HTML corpus = 8 hand-written pages (`corpus/benign-html/`) + every text technique applied to each page's first plain paragraph, spliced back with source-offset labels; half the pages (by seed) write the added hidden characters as numeric references. Appended to the manifest, so no existing sample changes. Eval passes `format=` to the detector for non-text samples; the default detector is `phantomtext.formats:scan_source`.
- 2026-12-21 — [T2] M3a: `&nbsp;` is flagged in HTML like any NBSP (en and de pages each show one benign finding, also with languages) — honest, and a `U+00A0` allowlist entry turns it off; revisit if real-world noise says so.
