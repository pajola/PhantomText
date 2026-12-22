# Threat model

## What PhantomText is for

Text that a machine reads differs from what a person sees. A RAG loader, an LLM, a search index or a
diff tool reads every code point and every text node. A reviewer sees glyphs on a page. An attacker
uses the gap to hide instructions, change meaning, or evade filters ([Castagnaro et al.,
2025](https://arxiv.org/abs/2507.05093)). PhantomText reports that gap: content that is present for
the machine but invisible or misleading to a person.

## In scope

- Invisible and format characters, bidi reordering, smuggled payloads (Tags block, variation
  selectors, zero-width binary, ANSI concealment).
- Look-alike characters: homoglyphs, confusables, mixed scripts, Zalgo, styled letters.
- Document text hidden by styling, size, colour, position, or kept in comments, metadata and
  annotations: HTML, DOCX, PDF.

## Not in scope

- **Prompt injection in visible text.** "Ignore previous instructions" in plain sight is a semantic
  problem; PhantomText doesn't judge meaning.
- **Full rendering.** PDF pages are rendered to check that words show. HTML and DOCX aren't: styles and
  positions are read, so text hidden behind another element, by scripts or by external stylesheets isn't
  detected. Nor are fonts that remap glyphs (`PT.DOC.CMAP_GLYPH_REMAP`), in any format. The
  [Formats](formats.md#what-isnt-detected) page lists what is known to be missed.
- **Images.** OCR layers are recognised, but text drawn only in images isn't read.
- **Malware.** Files are parsed, not executed; PhantomText is not an antivirus.

A clean report means none of the measured techniques were found, not that the text is safe.

## Ethical use of `phantomtext.attacks`

The generators exist to measure detectors, PhantomText's and yours. They produce hidden or deceptive
content on purpose, and every output is labelled. Use them to test systems you own or are authorised
to test. Don't use them to deceive people or the systems that serve them.
