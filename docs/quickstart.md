# Quickstart

## Install

```bash
pip install --pre phantomtext   # 1.0 release candidate; without --pre you get 0.1.1
```

Python 3.11 or later. Wheels are built for Linux, macOS and Windows; the only runtime dependency is
`pypdfium2`, for PDF.

## Scan a string

```python
import phantomtext as pt

report = pt.scan("pay\u200bload p\u0430ypal")
for f in report.findings:
    print(f.id, f.severity.value, f.span.char_start, f.message)
# PT.INVIS.ZERO_WIDTH High 3 U+200B ZERO WIDTH SPACE
# PT.DECEIVE.HOMOGLYPH High 10 U+0430 CYRILLIC SMALL LETTER A
```

Offsets are code point offsets into the string (`utf16_start` and `utf16_end` are there too, for
JavaScript and editors).

## Clean it

```python
pt.sanitize("pay\u200bload p\u0430ypal")   # 'payload paypal'
```

Hidden characters are removed; look-alikes become what they imitate.

## Scan files

```python
pt.scan_file("report.pdf")
pt.sanitize_file("page.html", "clean.html")
for r in pt.scan_paths(["docs/"]):
    print(r.source, len(r.findings))
```

Text, Markdown, HTML, DOCX and PDF are recognised by suffix. See [formats](formats.md).

## Tell it the language

```python
pt.scan("Prêt\u00a0?")                       # NBSP reported
pt.scan("Prêt\u00a0?", languages=["fr"])     # clean: French puts a no-break space before "?"
```

Without `languages`, PhantomText reports every character a language *might* use legitimately. With
it, it accepts those that the given languages do use: on the corpus, precision rises from 90% to
99%. See [concepts](concepts.md#languages).

## In CI

```bash
phantomtext scan --languages en --format sarif . > phantomtext.sarif
```

The command exits `1` on any finding. See [command line](cli.md) and [configuration](configuration.md).
