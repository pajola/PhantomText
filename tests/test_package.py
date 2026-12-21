"""Package surface: the 1.0 names only, 0.1 names forward to legacy, kernel loads."""

from __future__ import annotations

import importlib

import pytest

import phantomtext


def test_top_level_exports_no_legacy_names():
    assert sorted(phantomtext.__all__) == ["Finding", "Report", "Severity", "scan"]


def test_legacy_names_forward_with_deprecation():
    import phantomtext.legacy as legacy

    with pytest.warns(DeprecationWarning, match="removed in 1.1"):
        importlib.reload(legacy)
    assert phantomtext.FileScanner is legacy.FileScanner


def test_unknown_attribute_raises():
    with pytest.raises(AttributeError):
        phantomtext.does_not_exist  # noqa: B018


def test_kernel_ascii_fast_path():
    from phantomtext import _core

    assert _core.KERNEL_VERSION
    assert _core.is_plain_ascii("attack at dawn\n")
    assert not _core.is_plain_ascii("pay​load")
    assert not _core.is_plain_ascii("\x1b[8mhidden")
