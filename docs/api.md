# Python API

Everything below is exported from `phantomtext` and stable within 1.x
([ADR-018](decisions/ADR-018-release-policy.md)).

::: phantomtext.scan

::: phantomtext.sanitize

::: phantomtext.scan_file

::: phantomtext.scan_paths

::: phantomtext.sanitize_file

::: phantomtext.Policy

::: phantomtext.Report

::: phantomtext.Finding

::: phantomtext.Severity

## Attacks

`phantomtext.attacks.TECHNIQUES` maps a name to a seeded generator for each character-level family;
`HTML_TECHNIQUES`, `DOCX_TECHNIQUES` and `PDF_TECHNIQUES` do the same for documents. Each returns an
`AttackResult` with the output and exact `labels`.

::: phantomtext.attacks.AttackResult
