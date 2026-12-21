# Vendored CLDR exemplar characters (CLDR 46)

One `characters.json` per locale in `LOCALES`, from
`https://raw.githubusercontent.com/unicode-org/cldr-json/46.0.0/cldr-json/cldr-misc-full/main/<locale>/characters.json`.
Read by `rust/tools/gen_tables.py` (main, auxiliary, punctuation and numbers sets) and compiled into
`rust/src/tables.rs` as `LOCALES`. Nothing here is read at runtime (ADR-004).

Refresh or add a locale:

```bash
while read l; do curl -sSfL -o "rust/data/cldr/$l.json" "https://raw.githubusercontent.com/unicode-org/cldr-json/46.0.0/cldr-json/cldr-misc-full/main/$l/characters.json"; done < rust/data/cldr/LOCALES
python3.14 rust/tools/gen_tables.py
```

© Unicode, Inc. Used under the Unicode License v3 (https://www.unicode.org/license.txt). Files are unmodified.
