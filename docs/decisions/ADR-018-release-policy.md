# ADR-018 — Versioning, releases and support (M5 gate)

- **Status:** Accepted (2026-12-21); supersedes ADR-015 decision 3's "removed in 1.1"
- **Deciders:** Luca (maintainer), assistant
- **Plan:** `docs/roadmap/V1-PLAN.md` §6 (M5)

## Context

1.0 is a promise to users and to their CI pipelines. CLAUDE.md lists versioning and packaging policy as
one-way doors. Four questions.

## Q1 — What 1.x promises

| Option | Meaning |
|---|---|
| **A (rec.)** | SemVer. The **stable surface** is: names in `phantomtext.__all__` and `phantomtext.attacks`, CLI commands/flags/exit codes, the report JSON/SARIF schema (additive changes only, versioned), family IDs, config keys. **Detection results are not frozen**: new detections, fewer false positives and severity tuning ship in minor releases, each with its eval numbers in the changelog; CI users pin a minor (`~=1.2.0`) to freeze results. |
| B | SemVer, and any change that adds findings on existing input waits for a major. |
| C | CalVer (`2027.1`), no compatibility promise beyond "read the changelog". |

A lets the detector keep improving (the reason it exists) without breaking code. **Reverse:** loosening
after 1.0 breaks trust; tightening is free.

## Q2 — How a release reaches PyPI

| Option | Meaning |
|---|---|
| **A (rec.)** | Push a tag `vX.Y.Z` → the existing CI builds the 7 wheels + sdist → a `release` job publishes with **PyPI trusted publishing** (no tokens stored anywhere), behind a GitHub environment `pypi` that **waits for your approval click**. You configure the publisher on PyPI once. `1.0.0rc1` first; `1.0.0` when no blocking issue for two weeks. |
| B | You run `uv publish` from your machine with a PyPI token. |
| C | As A, but every tag goes to TestPyPI first and PyPI needs a second tag. |

**Reverse:** cheap to change the mechanism; the approval gate is what matters.

## Q3 — Support window

| Option | Meaning |
|---|---|
| **A (rec.)** | Each CPython version is supported until its upstream end of life; dropping one happens in a minor release, announced one minor ahead. Wheels: the 7 targets CI builds today. Rust MSRV may rise in a minor (only source builds notice). |
| B | Python versions are only dropped in a major. |
| C | Support the newest three CPython versions only. |

**Reverse:** widening is free; narrowing early breaks installs.

## Q4 — The 0.1 API (`phantomtext.legacy`)

ADR-015 said "removed in 1.1". Under Q1-A that's a breaking change in a minor, which SemVer forbids.

| Option | Meaning |
|---|---|
| **A (rec.)** | **Drop `phantomtext.legacy` in 1.0.0** (and the `legacy` extra and its dependencies). 1.0 is a major version: the break belongs there. Users of the paper's API pin `phantomtext==0.1.1`, which stays on PyPI and tagged `v0.1.1`. |
| B | Keep it through all of 1.x with its DeprecationWarning; remove in 2.0. |
| C | Keep ADR-015's plan (remove in 1.1) as a documented exception to SemVer. |

**Reverse:** removing is one-way; keeping is reversible until 1.0 ships.

## Decision (2026-12-21)

All four as recommended:

1. SemVer. Stable surface: `phantomtext.__all__`, `phantomtext.attacks`, CLI commands/flags/exit codes,
   report JSON/SARIF schema (additive, versioned), family IDs, config keys. Detection results improve in
   minor releases, each with eval numbers in the changelog.
2. Tag `vX.Y.Z` → CI builds wheels + sdist → PyPI trusted publishing behind a `pypi` GitHub environment
   that needs the maintainer's approval. `1.0.0rc1` first, `1.0.0` after two quiet weeks.
3. CPython versions supported until upstream EOL; dropped in a minor, announced a minor ahead.
4. `phantomtext.legacy`, the `legacy` extra and its dependencies are removed in 1.0.0; `0.1.1` stays on
   PyPI for the paper's API.

## Consequences

- One-time setup by the maintainer: a trusted publisher on PyPI for this repository and workflow, and a
  `pypi` environment with required reviewers in the GitHub repository settings.
- `CHANGELOG.md` gains an "Detection" section per release with the eval baseline's P/R.
