# HANDOFF — Live project state

The living state file. **Read this first** at the start of every session; **update it** at the end of every session.

⚠️ **Do not trust this file on sight.** It has drifted before. Run Step 0 of the session loop in `CLAUDE.md`
and reconcile against `git log`, `git status` and `gh pr list`. If this file disagrees with the repo, the repo
is right — correct this file first, say so, then continue.

---

## Current position *(verified 2026-12-21)*
- **Plan:** `V1-PLAN.md`, milestones M0–M5 (ADR-015). Seasons/arcs in `ROADMAP.md` are superseded.
- **Milestone:** M2 — Text kernel, split M2a–M2d (V1-PLAN §6). M2a on `m2/text-kernel`, PR open.
- **Next release target:** 0.3.0 (end of M2). 0.2.0a2 was skipped by choice.
- **Review queue:** 1 (M2a) — at cap.

## >>> START HERE (next session)
1. Step 0 verification (`CLAUDE.md`). Rust is needed: `export PATH="$HOME/.cargo/bin:$PATH"`.
2. If the M2a PR is still open, don't start M2b code (review cap). Make the review cheap instead.
3. Otherwise start **M2b — sequence checks + `PT.DECEIVE.*`** (V1-PLAN §3a stage 3, §4): emoji ZWJ /
   VS15-16 / subdivision-flag tag sequences, IVS after CJK, Indic ZWNJ/ZWJ, bidi balance, payload decoding
   as a severity booster; then zalgo, styled alphanumerics, homoglyph/confusable. Needs vendored
   `emoji-data`/`StandardizedVariants`-style data: extend `rust/tools/gen_tables.py` (Python 3.14 has
   `unicodedata` but no emoji properties, so that data must be vendored — check before assuming).
   Grade with `python -m phantomtext.eval`; `--update` the baseline in the same PR.
4. M2d needs a Type-1 gate (config file format) — draft it during M2c so it isn't blocking.

## Git state *(verified 2026-12-21)*
- `main` @ `003614e` — plan (#14), M0 (#15), M1a (#16), M1b (#17), M1c (#18). No stale branches.
- Suite: 661 passed, 2 skipped on Python 3.12 (the table-drift tests run on 3.14 only); ruff, mypy, clippy clean.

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

## Next steps
1. M2a review + merge.
2. M2b — sequence checks + `PT.DECEIVE.*` (see START HERE).

## Open questions / awaiting maintainer
- M2a PR review. Nothing else is blocked on the maintainer.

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
