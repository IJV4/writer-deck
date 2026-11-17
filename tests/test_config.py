"""Tests for config validation, deep merge, Config properties, and load_config."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
import yaml

from writerdeck.core.config import Config, _deep_merge, _validate, load_config
from writerdeck.core.ui_state import save_ui_state

_REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never read or write the developer's real ~/.config/writer-deck."""
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))


class TestValidation:
    def test_valid_config(self):
        data = {
            "display_model": "epd7in5_V2",
            "font_family": "Hack",
            "font_size": 14,
        }
        warnings = _validate(data)
        assert warnings == []

    def test_unknown_key(self):
        data = {"unknown_key": "value"}
        warnings = _validate(data)
        assert len(warnings) == 1
        assert "Unknown config key" in warnings[0]

    def test_wrong_type(self):
        data = {"font_size": "not_a_number"}
        warnings = _validate(data)
        assert len(warnings) == 1
        assert "expected" in warnings[0]

    def test_out_of_range(self):
        data = {"font_size": 200}
        warnings = _validate(data)
        assert len(warnings) == 1
        assert "out of range" in warnings[0]

    def test_in_range(self):
        data = {"font_size": 16}
        warnings = _validate(data)
        assert warnings == []

    def test_multiple_errors(self):
        data = {
            "unknown_key": "val",
            "font_size": "bad",
            "autosave_interval_seconds": 1,  # below range min=10
        }
        warnings = _validate(data)
        assert len(warnings) == 3

    def test_boolean_field(self):
        data = {"enable_battery_monitor": True}
        warnings = _validate(data)
        assert warnings == []

    def test_boolean_wrong_type(self):
        data = {"enable_battery_monitor": "yes"}
        warnings = _validate(data)
        assert len(warnings) == 1

    def test_list_field(self):
        data = {"mode_order": ["distraction_free"]}
        warnings = _validate(data)
        assert warnings == []

    def test_dict_field(self):
        data = {"sleep_tiers": {"display_off_minutes": 5}}
        warnings = _validate(data)
        assert warnings == []

    def test_new_panel_safety_keys_valid(self):
        data = {
            "display_idle_sleep_seconds": 20,
            "full_refresh_max_seconds": 300,
        }
        assert _validate(data) == []

    def test_boundary_values(self):
        data = {"font_size": 6}  # min boundary
        assert _validate(data) == []
        data = {"font_size": 72}  # max boundary
        assert _validate(data) == []

    def test_float_accepted_for_int_field(self):
        data = {"font_size": 14.0}
        assert _validate(data) == []


class TestDeepMerge:
    def test_flat_merge(self):
        base = {"a": 1, "b": 2}
        override = {"b": 3, "c": 4}
        result = _deep_merge(base, override)
        assert result == {"a": 1, "b": 3, "c": 4}

    def test_nested_dict_merge(self):
        base = {"outer": {"a": 1, "b": 2}}
        override = {"outer": {"b": 3, "c": 4}}
        result = _deep_merge(base, override)
        assert result == {"outer": {"a": 1, "b": 3, "c": 4}}

    def test_override_replaces_non_dict(self):
        base = {"key": "old"}
        override = {"key": "new"}
        result = _deep_merge(base, override)
        assert result == {"key": "new"}

    def test_list_replaced_not_appended(self):
        base = {"modes": ["a", "b"]}
        override = {"modes": ["c"]}
        result = _deep_merge(base, override)
        assert result == {"modes": ["c"]}

    def test_empty_override(self):
        base = {"a": 1, "b": 2}
        result = _deep_merge(base, {})
        assert result == {"a": 1, "b": 2}

    def test_empty_base(self):
        result = _deep_merge({}, {"a": 1})
        assert result == {"a": 1}

    def test_deeply_nested(self):
        base = {"l1": {"l2": {"l3": "old"}}}
        override = {"l1": {"l2": {"l3": "new"}}}
        result = _deep_merge(base, override)
        assert result == {"l1": {"l2": {"l3": "new"}}}

    def test_preserves_sibling_keys(self):
        base = {"parent": {"keep": "yes", "change": "old"}}
        override = {"parent": {"change": "new"}}
        result = _deep_merge(base, override)
        assert result["parent"]["keep"] == "yes"
        assert result["parent"]["change"] == "new"

    def test_does_not_mutate_base(self):
        base = {"a": {"b": 1}}
        override = {"a": {"b": 2}}
        _deep_merge(base, override)
        assert base == {"a": {"b": 1}}

    def test_override_dict_over_non_dict(self):
        base = {"key": "string"}
        override = {"key": {"nested": True}}
        result = _deep_merge(base, override)
        assert result == {"key": {"nested": True}}


class TestConfigProperties:
    def _config(self, **overrides):
        data = {
            "display_model": "epd7in5_V2",
            "font_family": "Hack",
            "font_size": 14,
            "daily_goal_words": 500,
            "partial_refresh_max_streak": 20,
            "idle_full_refresh_seconds": 10,
            "keyboard_device": "auto",
            "keyboard_input": "auto",
            "mode_order": ["distraction_free", "dashboard"],
            "documents_dir": "~/Documents/writer-deck",
            "autosave_interval_seconds": 90,
            "battery_warning_percent": 15,
            "battery_shutdown_percent": 3,
            "enable_battery_monitor": True,
            "pisugar_socket": "/tmp/pisugar-server.sock",
            "show_title_bar": True,
            "default_format": "txt",
            "sleep_tiers": {"display_off_minutes": 5},
        }
        data.update(overrides)
        return Config(data)

    def test_display_model(self):
        assert self._config().display_model == "epd7in5_V2"

    def test_font_family(self):
        assert self._config().font_family == "Hack"

    def test_font_size_returns_int(self):
        c = self._config(font_size=14.0)
        assert c.font_size == 14
        assert isinstance(c.font_size, int)

    def test_daily_goal_words(self):
        assert self._config().daily_goal_words == 500

    def test_partial_refresh_max_streak(self):
        assert self._config().partial_refresh_max_streak == 20

    def test_idle_full_refresh_seconds(self):
        assert self._config().idle_full_refresh_seconds == 10

    def test_full_refresh_max_seconds_default(self):
        c = Config({"display_model": "x"})
        assert c.full_refresh_max_seconds == 300

    def test_full_refresh_max_seconds_override(self):
        c = self._config(full_refresh_max_seconds=120)
        assert c.full_refresh_max_seconds == 120

    def test_display_idle_sleep_seconds_default(self):
        c = Config({"display_model": "x"})
        assert c.display_idle_sleep_seconds == 20

    def test_display_idle_sleep_seconds_override(self):
        c = self._config(display_idle_sleep_seconds=45)
        assert c.display_idle_sleep_seconds == 45

    def test_keyboard_device(self):
        assert self._config().keyboard_device == "auto"

    def test_keyboard_input(self):
        assert self._config().keyboard_input == "auto"

    def test_keyboard_input_default(self):
        c = Config({"display_model": "x"})
        assert c.keyboard_input == "auto"

    def test_mode_order_returns_list(self):
        c = self._config()
        assert c.mode_order == ["distraction_free", "dashboard"]
        # Should be a copy
        c.mode_order.append("typewriter")
        assert c.mode_order == ["distraction_free", "dashboard"]

    def test_documents_dir_expands_tilde(self):
        c = self._config()
        assert "~" not in str(c.documents_dir)
        assert isinstance(c.documents_dir, Path)

    def test_autosave_interval_seconds(self):
        assert self._config().autosave_interval_seconds == 90

    def test_battery_warning_percent(self):
        assert self._config().battery_warning_percent == 15

    def test_battery_shutdown_percent(self):
        assert self._config().battery_shutdown_percent == 3

    def test_enable_battery_monitor(self):
        assert self._config().enable_battery_monitor is True

    def test_pisugar_socket(self):
        assert self._config().pisugar_socket == "/tmp/pisugar-server.sock"

    def test_show_title_bar(self):
        assert self._config().show_title_bar is True

    def test_show_title_bar_default(self):
        c = Config({"display_model": "x"})
        assert c.show_title_bar is True

    def test_default_format(self):
        assert self._config().default_format == "txt"

    def test_default_format_default(self):
        c = Config({"display_model": "x"})
        assert c.default_format == "txt"

    def test_sleep_tiers(self):
        c = self._config()
        assert c.sleep_tiers == {"display_off_minutes": 5}

    def test_sleep_tiers_default(self):
        c = Config({"display_model": "x"})
        tiers = c.sleep_tiers
        assert "display_off_minutes" in tiers
        assert "cpu_powersave_minutes" in tiers

    def test_get_existing_key(self):
        assert self._config().get("font_family") == "Hack"

    def test_get_missing_key_with_default(self):
        assert self._config().get("nonexistent", 42) == 42

    def test_get_missing_key_no_default(self):
        assert self._config().get("nonexistent") is None


class TestLoadConfig:
    def test_load_default_config(self, tmp_path):
        """Test loading config from a custom project root."""
        import writerdeck.core.config as config_module

        # Save and restore singleton
        old_instance = config_module._instance
        config_module._instance = None
        try:
            from writerdeck.core.config import load_config
            # Use the actual project root
            project_root = Path(__file__).resolve().parent.parent
            cfg = load_config(project_root=project_root)
            assert cfg.display_model == "epd7in5_V2"
            assert cfg.font_family == "Hack"
            assert cfg.font_size == 14
        finally:
            config_module._instance = old_instance

    def test_load_with_user_override(self, tmp_path):
        """Test that user config.yaml overrides defaults."""
        import yaml

        import writerdeck.core.config as config_module

        old_instance = config_module._instance
        config_module._instance = None
        try:
            # Write a minimal default config
            default = {
                "display_model": "epd7in5_V2",
                "font_family": "Hack",
                "font_size": 14,
            }
            (tmp_path / "config_default.yaml").write_text(yaml.dump(default))
            # Write user override
            override = {"font_size": 20}
            (tmp_path / "config.yaml").write_text(yaml.dump(override))

            from writerdeck.core.config import load_config
            cfg = load_config(project_root=tmp_path)
            assert cfg.font_size == 20
            assert cfg.font_family == "Hack"  # not overridden
        finally:
            config_module._instance = old_instance

    def test_broken_user_config_falls_back_to_defaults(self, tmp_path):
        """A syntactically-broken user config.yaml must not crash startup; it is
        ignored and the base defaults are used."""
        import yaml

        import writerdeck.core.config as config_module

        old_instance = config_module._instance
        config_module._instance = None
        try:
            default = {
                "display_model": "epd7in5_V2",
                "font_family": "Hack",
                "font_size": 14,
            }
            (tmp_path / "config_default.yaml").write_text(yaml.dump(default))
            # Invalid YAML (unbalanced brackets / bad indentation).
            (tmp_path / "config.yaml").write_text("font_size: [1, 2\n  bad: : :\n")

            from writerdeck.core.config import load_config
            cfg = load_config(project_root=tmp_path)  # must not raise
            assert cfg.font_size == 14
            assert cfg.font_family == "Hack"
        finally:
            config_module._instance = old_instance

    def test_broken_default_config_uses_builtin_defaults(self, tmp_path):
        """If even the base config_default.yaml is malformed, load_config must
        not crash — it falls back to the Config property defaults."""
        import writerdeck.core.config as config_module

        old_instance = config_module._instance
        config_module._instance = None
        try:
            (tmp_path / "config_default.yaml").write_text("bad: : [\n  nope\n")

            from writerdeck.core.config import load_config
            cfg = load_config(project_root=tmp_path)  # must not raise
            # Property-level defaults still apply.
            assert cfg.keyboard_input == "auto"
            assert cfg.show_title_bar is True
        finally:
            config_module._instance = old_instance
        """An explicit project_root must (re)load from that tree, not hand back
        a cached singleton loaded from a different root."""
        import yaml

        import writerdeck.core.config as config_module

        old_instance = config_module._instance
        config_module._instance = None
        try:
            from writerdeck.core.config import load_config
            # Prime the singleton from the real project root.
            primed = load_config()
            # A minimal config in a different tree must win, not the singleton.
            default = {"display_model": "epd7in5_V2", "font_family": "Courier", "font_size": 20}
            (tmp_path / "config_default.yaml").write_text(yaml.dump(default))
            cfg = load_config(project_root=tmp_path)
            assert cfg is not primed
            assert cfg.font_family == "Courier"
            # No-arg calls now return the most recently loaded instance.
            assert load_config() is cfg
        finally:
            config_module._instance = old_instance


def _default_yaml() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((_REPO_ROOT / "config_default.yaml").read_text())
    return data


def _root_with_user_config(tmp_path: Path, user: dict[str, Any]) -> Path:
    (tmp_path / "config_default.yaml").write_text((_REPO_ROOT / "config_default.yaml").read_text())
    (tmp_path / "config.yaml").write_text(yaml.dump(user))
    return tmp_path


class TestRejectBadValues:
    def test_out_of_range_value_falls_back_to_default(self, tmp_path: Path) -> None:
        root = _root_with_user_config(tmp_path, {"font_size": 500})
        assert load_config(root).font_size == 14

    def test_wrong_type_falls_back_to_default(self, tmp_path: Path) -> None:
        root = _root_with_user_config(tmp_path, {"autosave_interval_seconds": "soon"})
        expected = _default_yaml()["autosave_interval_seconds"]
        assert load_config(root).autosave_interval_seconds == expected

    def test_bool_rejected_for_numeric_key(self, tmp_path: Path) -> None:
        root = _root_with_user_config(tmp_path, {"font_size": True})
        assert load_config(root).font_size == 14

    def test_warning_names_the_key(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        root = _root_with_user_config(tmp_path, {"font_size": 500})
        with caplog.at_level(logging.WARNING):
            load_config(root)
        assert any("font_size" in r.getMessage() for r in caplog.records)

    def test_valid_values_and_unknown_keys_survive(self, tmp_path: Path) -> None:
        root = _root_with_user_config(tmp_path, {"font_size": 20, "my_extra": 1})
        cfg = load_config(root)
        assert cfg.font_size == 20
        assert cfg.get("my_extra") == 1

    def test_nested_dict_still_merges(self, tmp_path: Path) -> None:
        root = _root_with_user_config(tmp_path, {"sleep_tiers": {"display_off_minutes": 7}})
        tiers = load_config(root).sleep_tiers
        assert tiers["display_off_minutes"] == 7
        assert tiers["cpu_powersave_minutes"] == 15

    def test_shutdown_not_below_warning_reverts_both(self, tmp_path: Path) -> None:
        root = _root_with_user_config(
            tmp_path, {"battery_warning_percent": 10, "battery_shutdown_percent": 15}
        )
        cfg = load_config(root)
        assert (cfg.battery_warning_percent, cfg.battery_shutdown_percent) == (15, 10)

    def test_shutdown_equal_to_warning_reverts_both(self, tmp_path: Path) -> None:
        root = _root_with_user_config(
            tmp_path, {"battery_warning_percent": 12, "battery_shutdown_percent": 12}
        )
        cfg = load_config(root)
        assert (cfg.battery_warning_percent, cfg.battery_shutdown_percent) == (15, 10)


class TestAccessorFallbacks:
    def test_accessor_fallbacks_match_default_yaml(self) -> None:
        empty = Config({})
        checked = 0
        for key, expected in _default_yaml().items():
            if key == "documents_dir" or not hasattr(Config, key):
                continue
            try:
                actual = getattr(empty, key)
            except KeyError:
                continue  # accessor has no fallback; nothing to compare
            assert actual == expected, f"{key}: fallback {actual!r} != yaml {expected!r}"
            checked += 1
        assert checked >= 8  # guards against the loop silently checking nothing


class TestFontPersistence:
    def test_font_choice_survives_restart(self, tmp_path: Path) -> None:
        from writerdeck.display.fonts import list_available_fonts

        fonts = list_available_fonts()
        if not fonts:
            pytest.skip("no fonts installed")
        save_ui_state({"font_family": fonts[0]})
        root = _root_with_user_config(tmp_path, {})
        assert load_config(root).font_family == fonts[0]

    def test_unknown_font_in_ui_state_is_ignored(self, tmp_path: Path) -> None:
        save_ui_state({"font_family": "No Such Font Family"})
        root = _root_with_user_config(tmp_path, {})
        assert load_config(root).font_family == "Hack"

    def test_corrupt_ui_state_is_ignored(self, tmp_path: Path) -> None:
        path = Path("~/.config/writer-deck/ui_state.json").expanduser()
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
        root = _root_with_user_config(tmp_path, {})
        assert load_config(root).font_family == "Hack"

    def test_set_runtime_sets_value_in_memory(self) -> None:
        cfg = Config({"font_family": "Hack"})
        cfg.set_runtime("font_family", "Courier")
        assert cfg.font_family == "Courier"

    def test_font_listing_failure_does_not_break_config_load(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        save_ui_state({"font_family": "Anything"})

        def boom() -> list[str]:
            raise OSError("scan failed")

        monkeypatch.setattr("writerdeck.display.fonts.list_available_fonts", boom)
        root = _root_with_user_config(tmp_path, {})
        assert load_config(root).font_family == "Hack"
