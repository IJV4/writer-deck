"""Tests for the persisted UI state file."""

from __future__ import annotations

from pathlib import Path

import pytest

from writerdeck.core.ui_state import load_ui_state, save_ui_state


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))


def _path(tmp_path: Path) -> Path:
    return tmp_path / ".config" / "writer-deck" / "ui_state.json"


def test_missing_file_gives_empty_dict() -> None:
    assert load_ui_state() == {}


def test_round_trip_creates_parent_dir(tmp_path: Path) -> None:
    save_ui_state({"font_family": "Hack"})
    assert _path(tmp_path).exists()
    assert load_ui_state() == {"font_family": "Hack"}


def test_corrupt_json_gives_empty_dict(tmp_path: Path) -> None:
    _path(tmp_path).parent.mkdir(parents=True)
    _path(tmp_path).write_text("{oops")
    assert load_ui_state() == {}


def test_non_object_json_gives_empty_dict(tmp_path: Path) -> None:
    _path(tmp_path).parent.mkdir(parents=True)
    _path(tmp_path).write_text("[1, 2]")
    assert load_ui_state() == {}


def test_unreadable_path_gives_empty_dict(tmp_path: Path) -> None:
    _path(tmp_path).mkdir(parents=True)  # a directory where the file should be
    assert load_ui_state() == {}
