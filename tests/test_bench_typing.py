"""Tests for the pure comparison logic of tools/bench_typing.py."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from bench_typing import compare  # noqa: E402


def test_compare_flags_regression():
    base = {"distraction_free/2000": {"p50_ms": 2.0, "p95_ms": 4.0}}
    slow = {"distraction_free/2000": {"p50_ms": 2.1, "p95_ms": 9.0}}
    assert compare(base, slow, tolerance=0.25) == ["distraction_free/2000"]


def test_compare_ignores_noise_under_two_ms():
    base = {"distraction_free/100": {"p50_ms": 0.5, "p95_ms": 1.0}}
    now = {"distraction_free/100": {"p50_ms": 0.6, "p95_ms": 2.5}}
    assert compare(base, now, tolerance=0.25) == []
