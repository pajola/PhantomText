# HANDOFF — Live project state

The living state file. **Read this first** at the start of every session; **update it** at the end of every session.

⚠️ **Do not trust this file on sight.** It has drifted before. Run Step 0 of the session loop in `CLAUDE.md`
and reconcile against `git log`, `git status` and `gh pr list`. If this file disagrees with the repo, the repo
is right — correct this file first, say so, then continue.

---

## Current position *(verified 2026-12-21)*
- **Plan:** `V1-PLAN.md`, milestones M0–M5 (ADR-015). Seasons/arcs in `ROADMAP.md` are superseded.
- **Milestone:** M5 — 1.0.0. M0–M4 and M5a merged (#14–#30). M5b (docs site, `1.0.0rc1`) on `m5/docs`, PR open.
- **Next release target:** 1.0.0rc1 — the tag is the maintainer's, after the one-time setup in `RELEASING.md`.
- **Review queue:** 1 (M5b) — at cap.

## >>> START HERE (next session)
1. Step 0 verification (`CLAUDE.md`). Rust is needed: `export PATH="$HOME/.cargo/bin:$PATH"`.
2. If the M5b PR is still open, don't open another arc (review cap). Make the review cheap instead.
3. **Harden before tagging rc1** (maintainer's decision, 2026-12-22). Part 1, reliability, is on
   `hardening/reliability`, stacked on `m5/docs`; its PR opens once #31 is merged. Part 2, coverage, is next.
   Evasions confirmed by probing; each needs corpus samples (positive and benign) before the fix:
   - HTML: descendant and attribute selectors, `var()`, `hsl()`, `font:` shorthand, `font-size:1px`,
     near-zero opacity, `filter`, `transform`, `max-height:0`, negative margins, zero-size SVG,
     `<font color>`, `aria-hidden`, `<noscript>`, `srcdoc`, `::before{content}`; HTML inside Markdown.
   - DOCX: theme colours, `w:w` scaling, off-page frames, alt text, field codes.
   - PDF: text shrunk by the matrix or `Tz`, near-zero alpha, clipping, covered text, dark on dark, hidden
     layers, form fields, XMP. Rendering the page (`formats/pdf.py`, `_Rendered`) can settle most of them.
   - Text: U+2800, U+17B4/5, U+1D159, enclosed letters, whole-script look-alike words.
   Record what stays missed on the docs' Formats page.

## Git state *(verified 2026-12-21)*
- `main` @ `113d4ff` — plan (#14), M0 (#15), M1a–c (#16–#18), M2a–d (#19–#23), M3a–e (#24–#28), M4 (#29), M5a (#30); CI green.
- Suite: 1666 passed, 6 skipped (legacy tests removed) on Python 3.12 (the table tests run on 3.14 only); 40 Rust tests; ruff, mypy, clippy clean.

## Done
- 2026-08-03 — ARC-001 (governance) + ARC-002 (src layout / hygiene). *(#1, #3)*
- 2026-08-04 — ARC-003: Hatchling PEP 621 build, tooling, CI, pre-commit. ADR-006. *(#4)*
- 2026-08-04 — ARC-004: offline deterministic pytest baseline; Season 0 complete. *(#5)*
- 2026-08-04 — ARC-101: unified `core/base.py`; 8 techniques migrated. ADR-007. *(#6)*
- 2026-08-05 — ARC-102: vendored UTS#39 table; `requests` dropped; library fully offline. ADR-008. *(#7)*
- **2026-09-10 — Project re-cut.** Root cause of the five-week stall diagnosed and fixed in governance
  (ADR-010), roadmap re-cut detection-first (ADR-011), clean-room core adopted (ADR-012), ARC-103 superseded
  (ADR-009). Season 1 closed early: ARC-101/102 delivered, ARC-103–106 superseded.
- **2026-09-11 — ARC-201: threat taxonomy.** `docs/spec/TAXONOMY.md` — 21 families (`PT.INVIS.*`
  ×8, `PT.DECEIVE.*` ×5, `PT.DOC.*` ×8), each with a legitimate-use note, severity, detectability,
  and citations. ADR-013 (family ID scheme). An initial `PT.DOC.*` draft of 16 IDs was reviewed and
  collapsed to 8 (DECISION-LOG). *(#10)*
- **2026-09-11 — ARC-202: Finding/Report schema.** `src/phantomtext/core/report.py` — `Finding`,
  `Report`, `Span`, `Provenance`, `Severity`; JSON round-trip; SARIF 2.1.0 export. ADR-014 (D1–D4).
  Not re-exported from `phantomtext` (public API shape is ARC-301). Implementation dropped the
  planned `slots=True` after it hit a real CPython bug combined with `frozen=True` — logged as a
  Type-2 amendment, not re-gated. *(#11)*

- **2026-12-21 — V1 plan (#14).** `V1-PLAN.md` + ADR-015: Rust core, Python ≥ 3.11, 24 family IDs, API shape.
- **2026-12-21 — M0 (#15).** maturin/PyO3 kernel skeleton, 0.1 code moved to `phantomtext.legacy`, wheel CI.
- **2026-12-21 — M1a (#16).** `phantomtext.attacks`: 15 seeded generators with exact labels.
- **2026-12-21 — M1b (#17).** Corpus: 19 languages, 619 samples, committed manifest with drift test.
- **2026-12-21 — M1c (#18).** `phantomtext.eval`: P/R/F1 per family, committed baseline, CI gate. M1 done.
- **2026-12-21 — M2a (#19).** Rust code point stage + `pt.scan`; every `PT.INVIS.*` family at 100% recall.
- **2026-12-21 — M2b (#20).** Legitimate-use guards + every `PT.DECEIVE.*` family; P 96.3% / R 99.1%.
- **2026-12-21 — M2c (#21).** `scan(text, languages=[...])`, 83 CLDR locales; 0/60 benign flagged with languages.
- **2026-12-21 — M2 leftovers (#22).** Hidden payloads decoded and quoted in messages; bidi severity by balance.
- **2026-12-21 — M2d (#23).** ADR-016: `Policy` (no presets), config discovery, `sanitize`. M2 done.
- **2026-12-21 — M3a (#24).** HTML loader, `scan_file`, HTML corpus.
- **2026-12-21 — M3b (#25).** HTML document-level families + generators; legit hidden UI reported Low.
- **2026-12-21 — M3c (#26).** DOCX: hidden runs, tiny fonts, camouflage, comments/deletions/properties.
- **2026-12-21 — M3d (#27).** PDF via pypdfium2; OCR layers over images reported Low.
- **2026-12-21 — M3e (#28).** `sanitize_file` for text, Markdown, HTML, DOCX. M3 done.
- **2026-12-21 — M4 (#29).** ADR-017: `Report.source`, `scan_paths`, the `phantomtext` CLI.
- **2026-12-21 — M5a (#30).** ADR-018: 0.1 API removed, release pipeline, CHANGELOG, README.
- **2026-12-21 — M5b (PR open).** mkdocs site, generated detection matrix with drift test, Pages deploy, `1.0.0rc1`.

## Next steps
1. M5b review + merge (enable Pages first, see below).
2. Hardening parts 1 and 2 (START HERE §3).
3. Maintainer: one-time setup in RELEASING.md, then `git tag v1.0.0rc1 && git push origin v1.0.0rc1`.
4. `1.0.0` after two quiet weeks.

## Open questions / awaiting maintainer
- M5b PR review. Before merging: *Settings → Pages → Source: GitHub Actions*, or the `docs-deploy` job fails on `main`.
- Before the first release: the one-time setup in RELEASING.md (PyPI trusted publisher, `pypi` environment).

## Post-mortem: why the project stalled 2026-08-05 → 2026-09-10
Recorded here so a future session does not recreate the conditions.

1. **An untiered sign-off rule.** Every decision, however reversible, needed the maintainer. ARC-103 accumulated
   eight of them into a single gate that required one contiguous block of attention. It never came. → ADR-010
   splits decisions into one-way and two-way doors and caps a gate at four.
2. **Sessions ended blocked.** Four arcs sat "done, awaiting review" simultaneously. Every possible next action
   required the maintainer, so a fresh session had nothing it could legally start. → ADR-010 requires every
   session to end on a task that needs no maintainer action, and caps the review queue at one.
3. **The state file drifted.** This file instructed a session to push and open a PR for `arc/102`, which was
   already merged into `main`. A state file that lies costs more than no state file. → Step 0 of the session
   loop now verifies HANDOFF against the repo before acting on it.

## Key findings from the 0.1.1 audit (now corpus test cases, not bugs to patch)
Under the clean-room decision (ADR-012) these are no longer fixes to make — they are regressions the new core
must never reintroduce, and each should become a test:
- Two duplicate `AttackBase` classes with incompatible signatures. *(fixed in ARC-101)*
- `ContentInjector.inject()` a stub; real injection elsewhere with a different API.
- `FileSanitizer.sanitize_file()` was `pass` — advertised but non-functional.
- `HomoglyphText` fetched unicode.org at runtime on every instantiation. *(fixed in ARC-102)*
- Off-by-one in zero-width RNG: `randint(0, n-1)` never picks the last symbol.
- Injection `check()` methods were `pass` → scanner blind to injection.
- `obfuscate()` accepted `"markdown"` with no obfuscator behind it → crash.
- `.txt` handler existed but was never wired up.
