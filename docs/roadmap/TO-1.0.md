# From rc1 to 1.0.0

What is left before `1.0.0`, in order. `HANDOFF.md` says where we are; tick items here as they land.
Target: two quiet weeks after rc1 is on PyPI. A blocking bug means an `rc2`, and the two weeks start again.

## 1. Release rc1
- [ ] Merge hardening 2 (#33). *Maintainer's go-ahead.*
- [ ] Tag `v1.0.0rc1` and approve the `pypi` deployment. *Maintainer.*
- [ ] Install it from PyPI on a clean machine: `pip install --pre phantomtext`, then scan a file of each format.

## 2. Week one: try it on real files
- [x] Scan DOCX files made by LibreOffice from 106 templates, licences and web pages (two causes of false alarms fixed).
- [ ] Scan files saved by Microsoft Word itself: none were available so far.
      *Maintainer supplies a folder with nothing confidential in it.*
- [ ] Scan more real PDFs (12 so far), with figures, forms and scans among them.
- [ ] Add a clean corpus sample for each false alarm found, then fix it.

## 3. Week one: CI and repository hygiene (one PR)
- [ ] A speed check, so that a slowdown fails CI.
- [ ] GitHub Actions pinned to commit SHAs, and Dependabot to keep them and the dependencies current.
- [ ] Actions that still target Node.js 20 updated (GitHub warns on every run).
- [ ] Branch protection on `main` and secret scanning. *Maintainer's settings.*

## 4. Week two: decisions and polish
- [ ] Decide: do the pre-commit hook and the GitHub Action ship with 1.0.0 or after it? *Type-1.*
- [ ] Read the docs site start to finish as a new user would, and fix what is unclear.
- [ ] Triage every issue reported against rc1.

## 5. Release 1.0.0
- [ ] No open blocking bug, CI green on `main`, two quiet weeks passed.
- [ ] Version `1.0.0`, classifier `5 - Production/Stable`, CHANGELOG date; drop `--pre` from README and docs.
- [ ] Tag `v1.0.0` and approve the deployment. *Maintainer.*

After 1.0.0: fonts that remap glyphs and OCR mismatches (the two reserved families), sanitizing PDFs, and the
gaps listed in [Formats](../formats.md#what-isnt-detected).
