# Concepts

## Findings and reports

`scan` returns a `Report`: a tuple of `Finding`s, a `schema_version`, and the `source` file when
there is one. Each finding has:

| field | |
|---|---|
| `id` | the family, e.g. `PT.INVIS.ZERO_WIDTH` |
| `severity` | `Critical`, `High`, `Medium` or `Low` |
| `confidence` | `0.0`–`1.0` |
| `span` | `char_start`/`char_end` (code points) and `utf16_start`/`utf16_end` |
| `message` | what was found, with any hidden text decoded and quoted |
| `provenance` | `source_kind` (`string`, `html`, `docx`, `pdf`) and, for documents, `page`, `node`, `run` |
| `remediation` | an optional hint |

`Report.to_json()`, `Report.from_json()` and `Report.to_sarif()` serialise it. The schema is stable
within a major version ([ADR-014](decisions/ADR-014-finding-schema.md)).

## Families

A family ID names *what* is hidden and is the key you configure. The IDs are stable: they end up in
config files and CI baselines.

**`PT.INVIS.*`: invisible characters.** Characters that render as nothing, or as ordinary
whitespace, but are still in the text a model reads.

| family | |
|---|---|
| `ZERO_WIDTH` | ZWSP, ZWNJ, ZWJ, word joiner, BOM, and zero-width binary payloads |
| `BIDI_CONTROL` | overrides, embeddings and isolates that reorder text ("Trojan Source") |
| `TAG_CHARS` | the Tags block (U+E0000–E007F): ASCII smuggled invisibly; decoded and quoted |
| `VARIATION_SELECTOR` | variation selectors outside emoji, including bytes smuggled after a character |
| `WHITESPACE` | exotic spaces (NBSP, en/em spaces, ideographic space…) |
| `SOFT_HYPHEN` | soft hyphens and similar conditional characters |
| `FORMAT_CHAR` | other format (Cf) characters |
| `INTERLINEAR_SEPARATOR` | interlinear annotations and line/paragraph separators |
| `CONTROL_CHAR` | C0/C1 controls, including ANSI escape sequences that conceal text |
| `PRIVATE_USE` | private-use code points |

**`PT.DECEIVE.*`: deceiving characters.** Visible, but not what they look like.

| family | |
|---|---|
| `HOMOGLYPH` | a letter from another script that looks identical (Cyrillic `а` in `paypal`) |
| `CONFUSABLE` | other look-alikes from Unicode's confusables data |
| `MIXED_SCRIPT` | a word mixing scripts |
| `ZALGO` | stacked combining marks |
| `STYLED_ALPHANUMERIC` | mathematical, fullwidth, circled, squared and raised letters (`𝐛𝐨𝐥𝐝`, `ｆｕｌｌｗｉｄｔｈ`) |

**`PT.DOC.*`: hidden document content.** Text a document reader extracts but a person never sees.

| family | |
|---|---|
| `HTML_HIDDEN_CONTENT` | `display:none`, `hidden`, `<template>`, `<noscript>`, comments, hidden inputs |
| `ZERO_SIZE_FONT` | text too small to see |
| `INVISIBLE_FILL` | transparent or zero-opacity text, DOCX hidden runs, invisible PDF render modes |
| `COLOR_CAMOUFLAGE` | text the colour of its background |
| `OFFPAGE_CLIP` | text positioned or clipped out of view |
| `OCCLUDED` | PDF text painted over, or on a layer that's switched off |
| `METADATA_CHANNEL` | meta tags, `data-*` attributes, DOCX/PDF properties, comments, annotations |

`PT.DOC.CMAP_GLYPH_REMAP` and `PT.DOC.OCR_TEXT_MISMATCH` are reserved and not
detected in 1.0. The full taxonomy, with sources, is in [TAXONOMY](spec/TAXONOMY.md); recall per
family and format is in the [detection matrix](detection-matrix.md).

## Severities

Severity is the impact if the finding is real. It depends on context as well as family: a bidi
override is Critical, a zero-width space inside a word High, an exotic space Medium, and hidden document text
that reads as a sentence is raised one level over a hidden button label or a skip link. A
[policy](configuration.md) can override any family's severity, and `--fail-on` picks the level that
fails a CI job.

## Languages

Many "suspicious" characters are ordinary somewhere: a no-break space before `?` in French, a ZWNJ
in Persian, a soft hyphen in German compounds, Cyrillic letters in Russian. PhantomText already
accepts uses that are legitimate in any language (emoji ZWJ sequences, joiners inside Indic and
Arabic words, Thai word breaks, RTL marks next to RTL text, NFD accents), and reports the rest.

`languages=` tells it which CLDR locales the text is in (`"fr"`, `"zh-Hant"`; `"fr-CA"` falls
back to `"fr"`). Their exemplar characters and typographic conventions are then accepted, and words
in their scripts are judged against them. 83 locales are available. A homoglyph is still a
homoglyph: `paypal` with a Cyrillic `а` is still reported under `languages=["en", "ru"]`, because
the word mixes scripts.

## Scanning stages

For a string: a fast path returns at once for clean ASCII; otherwise every code point is classified,
sequences are checked (emoji, joiners, bidi balance, combining-mark runs), each word is checked for
look-alikes and mixed scripts against the text's dominant script, and hidden payloads are decoded.
Documents are first reduced to the text a loader would extract, with each character's origin and
visibility, then scanned the same way.
