"""The docs site's generated pages match what they are generated from."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _matrix_tool():
    spec = importlib.util.spec_from_file_location(
        "detection_matrix", ROOT / "docs" / "tools" / "detection_matrix.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_detection_matrix_is_current():
    tool = _matrix_tool()
    assert tool.PAGE.read_text() == tool.build(), (
        "docs/detection-matrix.md is stale: run uv run --no-sync python docs/tools/detection_matrix.py"
    )


def test_detection_matrix_lists_every_family():
    from phantomtext.core.families import ALL

    page = (ROOT / "docs" / "detection-matrix.md").read_text()
    assert all(f"`{fam}`" in page for fam in ALL)


def test_nav_pages_exist():
    nav = [
        line.split(":", 1)[1].strip()
        for line in (ROOT / "mkdocs.yml").read_text().splitlines()
        if line.startswith("  - ") and line.rstrip().endswith(".md")
    ]
    assert nav and all((ROOT / "docs" / page).is_file() for page in nav)
