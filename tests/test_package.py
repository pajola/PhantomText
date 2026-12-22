"""Package surface: the 1.0 names only, the 0.1 API gone with a pointer, kernel loads."""

from __future__ import annotations

import importlib

import pytest

import phantomtext


def test_top_level_exports():
    assert sorted(phantomtext.__all__) == [
        "Finding", "Policy", "Report", "Severity", "sanitize", "sanitize_file", "scan", "scan_file",
        "scan_paths",
    ]  # fmt: skip


def test_the_0_1_api_is_gone_with_a_pointer():
    with pytest.raises(AttributeError, match="phantomtext==0.1.1"):
        phantomtext.FileScanner  # noqa: B018
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("phantomtext.legacy")


def test_unknown_attribute_raises():
    with pytest.raises(AttributeError):
        phantomtext.does_not_exist  # noqa: B018


def test_kernel_ascii_fast_path():
    from phantomtext import _core

    assert _core.KERNEL_VERSION
    assert _core.is_plain_ascii("attack at dawn\n")
    assert not _core.is_plain_ascii("pay\u200bload")
    assert not _core.is_plain_ascii("\x1b[8mhidden")


def test_source_has_no_raw_hidden_characters():
    """The repo practices what it preaches: every hidden character in code is an escape."""
    from pathlib import Path

    from phantomtext.corpus import is_hidden

    root = Path(__file__).resolve().parents[1]
    files = [
        *root.glob("src/phantomtext/**/*.py"),
        *root.glob("tests/*.py"),
        *root.glob("rust/**/*.rs"),
        *root.glob("docs/*.md"),
        *root.glob("docs/tools/*.py"),
        *root.glob("*.md"),
    ]
    bad = {
        str(p.relative_to(root)): sorted(
            {hex(ord(c)) for c in p.read_text("utf-8") if is_hidden(c) and c != "\n"}
        )
        for p in files
    }
    assert not {k: v for k, v in bad.items() if v}
