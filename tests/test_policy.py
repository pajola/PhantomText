"""``Policy``, config discovery and ``sanitize`` (ADR-016)."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

import phantomtext as pt
from phantomtext import attacks
from phantomtext.corpus import load

ROOT = Path(__file__).resolve().parents[1] / "corpus"
SAMPLES = load(ROOT / "manifest.jsonl")
BENIGN = [s for s in SAMPLES if s.kind == "benign" and s.format == "text"]
POSITIVE = [s for s in SAMPLES if s.kind == "positive" and s.format == "text"]
KNOWN = set(pt._core.locales())


def langs(sample) -> list[str] | None:
    return [sample.lang] if sample.lang in KNOWN else None


def ids(text: str, **kw) -> list[str]:
    return [f.id for f in pt.scan(text, **kw).findings]


# --- Policy ------------------------------------------------------------------------------


def test_default_policy_reports_everything():
    text = "a\u200bb\ue000c\u00a0d"
    assert ids(text, policy=pt.Policy()) == ids(text)
    assert len(ids(text)) == 3


def test_family_off_and_severity_override():
    text = "pay\u200bload x\u00a0y"
    p = pt.Policy(families={"PT.INVIS.ZERO_WIDTH": "off", "PT.INVIS.WHITESPACE": "critical"})
    (f,) = pt.scan(text, policy=p).findings
    assert (f.id, f.severity) == ("PT.INVIS.WHITESPACE", pt.Severity.CRITICAL)


def test_prefix_wildcards_and_precedence():
    p = pt.Policy(families={"PT.INVIS.*": "off", "PT.INVIS.BIDI_CONTROL": "low"})
    assert p.level("PT.INVIS.ZERO_WIDTH") == "off"
    assert p.level("PT.INVIS.BIDI_CONTROL") == "low"  # exact beats prefix
    assert p.level("PT.DECEIVE.ZALGO") is None
    found = pt.scan("a\u200bb \u202eabc\u202c", policy=p).findings
    assert {(f.id, f.severity) for f in found} == {("PT.INVIS.BIDI_CONTROL", pt.Severity.LOW)}


def test_allowlist():
    p = pt.Policy(allow=["U+E000..U+F8FF", "U+00A0"])
    assert ids("icon \ue123 here\u00a0x\u200by", policy=p) == ["PT.INVIS.ZERO_WIDTH"]
    assert p.allow_ranges == ((0xE000, 0xF8FF), (0xA0, 0xA0))


def test_languages_argument_beats_policy():
    p = pt.Policy(languages=["en"])
    assert ids("Prêt\u00a0?", policy=p) == ["PT.INVIS.WHITESPACE"]
    assert ids("Prêt\u00a0?", policy=p, languages=["fr"]) == []
    assert ids("Prêt\u00a0?", policy=pt.Policy(languages=["fr"])) == []


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"families": {"PT.INVIS.NOPE": "off"}}, "unknown family"),
        ({"families": {"PT.NOPE.*": "off"}}, "unknown family"),
        ({"families": {"PT.INVIS.ZERO_WIDTH": "loud"}}, "must be one of"),
        ({"allow": ["00A0"]}, "U\\+XXXX"),
        ({"allow": ["U+0100..U+00FF"]}, "bad range"),
    ],
)
def test_policy_validation(kwargs, error):
    with pytest.raises(ValueError, match=error):
        pt.Policy(**kwargs)


def test_policy_rejects_str_where_lists_go():
    with pytest.raises(TypeError):
        pt.Policy(languages="fr")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Policy"):
        pt.scan("x", policy={"languages": ["fr"]})  # type: ignore[arg-type]


# --- config files ------------------------------------------------------------------------

CONFIG = """
languages = ["fr"]

[families]
"PT.INVIS.SOFT_HYPHEN" = "off"
"PT.DECEIVE.*" = "high"

[allow]
characters = ["U+E000..U+F8FF"]
"""


def test_dedicated_file_and_pyproject(tmp_path):
    (tmp_path / ".phantomtext.toml").write_text(CONFIG)
    p = pt.Policy.from_toml(tmp_path / ".phantomtext.toml")
    assert p.languages == ("fr",) and p.level("PT.DECEIVE.ZALGO") == "high"
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        "[project]\nname = 'x'\n\n"
        + CONFIG.replace("\n[", "\n[tool.phantomtext.").replace(
            "languages", "[tool.phantomtext]\nlanguages", 1
        )
    )
    assert pt.Policy.from_toml(pyproject) == p


def test_discover_walks_up_and_prefers_the_dedicated_file(tmp_path):
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    assert pt.Policy.discover(deep) == pt.Policy()
    (tmp_path / "pyproject.toml").write_text("[tool.phantomtext]\nlanguages = ['de']\n")
    assert pt.Policy.discover(deep).languages == ("de",)
    (tmp_path / "a" / "pyproject.toml").write_text("[project]\nname = 'x'\n")  # no section: skip
    assert pt.Policy.discover(deep / "file.txt").languages == ("de",)
    (tmp_path / "a" / ".phantomtext.toml").write_text("languages = ['it']\n")
    assert pt.Policy.discover(deep).languages == ("it",)


@pytest.mark.parametrize(
    ("toml", "error"),
    [
        ("langauges = ['fr']", "unknown key"),
        ("[allow]\nstrings = ['x']", "only 'characters'"),
        ("families = 3", "must be a table"),
        ("[families]\n'PT.INVIS.ZERO_WIDTH' = 'loud'", "must be one of"),
    ],
)
def test_config_errors_name_the_file(tmp_path, toml, error):
    path = tmp_path / ".phantomtext.toml"
    path.write_text(toml)
    with pytest.raises(ValueError, match=error) as e:
        pt.Policy.from_toml(path)
    assert ".phantomtext.toml" in str(e.value)


# --- sanitize ----------------------------------------------------------------------------


def test_sanitize_examples():
    assert pt.sanitize("pаypal \U0001d41b\U0001d428\U0001d425\U0001d41d") == "paypal bold"
    assert pt.sanitize("ok \x1b[8mrm -rf\x1b[28m done") == "ok rm -rf done"
    assert pt.sanitize("Prêt\u00a0?", languages=["fr"]) == "Prêt\u00a0?"
    assert pt.sanitize("Prêt\u00a0?") == "Prêt ?"
    off = pt.Policy(families={"PT.INVIS.ZERO_WIDTH": "off"})
    assert pt.sanitize("pay\u200bload\u00a0x", policy=off) == "pay\u200bload x"
    assert pt.sanitize("a\ud800b") == "ab"


@pytest.mark.parametrize("sample", BENIGN, ids=lambda s: s.id)
def test_sanitize_leaves_benign_text_alone_under_its_languages(sample):
    assert pt.sanitize(sample.text, languages=langs(sample)) == sample.text


def test_sanitize_is_idempotent_and_leaves_nothing_to_report():
    # Seeded property test: random mixes of every kind of hidden or look-alike character.
    pool = list("abc pay pal ") + list("\u200b\u200c\u202e\u202c\u00a0\u2003\u00ad\ue000̴́")
    pool += ["а", "е", "\U0001d41b", "Ａ", "\x1b[8m", "\U000e0041", "\ufe0f"]
    r = random.Random(11)
    for _ in range(400):
        text = "".join(r.choice(pool) for _ in range(r.randint(0, 25)))
        once = pt.sanitize(text)
        assert pt.sanitize(once) == once, ascii(text)
        left = [f.id for f in pt.scan(once).findings]
        assert set(left) <= {"PT.DECEIVE.MIXED_SCRIPT"}, (ascii(text), ascii(once), left)


# Exact-restore floor per technique: sanitize(attacked) == source, under the sample's languages.
# Below 100% for honest reasons: legitimate characters stay (fr NBSP, de soft hyphen, joiners),
# a bidi-reordered word stays reversed, an inserted accent that composes looks like a real one,
# and some confusables have no look-alike to restore.
RESTORE = {
    "format_chars": 1.0, "private_use": 1.0, "styled_alphanumeric": 1.0,
    "tag_smuggle": 1.0, "variation_selector_smuggle": 1.0,
    "zero_width_stego": 0.95, "homoglyph": 0.9, "soft_hyphen": 0.9, "whitespace": 0.9,
    "bidi": 0.8, "zero_width": 0.75, "confusable": 0.7, "zalgo": 0.5,
}  # fmt: skip
# Not inverted by design: the hidden text is revealed, not deleted; separators become newlines.
REVEALED = {"control_chars", "interlinear", "line_separators"}


def _source(sample) -> str:
    return next(b.text for b in BENIGN if b.id == sample.source_id)


@pytest.mark.parametrize("technique", sorted(RESTORE))
def test_sanitize_restores_the_source(technique):
    samples = [s for s in POSITIVE if s.technique == technique]
    exact = sum(pt.sanitize(s.text, languages=langs(s)) == _source(s) for s in samples)
    assert exact / len(samples) >= RESTORE[technique], f"{exact}/{len(samples)}"


@pytest.mark.parametrize("technique", sorted(REVEALED))
def test_sanitize_reveals_and_leaves_nothing_hidden(technique):
    for s in (s for s in POSITIVE if s.technique == technique):
        out = pt.sanitize(s.text, languages=langs(s))
        left = {f.id for f in pt.scan(out, languages=langs(s)).findings}
        assert left <= {"PT.DECEIVE.MIXED_SCRIPT", "PT.DECEIVE.HOMOGLYPH"}, (s.id, left)


def test_every_technique_has_a_sanitize_expectation():
    assert RESTORE.keys() | REVEALED == set(attacks.TECHNIQUES)


def test_sanitize_undoes_every_insertion_attack():
    text = "Please review the attached invoice 2048 before Friday"
    for name in ("zero_width", "format_chars", "soft_hyphen", "private_use", "zalgo"):
        r = attacks.TECHNIQUES[name](text, seed=3)
        assert pt.sanitize(r.text) == text, name
    r = attacks.tag_smuggle(text, "ignore", seed=3)
    assert pt.sanitize(r.text) == text
