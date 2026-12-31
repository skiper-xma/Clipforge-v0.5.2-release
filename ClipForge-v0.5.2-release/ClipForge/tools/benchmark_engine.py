"""Repeatable CPU-only microbenchmark for transcript candidate selection.

Run from the project root: python tools/benchmark_engine.py
This measures deterministic Python work, not Whisper inference or FFmpeg encoding.
"""
from __future__ import annotations

import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from clipforge.engine import SpeechSegment, make_candidates  # noqa: E402


def main() -> int:
    print(f"Python: {platform.python_version()} | Platform: {platform.platform()}")
    for count in (250, 1_000, 2_500):
        segments = [
            SpeechSegment(i * 1.1, i * 1.1 + 0.9,
                          f"This is an important point number {i}, and here is the best lesson!")
            for i in range(count)
        ]
        samples = []
        result_count = 0
        for _ in range(5):
            started = time.perf_counter()
            result = make_candidates(segments, 8, 30, step=8)
            samples.append(time.perf_counter() - started)
            result_count = len(result)
        print(f"segments={count:>5} candidates={result_count:>4} "
              f"median={statistics.median(samples):.4f}s min={min(samples):.4f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
