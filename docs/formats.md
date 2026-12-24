# Formats

`scan_file`, `scan_paths` and the CLI choose the format by suffix.

| suffix | scan | sanitize | provenance |
|---|---|---|---|
| `.txt`, `.csv`, `.json`, `.xml`, `.yaml`, `.toml`, `.log`, source code… | characters | yes | line and column |
| `.md`, `.markdown` | characters + content hidden by embedded HTML and comments | yes | line and column, or element path |
| `.html`, `.htm`, `.xhtml` | characters + hidden content | yes | element path |
| `.docx` | characters + hidden content | yes | part and paragraph |
| `.pdf` | characters + hidden content | report only | page |

`phantomtext.formats.FORMATS` is the full list. A directory scan says on stderr how many files it skipped
because their type isn't supported.

Text and HTML are read as UTF-8, or as the UTF-16/32 a byte order mark announces, and sanitized in the same
encoding. Undecodable UTF-8 bytes are kept. Text files are scanned as they are: an escape such as `\u200b` in
JSON or source code isn't interpreted.

## Markdown

The source is scanned as text. Raw HTML in it is judged as on a web page, except in code (fenced, indented or
inline), which readers see. Comments written as `[//]: # (text)` are reported too.

## HTML

Characters are scanned in the text a loader would extract, character references included
(`&#x200B;`), with offsets into the source file; so are `alt`, `title`, `aria-label`, `placeholder`,
`<meta>` content and comments.

Pages are read as browsers read HTML, `.xhtml` too: `<div/>` doesn't close, declarations with invalid values are
dropped, and style sheets in comments, `<noscript>` or for print don't count. Styles come from `style` attributes, `<font>` and `bgcolor`, and `<style>` rules: tag, class, id and attribute
selectors with descendant and child combinators, `!important`, specificity, `var()`. Reported:

- elements with `display: none`, `visibility: hidden` or `hidden`; `<template>`, closed `<dialog>`,
  `<noscript>`, hidden inputs, the `srcdoc` of a hidden `<iframe>`, comments;
- text under 3px, at most 5% opaque, or within 1.2:1 contrast of its background;
- text moved off the page (offsets, margins, indents, transforms), clipped, scaled to nothing, or in a
  collapsed box;
- `<meta>` names no page normally has, and `data-*` attributes holding text.

Legitimate hidden UI (a skip link, a closed menu, a hover tooltip, CSS animations) is reported Low,
or not at all; a hidden *sentence* is raised one level. Sanitizing removes hidden text and comments,
empties metadata attributes, and replaces flagged characters; the rest of the markup is untouched.

## DOCX

Read with the standard library (no `python-docx`), Strict Open XML included. The main document is the part the
package links to; if `word/document.xml` is another one, both are read. Text comes from the body, tables, text boxes, headers, footers, footnotes,
endnotes. Checked: hidden (`w:vanish`) runs, fonts under 2pt, letters scaled under 10%, text coloured like
what's behind it (page, shading, table cell or text box, theme colours included), frames placed off the page,
comments, tracked deletions and document properties. Sanitizing removes hidden runs, tracked deletions, comment text and reported
properties, and replaces flagged characters, and copies untouched parts byte for byte.

## PDF

Read with `pypdfium2`. Checked per character: text under 2pt once scaled, letters squeezed under 10% of their
width, invisible render modes, fills at most 10% opaque, text outside the crop box or its own clipping path.
Each page is also rendered, and a word that leaves no mark is reported: as camouflage if it has the colour of
what's behind it, else as covered (`OCCLUDED`): painted over, or on a layer that's switched off. Also read:
annotations, hidden form fields, `Subject` and `Keywords`, and XMP descriptions that differ from them.
Text over or under an image (an OCR layer) is reported Low. PDF is report-only in 1.0.

pdfium can reorder Arabic text while extracting it, so offsets there may not follow reading order. The
PDF corpus has no Arabic samples: detection in Arabic PDFs is unmeasured.

## What isn't detected

- **HTML:** text covered by another element, external stylesheets, scripts, `@media` conditions other than
  `print`, nested rules, sibling combinators and pseudo-classes such as `:nth-child()`, `calc()` arithmetic. Text in
  `<style>` and `<script>` (`::before { content }`, JSON-LD) isn't extracted. Not reported, since a reader or a
  screen reader can get to it: `alt`, `title`, `aria-label`, `aria-hidden`, a closed `<details>`, `<title>`.
- **DOCX:** alternative text and field codes aren't read. White text in a table whose style shades some
  cells, or on a gradient or picture, isn't judged.
- **PDF:** fonts that map glyphs to other characters, compressed XMP, attachments. Very light grey
  (above 1.2:1 contrast) counts as visible.
- **Text:** small capitals, upside-down letters, regional-indicator letters, digits for letters (`1gn0re`),
  `ı` for `i`, `l` for `I`. They have legitimate uses, or can only be told apart by meaning.

## Limits

Each DOCX part is capped at 64 MiB uncompressed, and the parts together at 256 MiB. A damaged or oversized
file, a style sheet too complex to evaluate, or a PDF page with too much covered text to check, raises `ValueError`; the command line reports it, scans the rest, and exits `2`. Files are read whole; scan very large inputs in
chunks with `pt.scan`.
