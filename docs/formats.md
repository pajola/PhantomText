# Formats

`scan_file`, `scan_paths` and the CLI choose the format by suffix.

| suffix | scan | sanitize | provenance |
|---|---|---|---|
| `.txt`, `.md`, `.csv`, `.json`, `.xml`, `.yaml`, `.toml`, `.log`, source code… | characters | yes | line and column |
| `.html`, `.htm`, `.xhtml` | characters + hidden content | yes | element path |
| `.docx` | characters + hidden content | yes | part and paragraph |
| `.pdf` | characters + hidden content | report only | page |

`phantomtext.formats.FORMATS` is the full list. A directory scan says on stderr how many files it skipped
because their type isn't supported.

Text and HTML are read as UTF-8, or as the UTF-16/32 a byte order mark announces, and sanitized in the same
encoding. Undecodable UTF-8 bytes are kept. Text files are scanned as they are: an escape such as `\u200b` in
JSON or source code, or HTML inside Markdown, isn't interpreted.

## HTML

Characters are scanned in the text a loader would extract, character references included
(`&#x200B;`), with offsets into the source file. Elements are hidden by inline styles, `<style>`
rules on simple selectors, the `hidden` attribute, `<template>` and closed `<dialog>`. Also checked:
comments, `<meta>` content, `data-*` attributes and hidden inputs.

Legitimate hidden UI (a skip link, a closed menu, a hover tooltip, CSS animations) is reported Low,
or not at all; a hidden *sentence* is raised one level. Sanitizing removes hidden text and comments,
empties metadata attributes, and replaces flagged characters; the rest of the markup is untouched.

## DOCX

Read with the standard library (no `python-docx`). Checked: hidden (`w:vanish`) runs, tiny fonts,
white or background-coloured text, comments, tracked deletions, headers, footers, footnotes and
document properties. Sanitizing removes hidden runs, tracked deletions, comment text and reported
properties, and replaces flagged characters, and copies untouched parts byte for byte.

## PDF

Read with `pypdfium2`. Checked per character: tiny text, invisible render modes, near-white
text that doesn't stand out on the rendered page (white on a dark box is fine), text off the page or outside its crop box, annotations and document properties. Invisible text
over an image (an OCR layer) is reported Low. PDF is report-only in 1.0.

pdfium can reorder Arabic text while extracting it, so offsets there may not follow reading order. The
PDF corpus has no Arabic samples: detection in Arabic PDFs is unmeasured.

## Limits

Each DOCX part is capped at 64 MiB uncompressed, and the parts together at 256 MiB. A damaged or oversized
file raises `ValueError`; the command line reports it, scans the rest, and exits `2`. Files are read whole; scan very large inputs in
chunks with `pt.scan`.
