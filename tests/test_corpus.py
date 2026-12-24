"""The committed corpus: up to date, well-formed, and covering what the detector is graded on."""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

from phantomtext import attacks, corpus
from phantomtext.core.families import TEXT_LEVEL

ROOT = Path(__file__).resolve().parents[1] / "corpus"
MANIFEST = ROOT / "manifest.jsonl"
SAMPLES = corpus.load(MANIFEST)
BENIGN = [s for s in SAMPLES if s.kind == "benign"]
POSITIVE = [s for s in SAMPLES if s.kind == "positive"]


def test_manifest_is_up_to_date():
    assert MANIFEST.read_text("utf-8") == corpus.dumps(corpus.build(ROOT)), (
        "corpus/manifest.jsonl is stale; run: uv run --no-sync python -m phantomtext.corpus build"
    )


def test_manifest_has_no_raw_hidden_characters():
    raw = MANIFEST.read_text("utf-8")
    assert not [hex(ord(c)) for c in raw if corpus.is_hidden(c) and c != "\n"]


def test_ids_unique_and_kinds_valid():
    assert len({s.id for s in SAMPLES}) == len(SAMPLES)
    assert {s.kind for s in SAMPLES} == {"benign", "positive"}
    assert {s.format for s in SAMPLES} == {"text", "markdown", "html", "docx", "pdf"}


def test_benign_samples_carry_no_labels():
    assert BENIGN and all(not s.labels for s in BENIGN)


def test_positives_are_labelled_and_point_at_a_benign_source():
    benign_ids = {s.id for s in BENIGN}
    for s in POSITIVE:
        assert s.labels, s.id
        assert s.source_id in benign_ids, s.id
        for lb in s.labels:
            assert 0 <= lb.span.char_start < lb.span.char_end <= len(s.text), s.id


@pytest.mark.parametrize(
    "sample", [s for s in POSITIVE if s.format == "text"][::17], ids=lambda s: s.id
)
def test_positive_regenerates_from_its_params(sample):
    source = next(s for s in BENIGN if s.id == sample.source_id)
    params = dict(sample.params)
    args = [source.text]
    if sample.technique in attacks.PAYLOAD:
        payload = params.pop("payload")
        args.append(bytes.fromhex(payload) if sample.technique in corpus.BYTES_PAYLOAD else payload)
    if "marks" in params:
        params["marks"] = tuple(params["marks"])
    result = attacks.TECHNIQUES[sample.technique](*args, **params)
    assert (result.text, result.labels) == (sample.text, sample.labels)


def test_round_trip_through_json():
    for s in SAMPLES[::23]:
        assert corpus.Sample.from_dict(json.loads(json.dumps(s.to_dict()))) == s


# --- coverage -------------------------------------------------------------------

LANGS = {"en", "it", "fr", "de", "es", "vi", "ru", "el", "ar", "fa", "he", "hi", "ja", "zh", "ko", "th", "emoji", "code", "mixed"}  # fmt: skip


def test_every_language_is_present():
    assert {s.lang for s in BENIGN} == LANGS


def test_every_technique_has_enough_positives():
    counts = Counter(s.technique for s in POSITIVE)
    documents = [*attacks.HTML_TECHNIQUES, *attacks.DOCX_TECHNIQUES, *attacks.PDF_TECHNIQUES]
    extra = {t for t, *_ in (*corpus.TEXT_EXTRA, *corpus.MARKDOWN_HIDING)}
    extra |= {t for t, *_ in (*corpus.DOCX_EXTRA, *corpus.PDF_EXTRA)} | {"form_field", "xmp"}
    assert set(counts) == set(attacks.TECHNIQUES) | set(documents) | extra
    assert min(counts[t] for t in attacks.TECHNIQUES) >= 20, counts
    assert min(counts[t] for t in documents) >= 8, counts


def test_every_generated_family_is_covered():
    covered = {lb.family for s in POSITIVE for lb in s.labels}
    no_generator = {"PT.DECEIVE.MIXED_SCRIPT"}
    html_families = {
        "PT.DOC.HTML_HIDDEN_CONTENT", "PT.DOC.ZERO_SIZE_FONT", "PT.DOC.INVISIBLE_FILL",
        "PT.DOC.COLOR_CAMOUFLAGE", "PT.DOC.OFFPAGE_CLIP", "PT.DOC.METADATA_CHANNEL",
        "PT.DOC.OCCLUDED",
    }  # fmt: skip
    assert covered == (TEXT_LEVEL - no_generator) | html_families


def test_low_rate_positives_exist():
    """Single-insertion samples: the detector must catch one hidden character."""
    assert sum(1 for s in POSITIVE if s.params.get("rate") == 0.05) >= 20


# --- benign edge cases the detector must not flag (CLAUDE.md rule 7) ---------------

LEGITIMATE = [
    ("fa", "\u200c", "ZWNJ in Persian words"),
    ("hi", "\u200c", "ZWNJ forcing an explicit virama"),
    ("hi", "\u200d", "ZWJ forcing a half form"),
    ("emoji", "\u200d", "emoji ZWJ sequences"),
    ("th", "\u200b", "ZWSP word-break hints"),
    ("emoji", "\U000e0067", "Tags in a subdivision flag"),
    ("emoji", "\ufe0f", "VS16 emoji presentation"),
    ("ja", "\U000e0100", "ideographic variation sequence"),
    ("ar", "\u200f", "RLM in mixed-direction text"),
    ("ar", "\u061c", "Arabic letter mark"),
    ("he", "\u200e", "LRM in mixed-direction text"),
    ("fr", "\u202f", "narrow NBSP in French typography"),
    ("fr", "\u00a0", "NBSP before French punctuation"),
    ("ja", "\u3000", "ideographic space"),
    ("de", "\u00ad", "soft hyphens in long compounds"),
    ("he", "ּ", "Hebrew niqqud (dagesh)"),
    ("ja", "３", "fullwidth digits in Japanese"),
    ("code", "\t", "tab indentation"),
]


@pytest.mark.parametrize(("lang", "char", "why"), LEGITIMATE, ids=[w for *_, w in LEGITIMATE])
def test_benign_corpus_contains_legitimate_use(lang, char, why):
    assert any(char in s.text for s in BENIGN if s.lang == lang), why


def test_nfd_variants_carry_combining_marks():
    nfd = [s for s in BENIGN if s.id.endswith("-nfd")]
    assert len(nfd) == len(corpus.NFD_VARIANTS)
    assert all(any(0x300 <= ord(c) <= 0x36F for c in s.text) for s in nfd)


def test_mixed_script_benign_keeps_scripts_in_separate_words():
    """Scripts may mix across words but never inside one: that is the attack."""
    for s in BENIGN:
        if s.lang == "mixed":
            for word in s.text.split():
                # (raised and circled letters count as the letters they are)
                letters = [c for c in unicodedata.normalize("NFKC", word) if c.isalpha()]
                assert all(c.isascii() for c in letters) or not any(c.isascii() for c in letters), (
                    word
                )


# --- escaping ---------------------------------------------------------------------


def test_unescape_and_hidden():
    assert corpus.unescape(r"a\u200bb\U000e0041") == "a\u200bb\U000e0041"
    assert (
        corpus.is_hidden("\u200b") and corpus.is_hidden("\U000e0041") and corpus.is_hidden("\ufe0f")
    )
    assert not corpus.is_hidden("a") and not corpus.is_hidden(" ") and not corpus.is_hidden("\n")


def test_cli_check(tmp_path, capsys):
    assert corpus.main(["check", "--root", str(ROOT)]) == 0
    (tmp_path / "benign").mkdir()
    (tmp_path / "benign" / "en.txt").write_text("hello world\n", encoding="utf-8")
    assert corpus.main(["check", "--root", str(tmp_path)]) == 1
    assert corpus.main(["build", "--root", str(tmp_path)]) == 0
    assert corpus.main(["check", "--root", str(tmp_path)]) == 0


# --- HTML samples ---------------------------------------------------------------------

HTML = [s for s in SAMPLES if s.format == "html"]


def test_html_pages_and_positives_exist():
    pages = [s for s in HTML if s.kind == "benign"]
    assert len(pages) >= 8
    text_level = [s for s in HTML if s.kind == "positive" and s.technique in attacks.TECHNIQUES]
    assert {s.params["encoding"] for s in text_level} == {"raw", "entity"}
    assert {s.technique for s in HTML if s.kind == "positive"} == set(attacks.TECHNIQUES) | set(
        attacks.HTML_TECHNIQUES
    )


def test_html_labels_point_at_what_the_attack_added():
    from phantomtext.formats.html import extract

    for s in HTML:
        if s.kind != "positive":
            continue
        source = next(b.text for b in HTML if b.id == s.source_id)
        # The page outside the rewritten paragraph is untouched...
        assert s.text.startswith(source[: s.labels[0].span.char_start - 200][:50])
        # ...and every label covers source that decodes to something.
        for lb in s.labels:
            piece = s.text[lb.span.char_start : lb.span.char_end]
            assert extract(f"<p>{piece}</p>").text or lb.family == "PT.INVIS.CONTROL_CHAR", s.id
