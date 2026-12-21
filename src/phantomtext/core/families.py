"""Detection family IDs: the 21 from ``docs/spec/TAXONOMY.md`` (ADR-013) plus the
3 added by ADR-015. IDs are a one-way door: they end up in user configs and CI
baselines, so additions need an ADR.
"""

from __future__ import annotations

INVIS = frozenset(
    {
        "PT.INVIS.FORMAT_CHAR",
        "PT.INVIS.ZERO_WIDTH",
        "PT.INVIS.BIDI_CONTROL",
        "PT.INVIS.TAG_CHARS",
        "PT.INVIS.VARIATION_SELECTOR",
        "PT.INVIS.WHITESPACE",
        "PT.INVIS.SOFT_HYPHEN",
        "PT.INVIS.INTERLINEAR_SEPARATOR",
        "PT.INVIS.CONTROL_CHAR",  # ADR-015
        "PT.INVIS.PRIVATE_USE",  # ADR-015
    }
)

DECEIVE = frozenset(
    {
        "PT.DECEIVE.CONFUSABLE",
        "PT.DECEIVE.MIXED_SCRIPT",
        "PT.DECEIVE.HOMOGLYPH",
        "PT.DECEIVE.ZALGO",
        "PT.DECEIVE.STYLED_ALPHANUMERIC",
    }
)

DOC = frozenset(
    {
        "PT.DOC.ZERO_SIZE_FONT",
        "PT.DOC.INVISIBLE_FILL",
        "PT.DOC.COLOR_CAMOUFLAGE",
        "PT.DOC.OFFPAGE_CLIP",
        "PT.DOC.HTML_HIDDEN_CONTENT",
        "PT.DOC.METADATA_CHANNEL",
        "PT.DOC.CMAP_GLYPH_REMAP",
        "PT.DOC.OCR_TEXT_MISMATCH",
        "PT.DOC.OCCLUDED",  # ADR-015
    }
)

#: Character-level families: detectable from a plain string.
TEXT_LEVEL = INVIS | DECEIVE

ALL = TEXT_LEVEL | DOC
