# Configuration

There are no presets: every family is always scanned, because the full scan costs no more than a
partial one ([ADR-016](decisions/ADR-016-policy-and-sanitize.md)). A `Policy` narrows what is
*reported* with three tools.

| field | |
|---|---|
| `languages` | CLDR locales the text is in; their legitimate characters aren't flagged |
| `families` | a family ID, or a prefix like `PT.INVIS.*`, mapped to a severity or `"off"` |
| `allow` | code points never flagged: `"U+00A0"` or a range `"U+E000..U+F8FF"` |

## In Python

```python
import phantomtext as pt

policy = pt.Policy(
    languages=("en", "it"),
    families={"PT.INVIS.SOFT_HYPHEN": "off", "PT.DECEIVE.*": "high"},
    allow=("U+E000..U+F8FF",),
)
pt.scan(text, policy=policy)
pt.sanitize(text, policy=policy)
```

A `languages=` argument to `scan` takes precedence over `policy.languages`. An exact family ID wins
over a prefix. Unknown family IDs, severities and keys raise `ValueError`.

## In a file

The same fields go in `pyproject.toml` under `[tool.phantomtext]`:

```toml
[tool.phantomtext]
languages = ["en", "it"]

[tool.phantomtext.families]
"PT.INVIS.SOFT_HYPHEN" = "off"
"PT.DECEIVE.*" = "high"

[tool.phantomtext.allow]
characters = ["U+E000..U+F8FF"]   # an icon font
```

or at the top level of `.phantomtext.toml`:

```toml
languages = ["en", "it"]

[families]
"PT.INVIS.SOFT_HYPHEN" = "off"
```

`scan()` never reads these files itself. The CLI uses the nearest one above the first path it scans
(`.phantomtext.toml` first, then a `pyproject.toml` with a `[tool.phantomtext]` table); in Python,
`pt.Policy.discover(path)` does the same and `pt.Policy.from_toml(file)` reads a given file.

## Sanitize follows the policy

`sanitize` and `sanitize_file` undo exactly what `scan` with the same policy reports. A family that is
`"off"`, an allowed code point, or a character the languages accept is left in place, so legitimate
text comes back unchanged.
