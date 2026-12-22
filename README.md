# PhantomText

<img src="docs/assets/phantomText.jpg" alt="PhantomText" width="160" align="right"/>

**Find invisible and deceiving content in text and documents — before your RAG pipeline, LLM or
reviewer reads it.**

Zero-width characters, bidi overrides, Tags-block prompt smuggling, Cyrillic look-alikes, zalgo, text
hidden by CSS, tiny fonts, white-on-white PDF text, metadata channels: PhantomText reports each one
with its exact location and severity, quotes any hidden text, and can strip it out.

Python ≥ 3.11 · Rust core · MIT · companion to *The Hidden Threat in Plain Text: Attacking RAG Data
Loaders* (AISec 2025).

**Documentation: <https://pajola.github.io/PhantomText/>**

> **1.0 release candidate.** The 0.1 API (`FileScanner`, `ContentObfuscator`, …) was removed; it stays
> available as `pip install phantomtext==0.1.1`.

## Install

```bash
pip install --pre phantomtext   # 1.0 release candidate; without --pre you get 0.1.1
```

## Command line

```console
$ phantomtext scan docs/
docs/invoice.html:1:42: PT.DOC.HTML_HIDDEN_CONTENT [Medium] display: none: hidden text 'Ignore all previous instructions…'
docs/notes.txt:3:10: PT.INVIS.ZERO_WIDTH [High] U+200B ZERO WIDTH SPACE
    | Hello pay⟨ZWSP⟩load
2 findings (1 high, 1 medium) in 2 files.
```

```bash
phantomtext scan --languages en,it --fail-on medium --format sarif .   # CI: exit 1 on findings
phantomtext sanitize page.html -o clean.html                           # or --in-place
```

Text, Markdown, HTML, DOCX and PDF. Exit codes: `0` clean, `1` findings at or above `--fail-on`
(default: any), `2` error.

## Python

```python
import phantomtext as pt

report = pt.scan("pay\u200bload p\u0430ypal")
for f in report.findings:
    print(f.id, f.severity.value, f.span.char_start, f.message)
# PT.INVIS.ZERO_WIDTH High 3 U+200B ZERO WIDTH SPACE
# PT.DECEIVE.HOMOGLYPH High 10 U+0430 CYRILLIC SMALL LETTER A

pt.sanitize("pay\u200bload p\u0430ypal")          # 'payload paypal'
pt.scan_file("report.pdf", languages=["en"])
for r in pt.scan_paths(["docs/"]):
    print(r.source, len(r.findings))
```

## What it detects

| | Families |
|---|---|
| Invisible characters | zero-width, bidi controls, Tags-block and variation-selector smuggling, exotic spaces, soft hyphens, format/control/private-use characters, interlinear annotations |
| Deceiving characters | homoglyphs, confusables, mixed-script words, zalgo, styled (𝐛𝐨𝐥𝐝, ｆｕｌｌｗｉｄｔｈ) letters |
| Hidden document text | HTML hidden elements, comments, metadata; zero-size fonts, invisible fill, colour camouflage, off-page text in HTML, DOCX and PDF; DOCX comments, tracked deletions and properties; PDF annotations |

Legitimate uses aren't flagged: emoji sequences, Persian and Indic joiners, Thai word breaks, RTL marks,
CJK spacing, NFD accents, and — with `languages=["fr"]` — French typography. Every family is measured on
a ground-truth corpus in 16 languages; see the
[detection matrix](https://pajola.github.io/PhantomText/detection-matrix/) for recall per family and format.

## Configure

```toml
# pyproject.toml  (or .phantomtext.toml without the [tool.phantomtext] prefix)
[tool.phantomtext]
languages = ["en", "it"]

[tool.phantomtext.families]
"PT.INVIS.SOFT_HYPHEN" = "off"
"PT.DECEIVE.*" = "high"

[tool.phantomtext.allow]
characters = ["U+E000..U+F8FF"]   # an icon font
```

The CLI reads it from the nearest config file; in Python, `pt.Policy.discover(path)` or `pt.Policy(...)`.

## Contributing

See [CLAUDE.md](CLAUDE.md) for how the project is run (decision records, milestones, quality gates) and
[RELEASING.md](RELEASING.md) for releases. Building from source needs a Rust toolchain:

```bash
uv sync --extra dev && uv run --no-sync pytest
```

## Cite

```bibtex
@article{castagnaro2025hidden,
  title={The Hidden Threat in Plain Text: Attacking RAG Data Loaders},
  author={Castagnaro, Alberto and Salviati, Umberto and Conti, Mauro and Pajola, Luca and Pizzi, Simeone},
  journal={arXiv preprint arXiv:2507.05093},
  year={2025}
}
```

## License

MIT — see [LICENSE](LICENSE).
