# Security policy

## Reporting a vulnerability

Report privately through GitHub: **Security → Report a vulnerability** on
[pajola/PhantomText](https://github.com/pajola/PhantomText/security/advisories/new). Please don't open
a public issue.

Both of these count:

- a crash, hang or excessive memory use on crafted input (a parser issue in the HTML, DOCX or PDF
  path, or in the Rust kernel);
- **a detection bypass**: hidden or deceptive content that a documented family should catch but
  doesn't.

Fixes go into the latest minor release.

## Supported versions

| version | supported |
|---|---|
| 1.x | yes |
| 0.1.x | no (the paper artifact) |
