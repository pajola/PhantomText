# Ground-truth corpus

What the detector is graded on (V1-PLAN M1). **Benign** samples must produce zero findings. **Positive**
samples must produce findings that match their labels.

| Path | What | Edited by |
|------|------|-----------|
| `benign/<lang>.txt` | Original text, one sample per blank-line-separated paragraph | hand |
| `benign-html/<lang>-<name>.html` | Original web pages (`format: "html"`) | hand |
| `manifest.jsonl` | Every benign sample plus every attacked variant, with labels | `python -m phantomtext.corpus build` |
| `baseline.json` | The default detector's counts per family; CI fails if they change | `python -m phantomtext.eval --update` |
| `baseline-languages.json` | The same, with each sample's language passed as `languages=` | `python -m phantomtext.eval --languages --update` |

Invisible characters are written as `\uXXXX` / `\UXXXXXXXX` escapes in every file, so every one shows in a diff
(HTML pages may also use character references such as `&zwnj;`, as real pages do).

```bash
uv run --no-sync python -m phantomtext.corpus build   # after editing benign/
uv run --no-sync python -m phantomtext.corpus check   # exit 1 if manifest.jsonl is stale
uv run --no-sync python -m phantomtext.eval           # score the default detector
uv run --no-sync python -m phantomtext.eval --update  # after a detector or corpus change
```

## Benign: the legitimate uses each file exercises

| File | Legitimate use the detector must not flag |
|------|------------------------------------------|
| `en`, `it`, `es` | accents, curly quotes, `°`, `€`; plus an NFD variant of `es/01` |
| `fr` | NBSP before `; : ! ?`, narrow NBSP in guillemets and digit groups; NFD variant of `fr/00` |
| `de` | soft hyphens in long compounds |
| `vi` | stacked tone + vowel marks; NFD variant of `vi/00` (two combining marks per base) |
| `ru`, `el` | whole words in Cyrillic / Greek next to Latin brand names |
| `ar` | RLM after a Latin word, ALM before digits, Arabic-Indic digits |
| `fa` | ZWNJ inside words (`کتاب‌خانه`) |
| `he` | niqqud (up to three marks per letter), LRM/RLM around a Latin name |
| `hi` | ZWNJ and ZWJ in Devanagari conjuncts |
| `ja` | ideographic space, fullwidth digits, an ideographic variation sequence (`葛󠄀`) |
| `zh`, `ko` | fullwidth punctuation and digits; Hangul |
| `th` | ZWSP as word-break hints |
| `emoji` | VS16, skin tones, ZWJ families, the rainbow flag, a Tags-block subdivision flag, keycaps |
| `code` | tabs, JSON, shell |
| `mixed` | several scripts in one sentence, never inside one word |

## Positives

Each of the 16 `phantomtext.attacks` techniques runs on the first two paragraphs of every language that it
applies to. Seeds, variants (bidi mode, homoglyph script, style), rates (1.0 / 0.3 / 0.05) and payloads are
derived from a CRC of `technique|source_id`. Adding a benign paragraph therefore never reshuffles existing
samples.

HTML positives apply every technique to each page's first plain paragraph and splice it back; labels are offsets
into the HTML source. Half the pages (by seed) write the added hidden characters as `&#x…;` references.
Document-level HTML positives (`attacks.HTML_TECHNIQUES`) hide a payload in each page one way — hidden element,
zero-size font, invisible fill, camouflage, off-page, metadata — labelled at the payload's source span.
`benign-html/en-shop.html` carries *legitimately* hidden UI (a closed modal, a hover menu, a skip link) on purpose.
DOCX samples (`format: "docx"`) are built from code: one document per language in `DOCX_LANGS` from its benign
paragraphs, attacked copies for every text technique and every `attacks.DOCX_TECHNIQUES` technique. `text` holds
the `.docx` bytes base64-encoded (`Sample.content` decodes them); labels are spans of the extracted text.
PDF samples (`format: "pdf"`) come from a hand-written writer: one page per language in `PDF_LANGS`, attacked
copies for every text technique and every `attacks.PDF_TECHNIQUES` technique, and `benign/pdf/en-scan` — a scanned
page whose invisible OCR text layer sits over an image, the legitimate use of invisible PDF text.
