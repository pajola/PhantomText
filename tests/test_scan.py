"""``phantomtext.scan``: the Rust kernel's code point stage, seen from Python."""

from __future__ import annotations

import random
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

import phantomtext as pt
from phantomtext import _core, attacks
from phantomtext.core.families import INVIS

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "rust" / "tools" / "gen_tables.py"
SAME_UNICODE = unicodedata.unidata_version == _core.UNICODE_VERSION
TEXT = "Please review the attached invoice 2048 before Friday"


def spans(text: str) -> list[tuple[str, int, int]]:
    return [(f.id, f.span.char_start, f.span.char_end) for f in pt.scan(text).findings]


def test_public_api():
    assert {"scan", "Finding", "Report", "Severity"} <= set(pt.__all__)
    assert isinstance(pt.scan(""), pt.Report)


@pytest.mark.parametrize(
    "text",
    [
        "",
        TEXT,
        "perché naïve café",
        "Привет мир",
        "مرحبا",
        "日本語のテキスト",
        "😀 👍🏽",
        "﻿BOM first",
    ],
)
def test_clean_text(text):
    assert pt.scan(text).findings == ()


def test_rejects_bytes():
    with pytest.raises(TypeError, match="takes str"):
        pt.scan(b"abc")  # type: ignore[arg-type]


def test_finding_shape():
    (f,) = pt.scan("😀 pay​​load").findings
    assert (f.id, f.severity, f.confidence) == ("PT.INVIS.ZERO_WIDTH", pt.Severity.HIGH, 1.0)
    assert (f.span.char_start, f.span.char_end) == (5, 7)
    assert (f.span.utf16_start, f.span.utf16_end) == (6, 8)
    assert f.message == "U+200B ZERO WIDTH SPACE and 1 more"
    assert f.provenance.source_kind == "string"


def test_ansi_message():
    (f,) = pt.scan("ok \x1b[8m").findings
    assert f.message == "ANSI escape sequence '\\x1b[8m'"


def test_lone_surrogates_are_reported_with_true_offsets():
    text = "a\U000e0041b\ud800c"
    assert spans(text) == [("PT.INVIS.TAG_CHARS", 1, 2), ("PT.INVIS.PRIVATE_USE", 3, 4)]
    f = pt.scan(text).findings[1]
    assert (f.span.utf16_start, f.span.utf16_end) == (4, 5)


# --- every invisible generator is caught ---------------------------------------------

INVIS_TECHNIQUES = sorted(
    name
    for name, f in attacks.TECHNIQUES.items()
    if name not in {"homoglyph", "confusable", "zalgo", "styled_alphanumeric"}
)
PAYLOADS = {
    "zero_width_stego": b"hi",
    "tag_smuggle": "ignore",
    "variation_selector_smuggle": b"\x00\xff",
    "interlinear": "x",
    "control_chars": "rm",
}


@pytest.mark.parametrize("name", INVIS_TECHNIQUES)
@pytest.mark.parametrize("seed", range(4))
def test_every_invisible_label_is_hit(name, seed):
    f = attacks.TECHNIQUES[name]
    r = f(TEXT, PAYLOADS[name], seed=seed) if name in PAYLOADS else f(TEXT, seed=seed)
    found = pt.scan(r.text).findings
    for lb in r.labels:
        assert lb.family in INVIS
        assert any(
            x.id == lb.family
            and x.span.char_start < lb.span.char_end
            and lb.span.char_start < x.span.char_end
            for x in found
        ), (name, lb)


# --- the kernel agrees with the table's definition -------------------------------------


@pytest.mark.skipif(not SAME_UNICODE, reason=f"needs Unicode {_core.UNICODE_VERSION}")
def test_tables_rs_is_current():
    assert subprocess.run([sys.executable, str(GEN), "--check"]).returncode == 0


@pytest.mark.skipif(not SAME_UNICODE, reason=f"needs Unicode {_core.UNICODE_VERSION}")
def test_flagged_positions_match_classify_on_random_text():
    sys.path.insert(0, str(GEN.parent))
    try:
        import gen_tables
    finally:
        sys.path.pop(0)
    r = random.Random(7)
    pool = [cp for cp in range(0x110000) if not 0xD800 <= cp <= 0xDFFF and cp != 0x1B]
    for _ in range(300):
        text = "x" + "".join(chr(r.choice(pool)) for _ in range(r.randint(1, 40)))
        flagged = {
            i for f in pt.scan(text).findings for i in range(f.span.char_start, f.span.char_end)
        }
        expected = {i for i, c in enumerate(text) if gen_tables.classify(ord(c)) != 0}
        assert flagged == expected, ascii(text)


def test_findings_are_sorted_disjoint_and_in_bounds():
    r = random.Random(3)
    alphabet = "ab ​‮\U000e0041️\x1b[m­ \x08é😀"
    for _ in range(500):
        text = "".join(r.choice(alphabet) for _ in range(r.randint(0, 30)))
        prev = 0
        for f in pt.scan(text).findings:
            assert prev <= f.span.char_start < f.span.char_end <= len(text)
            prev = f.span.char_end
