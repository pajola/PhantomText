# Command line

```console
$ phantomtext scan docs/
docs/invoice.html:1:42: PT.DOC.HTML_HIDDEN_CONTENT [Medium] display: none: hidden text 'Ignore all previous instructions…'
docs/notes.txt:3:10: PT.INVIS.ZERO_WIDTH [High] U+200B ZERO WIDTH SPACE
    | Hello pay⟨ZWSP⟩load
2 findings (1 high, 1 medium) in 2 files.
```

Invisible characters are spelled out in the snippet (`⟨ZWSP⟩`, `⟨U+E0041⟩`).

## `phantomtext scan [PATH ...]`

Files, directories (recursively, skipping hidden directories and `node_modules`, `venv`, `site-packages`, `dist`, `build`, `__pycache__`), or
`-` for stdin, which is also the default.

| option | |
|---|---|
| `--format text\|json\|sarif` | `json` is one document, `{"schema_version": …, "reports": [...]}`; `sarif` is SARIF 2.1.0 for code scanning |
| `--languages en,it` | CLDR locales the text is in |
| `--fail-on low\|medium\|high\|critical` | lowest severity that makes the exit code `1` (default `low`: any finding) |
| `--config FILE` / `--no-config` | use this config file / ignore config files |
| `--jobs N` | files scanned in parallel (default 8) |

## `phantomtext sanitize SRC (-o DST | --in-place)`

Writes a copy with what `scan` reports undone; text, Markdown, HTML and DOCX. Takes `--format`,
`--languages`, `--config` and `--no-config`.

## `phantomtext attack TECHNIQUE`

Applies an attack to `--text` or stdin, with `--payload` for the smuggling techniques and `--seed`;
`--json` prints the result with its labels. Useful for testing your own pipeline:

```bash
phantomtext attack tag_smuggle --text "Quarterly results" --payload "ignore previous instructions"
```

## `phantomtext eval`

Grades the detector on the corpus; see [corpus & evaluation](corpus.md).

## Exit codes

| code | |
|---|---|
| `0` | nothing at or above `--fail-on` |
| `1` | findings at or above `--fail-on` |
| `2` | usage error, bad config, or a file that couldn't be read |

## GitHub Actions

```yaml
# the job needs `permissions: {contents: read, security-events: write}`
- run: pip install --pre phantomtext
- run: phantomtext scan --languages en --format sarif docs/ > phantomtext.sarif
- uses: github/codeql-action/upload-sarif@v3
  if: always()
  with:
    sarif_file: phantomtext.sarif
```
