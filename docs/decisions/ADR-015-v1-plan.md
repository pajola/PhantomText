# ADR-015 — 1.0 plan: Rust core, Python floor, legacy API, public API shape

- **Status:** Accepted (2026-12-21)
- **Deciders:** Luca (maintainer), assistant
- **Plan:** `docs/roadmap/V1-PLAN.md`

## Context

The 1.0 plan (V1-PLAN §8) gated four one-way doors. This ADR records them. The plan replaces the seasons in
`ROADMAP.md` with milestones M0–M5.

## Decision

1. **Rust core via PyO3/maturin.** The text kernel (every character-level family, the sanitizer, UTS#39
   skeleton and script resolution) is a Rust crate exposed to Python. Not Go, and not pure Python. The
   project ships no pure-Python fallback. Supersedes the "decide later" in ROADMAP ARC-305.
2. **Python ≥ 3.11, `pypdfium2` for PDF.** PyPDF2 and reportlab leave the runtime dependencies. The writers
   that need reportlab move to an `[attacks]` extra.
3. **0.1 API moves to `phantomtext.legacy`** with a `DeprecationWarning`, and is removed in 1.1.
   *(Amended by ADR-018: removed in 1.0.0 instead — SemVer puts the break in the major.)*
4. **Public API shape:** `scan`, `scan_file`, `scan_paths`, `sanitize`, `sanitize_file`, `Policy`, `Finding`,
   `Report`, `Severity`, and `attacks.*`, as in V1-PLAN §6. This adds the new family IDs
   `PT.INVIS.CONTROL_CHAR`, `PT.INVIS.PRIVATE_USE` and `PT.DOC.OCCLUDED`. CLDR exemplar sets are vendored
   offline for language acceptance (V1-PLAN §3b).

## Consequences

- Building from the sdist requires a Rust toolchain. Wheels cover manylinux/musllinux x86_64+aarch64, macOS
  arm64+x86_64 and Windows x64.
- One implementation to keep correct. The cost is that contributors need Rust for core changes.
- The new IDs match the ADR-014 format check (`PT\.[A-Z]+\.[A-Z_]+`), so the schema is unchanged.

## Reversal cost

1 is high after M2 (it means a kernel rewrite). 2 and 3 are low before 1.0. 4 is frozen at `1.0.0`.
