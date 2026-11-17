"""Small persisted UI state (choices made on the device, e.g. the font)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from writerdeck.utils.atomic import atomic_write_text

logger = logging.getLogger(__name__)


def _state_path() -> Path:
    return Path("~/.config/writer-deck/ui_state.json").expanduser()


def load_ui_state() -> dict[str, Any]:
    """Return the saved UI state, or ``{}`` if missing, unreadable or corrupt."""
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def save_ui_state(state: dict[str, Any]) -> None:
    """Atomically write ``state``. Raises ``OSError`` if it cannot be saved."""
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(state, indent=2))
