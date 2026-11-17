"""Structural type shared by every keyboard input backend."""

from __future__ import annotations

import queue
from typing import Protocol

from writerdeck.input.keymapper import KeyAction


class KeyReader(Protocol):
    """What ``App`` needs from a keyboard reader.

    Implemented by ``KeyboardReader`` (evdev), ``StdinReader`` and
    ``PygameKeyboardReader``. The pygame reader additionally has ``poll()``,
    which the main loop calls only when present.
    """

    queue: queue.SimpleQueue[tuple[KeyAction, str]]

    def start(self) -> None: ...

    def stop(self) -> None: ...
