# Performance

`scan` runs in a Rust kernel that releases the GIL; `scan_paths` scans files on a thread pool.

| input (1–2 MB) | throughput |
|---|---|
| ASCII prose | ~1,100 MB/s |
| accented Latin | ~260 MB/s |
| Cyrillic | ~60 MB/s |
| a zero-width space every 10 characters | ~3 MB/s |

One thread, Intel Core Ultra 5 125U, Python 3.12, best of five runs. Reproduce with
`uv run --no-sync python docs/tools/benchmark.py`.

**Why it varies.** Clean ASCII takes a fast path. Other text has every code point classified, and
words in non-Latin scripts are checked for look-alikes. The last row is an attack: 100,000 findings,
and about 70% of the time goes into building their Python objects.

**Documents.** HTML and DOCX extraction run in Python, and PDF in pdfium (one document at a time,
because pdfium isn't thread-safe). The corpus's documents (short, a few paragraphs) average about 0.7 ms
for HTML, 0.2 ms for DOCX and 4.6 ms for PDF, extraction included. PDF pages are rendered to check
that their words show: two real manuals (19 and 93 pages) took about 16 ms a page.
