"""The eval harness: span matching, counting, the baseline gate, and the reference detector."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from phantomtext import eval as ev
from phantomtext.attacks import Label
from phantomtext.core.report import Finding, Provenance, Report, Severity, Span
from phantomtext.corpus import Sample, load

ROOT = Path(__file__).resolve().parents[1] / "corpus"
MANIFEST = ROOT / "manifest.jsonl"
SAMPLES = load(MANIFEST)


def finding(family: str, start: int, end: int) -> Finding:
    return Finding(family, Severity.LOW, 1.0, Span(start, end), "", Provenance("string"))


def positive(text: str, *labels: tuple[str, int, int]) -> Sample:
    lbs = tuple(Label(f, Span(a, b)) for f, a, b in labels)
    return Sample("p", "positive", "en", text, lbs, source_id="b", technique="t")


ZW = "PT.INVIS.ZERO_WIDTH"


# --- matching -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ((0, 2), (1, 3), True),
        ((0, 2), (2, 4), False),  # half-open: touching is not overlapping
        ((3, 3), (2, 4), True),  # empty span inside
        ((4, 4), (2, 4), False),
        ((2, 4), (2, 2), True),
    ],
)
def test_overlaps(a, b, expected):
    assert ev.overlaps(Span(*a), Span(*b)) is expected
    assert ev.overlaps(Span(*b), Span(*a)) is expected


def test_related_families_credit_each_other():
    assert ev.same_family("PT.DECEIVE.HOMOGLYPH", "PT.DECEIVE.CONFUSABLE")
    assert ev.same_family("PT.DECEIVE.MIXED_SCRIPT", "PT.DECEIVE.HOMOGLYPH")
    assert not ev.same_family("PT.DECEIVE.ZALGO", "PT.DECEIVE.CONFUSABLE")
    assert not ev.same_family(ZW, "PT.INVIS.FORMAT_CHAR")


def test_counts_ratios():
    assert ev.Counts().precision is None and ev.Counts().f1 is None
    c = ev.Counts(labels=4, found=2, findings=3, correct=3)
    assert (c.precision, c.recall) == (1.0, 0.5)
    assert c.f1 == pytest.approx(2 / 3)
    assert ev.Counts(labels=1, found=0, findings=1, correct=0).f1 == 0.0


# --- evaluate -------------------------------------------------------------------


def test_hit_miss_and_false_positive():
    s = positive("a\u200bb\u200cc", (ZW, 1, 2), (ZW, 3, 4))
    res = ev.evaluate(lambda _t, **_kw: [finding(ZW, 1, 2), finding(ZW, 0, 1)], [s])
    c = res.counts("text", ZW)
    assert (c.labels, c.found, c.findings, c.correct) == (2, 1, 2, 1)
    assert res.positives_detected == 1


def test_wrong_family_does_not_hit():
    s = positive("a\u200bb", (ZW, 1, 2))
    res = ev.evaluate(lambda _t, **_kw: [finding("PT.INVIS.FORMAT_CHAR", 1, 2)], [s])
    assert res.counts("text", ZW).found == 0
    assert res.counts("text", "PT.INVIS.FORMAT_CHAR").correct == 0
    assert res.positives_detected == 0


def test_benign_findings_are_false_positives_per_language():
    benign = Sample("b", "benign", "fa", "x\u200cy")
    res = ev.evaluate(lambda _t, **_kw: [finding(ZW, 1, 2)], [benign])
    assert res.benign_flagged["fa"] == 1
    assert res.counts("text", ZW).correct == 0


def test_detector_may_return_a_report():
    s = positive("a\u200bb", (ZW, 1, 2))
    res = ev.evaluate(lambda _t, **_kw: Report((finding(ZW, 1, 2),)), [s])
    assert res.counts("text", ZW).found == 1


def oracle(text: str | bytes, **_kw) -> list[Finding]:
    return [finding(lb.family, lb.span.char_start, lb.span.char_end) for lb in ORACLE[text]]


ORACLE = {s.content: s.labels for s in SAMPLES}


def test_texts_are_unique_so_the_oracle_is_exact():
    assert len(ORACLE) == len(SAMPLES)


def test_oracle_scores_perfectly_on_the_corpus():
    res = ev.evaluate(oracle, SAMPLES, "oracle")
    o = res.overall
    assert o.labels > 0 and (o.precision, o.recall, o.f1) == (1.0, 1.0, 1.0)
    assert res.positives_detected == res.positives and not sum(res.benign_flagged.values())


def test_silent_detector_scores_zero_recall():
    res = ev.evaluate(lambda _t, **_kw: [], SAMPLES)
    assert res.overall.recall == 0.0 and res.overall.precision is None
    assert res.positives_detected == 0


# --- baseline gate ----------------------------------------------------------------


def test_compare_flags_regressions_and_improvements():
    s = positive("a\u200bb\u200cc", (ZW, 1, 2), (ZW, 3, 4))
    base = ev.evaluate(lambda _t, **_kw: [finding(ZW, 1, 2)], [s], "d").to_dict()
    worse = ev.evaluate(lambda _t, **_kw: [finding(ZW, 0, 1)], [s], "d").to_dict()
    better = ev.evaluate(
        lambda _t, **_kw: [finding(ZW, 1, 2), finding(ZW, 3, 4)], [s], "d"
    ).to_dict()
    assert ev.compare(base, base) == ([], [])
    regressions, _ = ev.compare(base, worse)
    assert any("labels found: 1 -> 0" in r for r in regressions)
    assert any("false positives: 0 -> 1" in r for r in regressions)
    assert any("positive samples detected" in r for r in regressions)
    assert ev.compare(base, better)[0] == []
    assert any("labels found: 1 -> 2" in i for i in ev.compare(base, better)[1])
    assert ev.compare(base, {**base, "detector": "other"})[0]


def test_baseline_is_committed_and_current():
    assert (
        ev.main(["--check", "--manifest", str(MANIFEST), "--baseline", str(ROOT / "baseline.json")])
        == 0
    )


def test_cli_update_then_check(tmp_path, capsys):
    base = tmp_path / "baseline.json"
    args = ["--manifest", str(MANIFEST), "--baseline", str(base)]
    assert ev.main(["--check", *args]) == 1  # missing
    assert ev.main(["--update", *args]) == 0
    assert ev.main(["--check", *args]) == 0
    data = json.loads(base.read_text())
    data["families"]["text"][ZW]["found"] += 1
    base.write_text(json.dumps(data))
    assert ev.main(["--check", *args]) == 1
    assert "REGRESSION" in capsys.readouterr().err
    assert ev.main(["--json", *args]) == 0


def test_load_detector():
    assert ev.load_detector("phantomtext.eval:naive") is ev.naive
    with pytest.raises(ValueError, match="module:function"):
        ev.load_detector("phantomtext.eval")


# --- reference detector -------------------------------------------------------------


def test_naive_merges_runs_and_skips_layout_whitespace():
    fs = ev.naive("a\u200b\u200cb\t\n\u00adc\U000e0041\U000e0042")
    assert [(f.id, f.span.char_start, f.span.char_end) for f in fs] == [
        (ZW, 1, 3),
        ("PT.INVIS.SOFT_HYPHEN", 6, 7),
        ("PT.INVIS.TAG_CHARS", 8, 10),
    ]


@pytest.mark.parametrize(
    ("char", "family"),
    [
        ("\u202e", "PT.INVIS.BIDI_CONTROL"),
        ("\ufe0f", "PT.INVIS.VARIATION_SELECTOR"),
        ("\u2028", "PT.INVIS.INTERLINEAR_SEPARATOR"),
        ("\u00a0", "PT.INVIS.WHITESPACE"),
        ("\x1b", "PT.INVIS.CONTROL_CHAR"),
        ("\ue000", "PT.INVIS.PRIVATE_USE"),
        ("\u2062", "PT.INVIS.FORMAT_CHAR"),
    ],
)
def test_naive_families(char, family):
    (f,) = ev.naive(f"x{char}y")
    assert f.id == family


def test_naive_has_full_invisible_recall_on_the_corpus():
    res = ev.evaluate(ev.naive, [s for s in SAMPLES if s.format == "text"])
    for fam, c in res.families["text"].items():
        if fam.startswith("PT.INVIS."):
            assert c.recall == 1.0, fam


def test_languages_baseline_is_committed_and_current():
    args = ["--check", "--languages", "--manifest", str(MANIFEST)]
    assert ev.main([*args, "--baseline", str(ROOT / "baseline-languages.json")]) == 0


def test_languages_mode_passes_each_samples_language():
    seen: list[list[str] | None] = []

    def detector(text, languages=None, **_kw):
        seen.append(languages)
        return []

    samples = [s for s in SAMPLES if s.lang in ("fr", "emoji")][:40]
    ev.evaluate(detector, samples, languages=ev.sample_languages())
    assert ["fr"] in seen and None in seen
