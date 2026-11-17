# Typing performance

Typing latency is the property of this device that matters most, so it is
pinned two ways: contract tests (what one keystroke may cause) and a benchmark
(how long one keystroke takes).

## What the contract tests assert

`tests/test_typing_contract.py`, built on `tests/typing_harness.py`, drives a
real `App` on a recording display driver one key at a time and pins:

- steady typing produces only partial refreshes;
- a keystroke dirties only the cursor line's rows;
- a keystroke never writes to disk (no `fsync`) on the main thread;
- bounded re-wrapping work per keystroke, including on long documents.

Do not loosen a bound to make a change pass.

## Running the benchmark

```bash
source venv/bin/activate
python tools/bench_typing.py                                  # print the table
python tools/bench_typing.py --json out.json                  # also save results
python tools/bench_typing.py --compare docs/perf/baseline-desktop.json
python tools/bench_typing.py --dump-doc 2000                  # test document, to stdout
```

Options: `--keys N` (timed keystrokes per case, default 300) and
`--tolerance T` (default 0.25).

Cases are `<mode>/<lines>` for each of `distraction_free`, `dashboard` and
`typewriter` at 100, 2000 and 10000 lines, plus `distraction_free/long-line`
(one 1,300-character paragraph). Each case builds a fresh app in a temp
directory with `HOME` redirected, types 20 warm-up keys, then times one
`press()` per key (handle key, render, partial refresh on a recording driver)
and reports `p50_ms`, `p95_ms` and `max_ms`. This measures software cost only,
not panel time.

The font/glyph cache and the wrap cache are module-level and would carry over
between cases in one process, so the benchmark clears both
(`clear_glyph_cache`, `clear_wrap_cache`) before each case. Every warm-up
therefore starts from the same cold state.

`--compare` flags a case when its p95 exceeds the baseline p95 by more than the
tolerance (25%) and by more than 2 ms absolute, so sub-2 ms jitter never fails
a run. It prints each regressed case and exits 1.

## Baselines

`baseline-desktop.json` is the median of three runs (by `distraction_free/2000`
p95) on a WSL2 desktop. It changes only by supervisor decision, with the reason
written in the commit message. Never edit it, or raise the tolerance, to make a
task pass. Desktop numbers are for regression detection on one machine; they
say nothing about Pi speed.

## Pi protocol

1. On the Pi, set `enable_perf_metrics: true` in the `config.yaml` that the
   `current/` symlink resolves to, then restart the service.
2. Create the test document from the repo:
   `python tools/bench_typing.py --dump-doc 2000 > bench-2000.txt`, and open it
   in the app.
3. In each mode (distraction free, dashboard, typewriter), type the passage
   below once at a natural pace at the end of the document.
4. Copy the three `PerfMetrics summary` blocks from the log into the table in
   `docs/perf/pi-baseline.md`.

A phase passes on the Pi when `total_frame` p50 and p95 are within 10% of the
baseline row for each mode and the user reports no change in feel.

### Fixed passage (120 words)

> The lamp on the desk had burned low by the time she finished the last page,
> and the house had gone quiet around her. Outside, a light rain tapped the
> window in no particular rhythm, and somewhere down the street a gate
> creaked and settled. She read the final paragraph aloud, to
> hear where the sentences stumbled. Two of them needed to be shorter. One
> needed to be cut entirely, though she liked it, and she knew that liking a
> line was never a reason to keep it. She struck it out, drank the tea,
> and wrote a new ending instead: the door opens, the traveler steps
> inside, and nobody says anything for a long moment, because nothing needs
> saying.
