"""Configuration loader — deep-merges config_default.yaml with user config.yaml."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import yaml

from writerdeck.core.ui_state import load_ui_state

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

_instance: Config | None = None

# Schema: key -> (expected types, optional (min, max) range)
_SCHEMA: dict[str, tuple[tuple[type, ...], tuple[Any, Any] | None]] = {
    "display_model": ((str,), None),
    "font_family": ((str,), None),
    "font_size": ((int, float), (6, 72)),
    "daily_goal_words": ((int, float), (0, 100000)),
    "partial_refresh_max_streak": ((int, float), (1, 1000)),
    "idle_full_refresh_seconds": ((int, float), (1, 600)),
    "full_refresh_max_seconds": ((int, float), (1, 86400)),
    "display_idle_sleep_seconds": ((int, float), (0, 86400)),
    "display_screensaver_seconds": ((int, float), (0, 86400)),
    "keyboard_device": ((str,), None),
    "keyboard_input": ((str,), None),
    "mode_order": ((list,), None),
    "documents_dir": ((str,), None),
    "autosave_interval_seconds": ((int, float), (10, 3600)),
    "battery_warning_percent": ((int, float), (1, 100)),
    "battery_shutdown_percent": ((int, float), (1, 100)),
    "enable_battery_monitor": ((bool,), None),
    "pisugar_socket": ((str,), None),
    "log_dir": ((str,), None),
    "show_title_bar": ((bool,), None),
    "default_format": ((str,), None),
    "idle_deep_clean_seconds": ((int, float), (0, 86400)),
    "sleep_tiers": ((dict,), None),
    "enable_perf_metrics": ((bool,), None),
}


def _check_value(key: str, value: Any) -> str | None:
    """Return a problem description for a schema key's value, or None if fine."""
    expected_types, value_range = _SCHEMA[key]
    # ``bool`` is an ``int`` subclass; it must not pass for a number.
    if not isinstance(value, expected_types) or (
        isinstance(value, bool) and bool not in expected_types
    ):
        return f"Config key {key!r}: expected {expected_types}, got {type(value).__name__}"
    if value_range is not None and isinstance(value, (int, float)):
        lo, hi = value_range
        if not (lo <= value <= hi):
            return f"Config key {key!r}: value {value} out of range [{lo}, {hi}]"
    return None


def _validate(data: dict[str, Any]) -> list[str]:
    """Validate config data. Returns list of warning messages."""
    warnings: list[str] = []
    for key, value in data.items():
        if key not in _SCHEMA:
            warnings.append(f"Unknown config key: {key!r}")
            continue
        problem = _check_value(key, value)
        if problem is not None:
            warnings.append(problem)
    return warnings


def _drop_invalid(overrides: dict[str, Any]) -> dict[str, Any]:
    """Return ``overrides`` without schema keys whose value is bad (logged)."""
    kept: dict[str, Any] = {}
    for key, value in overrides.items():
        if key not in _SCHEMA:
            logger.warning("Config: Unknown config key: %r", key)
            kept[key] = value
            continue
        problem = _check_value(key, value)
        if problem is not None:
            logger.warning("Config: %s — ignoring it, using the default", problem)
            continue
        kept[key] = value
    return kept


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


class Config:
    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data

    # -- Typed accessors --------------------------------------------------

    @property
    def display_model(self) -> str:
        value: str = self._data["display_model"]
        return value

    @property
    def font_family(self) -> str:
        value: str = self._data["font_family"]
        return value

    @property
    def font_size(self) -> int:
        return int(self._data["font_size"])

    @property
    def daily_goal_words(self) -> int:
        return int(self._data["daily_goal_words"])

    @property
    def partial_refresh_max_streak(self) -> int:
        return int(self._data["partial_refresh_max_streak"])

    @property
    def idle_full_refresh_seconds(self) -> int:
        return int(self._data["idle_full_refresh_seconds"])

    @property
    def full_refresh_max_seconds(self) -> int:
        return int(self._data.get("full_refresh_max_seconds", 300))

    @property
    def display_idle_sleep_seconds(self) -> int:
        return int(self._data.get("display_idle_sleep_seconds", 20))

    @property
    def display_screensaver_seconds(self) -> int:
        return int(self._data.get("display_screensaver_seconds", 300))

    @property
    def keyboard_device(self) -> str:
        value: str = self._data["keyboard_device"]
        return value

    @property
    def keyboard_input(self) -> str:
        value: str = self._data.get("keyboard_input", "auto")
        return value

    @property
    def mode_order(self) -> list[str]:
        return list(self._data["mode_order"])

    @property
    def documents_dir(self) -> Path:
        return Path(os.path.expanduser(self._data["documents_dir"]))

    @property
    def autosave_interval_seconds(self) -> int:
        return int(self._data["autosave_interval_seconds"])

    @property
    def battery_warning_percent(self) -> int:
        return int(self._data["battery_warning_percent"])

    @property
    def battery_shutdown_percent(self) -> int:
        return int(self._data["battery_shutdown_percent"])

    @property
    def enable_battery_monitor(self) -> bool:
        return bool(self._data["enable_battery_monitor"])

    @property
    def pisugar_socket(self) -> str:
        value: str = self._data["pisugar_socket"]
        return value

    @property
    def show_title_bar(self) -> bool:
        return bool(self._data.get("show_title_bar", True))

    @property
    def default_format(self) -> str:
        value: str = self._data.get("default_format", "txt")
        return value


    @property
    def idle_deep_clean_seconds(self) -> int:
        return int(self._data.get("idle_deep_clean_seconds", 300))

    @property
    def sleep_tiers(self) -> dict[str, Any]:
        tiers: dict[str, Any] = self._data.get("sleep_tiers", {
            "display_off_minutes": 5,
            "cpu_powersave_minutes": 15,
            "system_suspend_minutes": 30,
        })
        return tiers

    @property
    def enable_perf_metrics(self) -> bool:
        return bool(self._data.get("enable_perf_metrics", False))

    def set_runtime(self, key: str, value: Any) -> None:
        """Set an in-memory value (no validation, no persistence)."""
        self._data[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)


def _check_battery_levels(data: dict[str, Any], base: dict[str, Any]) -> None:
    """Shutdown must be below warning; otherwise restore both defaults."""
    warn = data.get("battery_warning_percent")
    shut = data.get("battery_shutdown_percent")
    if not isinstance(warn, (int, float)) or not isinstance(shut, (int, float)):
        return
    if shut >= warn:
        logger.warning(
            "Config: battery_shutdown_percent (%s) must be below "
            "battery_warning_percent (%s) — using the defaults for both",
            shut,
            warn,
        )
        for key in ("battery_warning_percent", "battery_shutdown_percent"):
            if key in base:
                data[key] = base[key]
            else:
                data.pop(key, None)


def _apply_ui_state(data: dict[str, Any]) -> None:
    """Overlay choices made on the device. Only an installed font is accepted."""
    from writerdeck.display.fonts import list_available_fonts

    family = load_ui_state().get("font_family")
    if not isinstance(family, str):
        return
    try:
        installed = family in list_available_fonts()
    except Exception as exc:  # optional convenience must never stop boot
        logger.warning("Config: could not list fonts (%s) — keeping configured font", exc)
        return
    if installed:
        data["font_family"] = family


def load_config(project_root: Path | None = None) -> Config:
    """Load and merge configuration, returning a singleton Config instance.

    With no ``project_root`` the process-wide singleton is returned (created on
    first use). An explicit ``project_root`` always (re)loads from that
    directory and refreshes the singleton, so a caller/test can point at a
    different tree without being silently handed a cached instance from another
    root.
    """
    global _instance
    if project_root is None and _instance is not None:
        return _instance

    root = project_root or _PROJECT_ROOT
    default_path = root / "config_default.yaml"
    user_path = root / "config.yaml"

    try:
        with open(default_path) as f:
            data = yaml.safe_load(f) or {}
    except (yaml.YAMLError, OSError) as exc:
        # The base config should always be valid & present. If it isn't, we
        # can't merge anything meaningful — log loudly and fall back to an
        # empty dict so the Config's property defaults take over.
        logger.error(
            "Config: FAILED to load base config %s (%s) — using built-in defaults",
            default_path,
            exc,
        )
        data = {}

    base = dict(data)
    if user_path.exists():
        try:
            with open(user_path) as f:
                overrides = yaml.safe_load(f) or {}
            if isinstance(overrides, dict):
                data = _deep_merge(data, _drop_invalid(overrides))
            else:
                logger.warning(
                    "Config: IGNORING user config %s (not a mapping) — using defaults",
                    user_path,
                )
        except (yaml.YAMLError, OSError) as exc:
            # A hand-edited user config.yaml with a syntax error must not crash
            # the app at startup. Warn loudly and ignore the broken file,
            # keeping the base defaults.
            logger.warning(
                "Config: IGNORING broken user config %s (%s) — using defaults",
                user_path,
                exc,
            )

    _check_battery_levels(data, base)
    _apply_ui_state(data)

    _instance = Config(data)
    return _instance


def get_config() -> Config:
    """Return the singleton Config, loading defaults if necessary."""
    if _instance is None:
        return load_config()
    return _instance
