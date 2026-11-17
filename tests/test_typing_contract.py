"""Typing contract: pins how much work one keystroke may cause.

These describe current behaviour. Do not loosen a bound to make a change pass.
"""

from __future__ import annotations

import os
import threading

import pytest

from tests.typing_harness import (
    dirty_rows,
    long_document,
    make_app,
    type_text,
)


@pytest.fixture
def app_factory(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    def factory(text: str = "", mode: str = "distraction_free", overrides=None):
        return make_app(tmp_path / "docs", text=text, mode=mode, overrides=overrides)

    return factory


def test_steady_typing_is_all_partial(app_factory):
    app, drv = app_factory(text=long_document(50))
    type_text(app, "the quick brown fox jumps over the lazy dog ")
    assert drv.kinds() == ["partial"] * 44


def test_keystroke_dirties_only_the_cursor_line(app_factory):
    app, drv = app_factory(text="short line")
    type_text(app, "a")
    before = drv.calls[-1][1]
    type_text(app, "b")
    assert dirty_rows(before, drv.calls[-1][1]) <= 48


def test_keystroke_never_writes_to_disk_on_main_thread(app_factory, monkeypatch):
    fsync_threads: list[int] = []
    real_fsync = os.fsync

    def recording_fsync(fd):
        fsync_threads.append(threading.get_ident())
        return real_fsync(fd)

    monkeypatch.setattr(os, "fsync", recording_fsync)
    app, drv = app_factory(text=long_document(50))
    type_text(app, "hello world " * 10)
    assert threading.get_ident() not in fsync_threads


def test_work_per_keystroke_is_bounded_on_long_document(app_factory, monkeypatch):
    from writerdeck.utils import text_wrapper

    calls = {"n": 0}
    real = text_wrapper._wrap_single_line

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(text_wrapper, "_wrap_single_line", counting)
    app, drv = app_factory(text=long_document(3000))
    type_text(app, "warm")
    calls["n"] = 0
    type_text(app, "x")
    assert calls["n"] <= 2


@pytest.mark.parametrize("mode", ["distraction_free", "dashboard", "typewriter"])
def test_every_mode_types_with_partials(app_factory, mode):
    app, drv = app_factory(text=long_document(50), mode=mode)
    type_text(app, "abcdefghij")
    assert "full" not in drv.kinds() and "clean" not in drv.kinds()
