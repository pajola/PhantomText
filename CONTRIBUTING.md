# Contributing

Thanks for helping. Issues and pull requests are welcome.

## Setup

Building needs a Rust toolchain ([rustup](https://rustup.rs)) and [uv](https://docs.astral.sh/uv/):

```bash
uv sync --extra dev
uv run --no-sync pytest
cargo test --manifest-path rust/Cargo.toml
uv run --no-sync ruff check . && uv run --no-sync ruff format --check . && uv run --no-sync mypy src/phantomtext
```

Docs: `uv sync --group docs && uv run --no-sync mkdocs serve`.

## Rules that keep the detector honest

- **No detection change without ground truth.** A new or changed check comes with corpus samples:
  positives it must catch and benign text it must not flag (`corpus/`, then
  `python -m phantomtext.corpus build`).
- **No silent regressions.** `phantomtext eval --check` (and `--languages`) must pass; if scores
  improve, update the baselines with `--update` and regenerate `docs/detection-matrix.md`
  (`python docs/tools/detection_matrix.py`).
- **No raw hidden characters in source.** Write `"\u200b"`, not the character; a test enforces it.
- **Offline and deterministic.** No network at runtime or in tests; seeded randomness.

Public API, report schema, family IDs and dependencies are decided in ADRs (`docs/decisions/`); open
an issue before changing them. How the project is run is in [CLAUDE.md](CLAUDE.md).
