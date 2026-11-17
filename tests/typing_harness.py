"""Harness for the typing contract: drive an App one keystroke at a time.

Test-only tooling. It builds a real ``App`` on a recording display driver and
mirrors one iteration of the main loop per key (see ``press``), so contract
tests can bound how much work one keystroke causes.
"""

from __future__ import annotations

import random
import threading
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from writerdeck.core.app import App
from writerdeck.core.config import Config, _deep_merge
from writerdeck.display.driver import compute_dirty_bands
from writerdeck.input.keymapper import KeyAction
from writerdeck.utils.platform import HardwareProfile

DISPLAY_HEIGHT = 480
ROW_BYTES = 100  # 800 px / 8, 1-bit

_ALL_MODES = ["distraction_free", "dashboard", "typewriter"]

_WORDS = (
    "time person year way day thing man world life hand part child eye woman "
    "place work week case point government company number group problem fact "
    "be have do say get make go know take see come think look want give use "
    "find tell ask seem feel try leave call good new first last long great "
    "little own other old right big high different small large next early "
    "young important few public bad same able to of in for on with at by from "
    "up about into over after beneath under above the and a that I it not he "
    "as you this but his they her she or an will my one all would there their "
    "what so out if who which when can like just him them some could into than "
    "then now only its also back two how our well even way because any these "
    "us most river stone window morning quiet garden letter paper candle "
    "shadow winter harbor lantern copper meadow whisper thunder ribbon marble "
    "orchard compass saddle velvet anchor feather pebble canvas ember hollow "
    "market bridge violin tunnel cabin glacier prairie lighthouse"
).split()


class RecordingDriver:
    """DisplayDriver that records every display call instead of drawing."""

    def __init__(self) -> None:
        # (kind, 1-bit image bytes, thread ident); kind in {"full","clean","partial"}
        self.calls: list[tuple[str, bytes, int]] = []

    def _record(self, kind: str, image: Image.Image) -> None:
        self.calls.append((kind, image.convert("1").tobytes(), threading.get_ident()))

    def kinds(self) -> list[str]:
        return [kind for kind, _, _ in self.calls]

    def init(self) -> None:
        pass

    def wake(self) -> None:
        pass

    def display_full(self, image: Image.Image) -> None:
        self._record("full", image)

    def display_clean(self, image: Image.Image) -> None:
        self._record("clean", image)

    def display_partial(self, image: Image.Image) -> None:
        self._record("partial", image)

    def sleep(self) -> None:
        pass

    def close(self) -> None:
        pass


def _make_config(docs_dir: Path, mode: str, overrides: dict | None) -> Config:
    base = {
        "display_model": "epd7in5_V2",
        "font_family": "Hack",
        "font_size": 14,
        "daily_goal_words": 500,
        "partial_refresh_max_streak": 50,
        "idle_full_refresh_seconds": 10,
        "keyboard_device": "auto",
        "keyboard_input": "stdin",
        "mode_order": [mode] + [m for m in _ALL_MODES if m != mode],
        "documents_dir": str(docs_dir),
        "autosave_interval_seconds": 9999,
        "battery_warning_percent": 15,
        "battery_shutdown_percent": 3,
        "enable_battery_monitor": False,
        "pisugar_socket": str(docs_dir / "pisugar-test.sock"),
        "log_dir": str(docs_dir / "logs"),
        "show_title_bar": True,
        "default_format": "txt",
        "display_idle_sleep_seconds": 0,
        "display_screensaver_seconds": 0,
        "sleep_tiers": {
            "display_off_minutes": 0,
            "cpu_powersave_minutes": 0,
            "system_suspend_minutes": 0,
        },
    }
    if overrides:
        base = _deep_merge(base, overrides)
    return Config(base)


def make_app(
    docs_dir: Path,
    text: str = "",
    mode: str = "distraction_free",
    overrides: dict | None = None,
) -> tuple[App, RecordingDriver]:
    """Build an App on a RecordingDriver, primed with ``text``, cursor at end.

    Does not call ``app.run()``. Callers must point ``HOME`` at a temp dir
    first so the session ledger never touches the real home.
    """
    docs_dir.mkdir(parents=True, exist_ok=True)
    driver = RecordingDriver()
    hw = HardwareProfile(
        name="desktop", is_pi=False, is_pi_zero=False,
        partial_refresh_max_streak=50, render_interval_ms=100, font_size=16,
    )
    config = _make_config(docs_dir, mode, overrides)
    # get_config/detect_platform/create_driver are read in App.__init__ only.
    with (
        patch("writerdeck.core.app.get_config", return_value=config),
        patch("writerdeck.core.app.detect_platform", return_value=hw),
        patch("writerdeck.core.app.create_driver", return_value=driver),
    ):
        app = App()

    app._doc.load(text, "contract")
    app._doc.cursor_line = len(app._doc._lines) - 1
    app._doc.cursor_col = len(app._doc._lines[-1])
    # Mark the doc dirty the way real typing does.
    app._doc.insert("x")
    app._doc.delete_backward()
    app._mode.on_enter()
    app._render_and_refresh(force_full=True)
    driver.calls.clear()
    return app, driver


def press(app: App, action: KeyAction, char: str = "") -> None:
    """Mirror one main-loop iteration for one key.

    Renders once per key, whereas the real loop batches all queued keys into
    one render. It also omits the loop's exception guards and its sleep and
    battery branches, so failures surface loudly instead of being swallowed.
    """
    app._on_any_key()
    changed = app._handle_action(action, char)
    app._file_mgr.maybe_autosave(app._doc)
    if changed:
        app._render_and_refresh()


def type_text(app: App, s: str) -> None:
    for ch in s:
        press(app, KeyAction.CHAR, ch)


def dirty_rows(prev: bytes, new: bytes) -> int:
    """Number of rows that differ between two frames, as the driver would diff them."""
    return compute_dirty_bands(prev, new, DISPLAY_HEIGHT, ROW_BYTES)[1]


def long_document(lines: int, seed: int = 0) -> str:
    """Deterministic prose: ``lines`` paragraphs of 8-40 words."""
    rng = random.Random(seed)
    return "\n".join(
        " ".join(rng.choice(_WORDS) for _ in range(rng.randint(8, 40)))
        for _ in range(lines)
    )
