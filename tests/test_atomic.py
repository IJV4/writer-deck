"""Tests for the durable atomic write helper."""

from __future__ import annotations

import os

import pytest

from writerdeck.utils.atomic import atomic_write_text


def test_writes_content(tmp_path):
    path = tmp_path / "test.txt"
    atomic_write_text(path, "hello world")
    assert path.read_text() == "hello world"


def test_overwrite(tmp_path):
    path = tmp_path / "test.txt"
    path.write_text("old")
    atomic_write_text(path, "new")
    assert path.read_text() == "new"


def test_no_temp_files_left(tmp_path):
    path = tmp_path / "test.txt"
    atomic_write_text(path, "content")
    assert [p.name for p in tmp_path.iterdir()] == ["test.txt"]


def test_unicode_content(tmp_path):
    path = tmp_path / "test.txt"
    atomic_write_text(path, "hello 世界 🌍")
    assert path.read_text(encoding="utf-8") == "hello 世界 🌍"


def test_empty_content(tmp_path):
    path = tmp_path / "test.txt"
    atomic_write_text(path, "")
    assert path.read_text() == ""


def test_multiline_content(tmp_path):
    path = tmp_path / "test.txt"
    atomic_write_text(path, "line1\nline2\nline3")
    assert path.read_text() == "line1\nline2\nline3"


def test_failed_rename_leaves_original_and_no_temp(tmp_path, monkeypatch):
    target = tmp_path / "doc.txt"
    target.write_text("old")

    def boom(src, dst):
        raise OSError("rename failed")

    monkeypatch.setattr(os, "rename", boom)
    with pytest.raises(OSError):
        atomic_write_text(target, "new")
    assert target.read_text() == "old"
    assert list(tmp_path.glob("*.tmp")) == []
    assert [p.name for p in tmp_path.iterdir()] == ["doc.txt"]


def test_fsyncs_file_then_directory(tmp_path, monkeypatch):
    inodes: list[int] = []
    real_fsync = os.fsync

    def recording_fsync(fd):
        inodes.append(os.fstat(fd).st_ino)
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", recording_fsync)
    target = tmp_path / "doc.txt"
    atomic_write_text(target, "data")
    assert len(inodes) == 2
    assert inodes[0] == target.stat().st_ino
    assert inodes[1] == tmp_path.stat().st_ino


def test_directory_fsync_failure_propagates(tmp_path, monkeypatch):
    calls = []
    real_fsync = os.fsync

    def failing_second(fd):
        calls.append(fd)
        if len(calls) == 2:
            raise OSError("dir fsync failed")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", failing_second)
    with pytest.raises(OSError):
        atomic_write_text(tmp_path / "doc.txt", "data")
