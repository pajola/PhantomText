"""Throughput of pt.scan on 1-2 MB inputs: uv run --no-sync python docs/tools/benchmark.py"""

import time

import phantomtext as pt

cases = {
    "ASCII prose": ("The quick brown fox jumps over the lazy dog. " * 25000),
    "accented Latin": ("Perché più così è già città né lì " * 30000),
    "Cyrillic": ("Съешь же ещё этих мягких французских булок " * 25000),
    "worst case (hidden char every 10)": (("abcdefghi" + chr(0x200B)) * 100000),
}
for name, text in cases.items():
    mb = len(text.encode()) / 1e6
    pt.scan(text)
    best = min(
        (lambda t0: (pt.scan(text), time.perf_counter() - t0)[1])(time.perf_counter())
        for _ in range(5)
    )
    print(f"{name}: {mb:.1f} MB, {mb / best:.0f} MB/s")
