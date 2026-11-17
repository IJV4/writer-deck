#!/usr/bin/env python3
"""Per-keystroke latency benchmark, built on the typing-contract harness.

    python tools/bench_typing.py [--keys 300] [--json OUT]
                                 [--compare BASELINE] [--tolerance 0.25]
    python tools/bench_typing.py --dump-doc 2000     # document for the Pi protocol

Times one ``press()`` (handle key + render + partial refresh) per character on
a RecordingDriver, so it measures software cost only, not panel time. See
docs/perf/README.md.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MODES = ("distraction_free", "dashboard", "typewriter")
SIZES = (100, 2000, 10000)
LONG_LINE_KEY = "distraction_free/long-line"
LONG_LINE_CHARS = 1300
WARMUP_KEYS = 20
CYCLE = "the quick brown fox "
MIN_ABS_REGRESSION_MS = 2.0


def compare(baseline: dict, current: dict, tolerance: float) -> list[str]:
    """Case keys that failed: p95 regressed beyond tolerance and by more than
    2 ms, or the case is in the baseline but missing from the current run."""
    regressed = []
    for key, base in baseline.items():
        cur = current.get(key)
        if cur is None:
            regressed.append(key)
            continue
        b, c = base["p95_ms"], cur["p95_ms"]
        if c > b * (1 + tolerance) and c - b > MIN_ABS_REGRESSION_MS:
            regressed.append(key)
    return regressed


def _percentile(sorted_ms: list[float], q: float) -> float:
    idx = min(len(sorted_ms) - 1, max(0, round(q * (len(sorted_ms) - 1))))
    return sorted_ms[idx]


def _cases() -> list[tuple[str, str, str]]:
    """(key, mode, document text) for every benchmark case."""
    from tests.typing_harness import long_document

    cases = [
        (f"{mode}/{size}", mode, long_document(size))
        for mode in MODES
        for size in SIZES
    ]
    paragraph = (long_document(1, seed=1) + " ") * 100
    cases.append((LONG_LINE_KEY, "distraction_free", paragraph[:LONG_LINE_CHARS]))
    return cases


def run_case(mode: str, text: str, keys: int, workdir: Path) -> dict:
    from tests.typing_harness import make_app, press
    from writerdeck.display.glyph_cache import clear_glyph_cache
    from writerdeck.input.keymapper import KeyAction
    from writerdeck.utils.text_wrapper import clear_wrap_cache

    # Module-level caches persist within the process; reset so every case's
    # warm-up starts from the same cold state.
    clear_wrap_cache()
    clear_glyph_cache()
    app, _driver = make_app(workdir, text=text, mode=mode)
    typed = (CYCLE * (keys // len(CYCLE) + 2))
    for ch in typed[:WARMUP_KEYS]:
        press(app, KeyAction.CHAR, ch)
    samples = []
    for ch in typed[WARMUP_KEYS:WARMUP_KEYS + keys]:
        t0 = time.perf_counter()
        press(app, KeyAction.CHAR, ch)
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    return {
        "p50_ms": round(statistics.median(samples), 3),
        "p95_ms": round(_percentile(samples, 0.95), 3),
        "max_ms": round(samples[-1], 3),
    }


def run_all(keys: int) -> dict:
    results = {}
    for key, mode, text in _cases():
        workdir = Path(tempfile.mkdtemp()) / "docs"
        results[key] = run_case(mode, text, keys, workdir)
        print(f"  {key:<30} p95 {results[key]['p95_ms']:8.3f} ms", file=sys.stderr)
    return results


def print_table(results: dict) -> None:
    print(f"{'case':<30} {'p50_ms':>9} {'p95_ms':>9} {'max_ms':>9}")
    for key, r in results.items():
        print(f"{key:<30} {r['p50_ms']:9.3f} {r['p95_ms']:9.3f} {r['max_ms']:9.3f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--keys", type=int, default=300)
    parser.add_argument("--json", metavar="OUT", help="write results as JSON")
    parser.add_argument("--compare", metavar="BASELINE")
    parser.add_argument("--tolerance", type=float, default=0.25)
    parser.add_argument("--dump-doc", type=int, metavar="LINES",
                        help="write the deterministic LINES-line document to stdout")
    args = parser.parse_args()

    os.environ["HOME"] = tempfile.mkdtemp()  # never touch the real home
    sys.path.insert(0, str(ROOT))

    if args.dump_doc is not None:
        from tests.typing_harness import long_document
        sys.stdout.write(long_document(args.dump_doc))
        return 0

    results = run_all(args.keys)
    print_table(results)
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2) + "\n")
    if args.compare:
        baseline = json.loads(Path(args.compare).read_text())
        bad = compare(baseline, results, args.tolerance)
        for key in results.keys() - baseline.keys():
            print(f"WARNING: case not in baseline: {key}")
        for key in bad:
            if key not in results:
                print(f"MISSING {key}")
                continue
            print(f"REGRESSION {key}: p95 {baseline[key]['p95_ms']:.3f} -> "
                  f"{results[key]['p95_ms']:.3f} ms")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
