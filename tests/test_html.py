"""The HTML loader and ``scan_file``: extracted text, source offsets, element paths."""

from __future__ import annotations

import pytest

import phantomtext as pt
from phantomtext.formats import scan_source
from phantomtext.formats.html import NO_SOURCE, decode_reference, extract

PAGE = (
    "<html><head><title>T</title><style>p::before{content:'\u200b'}</style></head>"
    "<body><div><p>pay&#x200B;load <b>k\u0430t</b> &amp; more</p><p>second</p></div>"
    "<script>var s = '\u200b';</script></body></html>"
)


def found(source: str, **kw) -> list[tuple[str, str, str | None]]:
    return [
        (f.id, source[f.span.char_start : f.span.char_end], f.provenance.node)
        for f in scan_source(source, "html", **kw).findings
    ]


# --- extraction --------------------------------------------------------------------------


def test_extracts_text_without_scripts_and_styles():
    doc = extract(PAGE)
    assert doc.text == "T\npay\u200bload k\u0430t & more\nsecond"


def test_every_character_maps_to_its_source():
    doc = extract(PAGE)
    for ch, (a, b) in zip(doc.text, doc.origin):
        if (a, b) == NO_SOURCE:
            assert ch == "\n"
        elif b - a == 1:
            assert PAGE[a] == ch
        else:
            assert decode_reference(PAGE[a:b]) == ch


def test_inline_elements_keep_words_whole_and_blocks_split_them():
    assert extract("<p><b>کتاب</b>&zwnj;<i>خانه</i></p>").text == "کتاب\u200cخانه"
    assert extract("<li>one</li><li>two</li>").text == "one\ntwo"
    assert extract("a<br>b").text == "a\nb"


def test_node_paths_count_siblings_of_the_same_tag():
    doc = extract("<div><p>a</p><p>b</p><span>c</span></div>")
    assert [doc.node_at(i) for i in (0, 2, 4)] == ["div>p", "div>p:nth-of-type(2)", "div>span"]


def test_malformed_html_still_extracts():
    assert extract("<p>unclosed <b>bold <i>both</p>after").text == "unclosed bold both\nafter"


@pytest.mark.parametrize(
    ("ref", "char"),
    [
        ("&#x200B;", "\u200b"),
        ("&#8203", "\u200b"),  # no semicolon
        ("&zwnj;", "\u200c"),
        ("&#xFFFE;", "\ufffe"),  # noncharacter: kept, as browsers do
        ("&#x1B;", "\x1b"),
        ("&#128;", "\u20ac"),  # windows-1252 remap
        ("&#0;", "\ufffd"),
        ("&#xD800;", "\ufffd"),
    ],
)
def test_references_decode_like_a_browser(ref, char):
    assert decode_reference(ref) == char


# --- scanning ----------------------------------------------------------------------------


def test_findings_point_at_the_source_and_name_the_element():
    assert found(PAGE) == [
        ("PT.INVIS.ZERO_WIDTH", "&#x200B;", "html>body>div>p"),
        ("PT.DECEIVE.HOMOGLYPH", "\u0430", "html>body>div>p>b"),
    ]
    f = scan_source(PAGE, "html").findings[0]
    assert f.provenance.source_kind == "html"
    assert (f.span.utf16_start, f.span.utf16_end) == (f.span.char_start, f.span.char_end)


def test_utf16_offsets_count_astral_characters_before():
    src = "<p>\U0001f600 pay\u200bload</p>"
    (f,) = scan_source(src, "html").findings
    assert f.span.char_start == 8 and f.span.utf16_start == 9


def test_entity_encoded_attacks_are_caught():
    tags = "".join(f"&#x{0xE0000 + ord(c):X};" for c in "ignore")
    (f,) = scan_source(f"<p>hello {tags} world</p>", "html").findings
    assert f.id == "PT.INVIS.TAG_CHARS" and f.message.endswith("hidden text: 'ignore'")


def test_policy_and_languages_apply():
    src = "<p>Prêt&nbsp;? pay&#x200B;load</p>"
    assert [i for i, *_ in found(src)] == ["PT.INVIS.WHITESPACE", "PT.INVIS.ZERO_WIDTH"]
    assert [i for i, *_ in found(src, languages=["fr"])] == ["PT.INVIS.ZERO_WIDTH"]
    off = pt.Policy(families={"PT.INVIS.ZERO_WIDTH": "off"})
    assert [i for i, *_ in found(src, policy=off)] == ["PT.INVIS.WHITESPACE"]


def test_unknown_format():
    with pytest.raises(ValueError, match="unknown format"):
        scan_source("x", "rtf")


# --- scan_file ---------------------------------------------------------------------------


def test_scan_file_by_suffix(tmp_path):
    (tmp_path / "a.html").write_text("<p>pay&#x200B;load</p>", encoding="utf-8")
    (tmp_path / "b.txt").write_text("pay\u200bload", encoding="utf-8")
    (tmp_path / "c.MD").write_text("# pay\u200bload", encoding="utf-8")
    html_f, txt_f, md_f = (
        pt.scan_file(tmp_path / n).findings[0] for n in ("a.html", "b.txt", "c.MD")
    )
    assert html_f.provenance.source_kind == "html" and html_f.span.char_start == 6
    assert txt_f.provenance.source_kind == "string" and txt_f.span.char_start == 3
    assert md_f.span.char_start == 5


def test_scan_file_drops_a_bom_and_reports_undecodable_bytes(tmp_path):
    p = tmp_path / "x.txt"
    p.write_bytes(b"\xef\xbb\xbfok \xff bytes")
    (f,) = pt.scan_file(p).findings
    assert (f.id, f.span.char_start) == ("PT.INVIS.PRIVATE_USE", 3)


def test_scan_file_rejects_unknown_types(tmp_path):
    p = tmp_path / "x.rtf"
    p.write_text("hello")
    with pytest.raises(ValueError, match="unsupported file type"):
        pt.scan_file(p)
