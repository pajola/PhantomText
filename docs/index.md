# PhantomText

**Find invisible and deceiving content in text and documents, before your RAG pipeline, LLM or
reviewer reads it.**

Zero-width characters, bidi overrides, Tags-block prompt smuggling, Cyrillic look-alikes, Zalgo,
text hidden by CSS, tiny fonts, white-on-white PDF text, metadata channels: PhantomText reports each
one with its exact location and severity, quotes any hidden text, and can strip it out.

```bash
pip install --pre phantomtext   # 1.0 release candidate; without --pre you get 0.1.1
phantomtext scan docs/
```

```python
import phantomtext as pt

pt.scan("pay\u200bload").findings[0].id   # 'PT.INVIS.ZERO_WIDTH'
pt.sanitize("p\u0430ypal")                  # 'paypal'
```

- **Fast.** A Rust core scans clean ASCII at hundreds of MB/s.
- **Every family, always.** No presets: the full scan costs the same as a partial one. A
  [policy](configuration.md) narrows the result when you need it to.
- **Low noise.** Legitimate use isn't flagged: emoji sequences, Persian and Indic joiners, Thai word
  breaks, RTL marks, NFD accents, and, with `languages=["fr"]`, French typography.
- **Measured.** Every family is graded on a ground-truth corpus in 16 languages and four formats;
  see the [detection matrix](detection-matrix.md).
- **Offline.** No network access at runtime; Unicode and CLDR data are vendored.

Start with the [quickstart](quickstart.md), or read the [concepts](concepts.md).

PhantomText accompanies Castagnaro et al., *The Hidden Threat in Plain Text: Attacking RAG Data
Loaders* (AISec 2025, [arXiv:2507.05093](https://arxiv.org/abs/2507.05093)).
