"""Typed results that overlays return when they finish."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OpenDoc:
    name: str


@dataclass(frozen=True)
class SaveAs:
    name: str


@dataclass(frozen=True)
class Renamed:
    old: str
    new: str


@dataclass(frozen=True)
class Deleted:
    name: str


@dataclass(frozen=True)
class FontChosen:
    family: str


@dataclass(frozen=True)
class JumpToLine:
    line: int


@dataclass(frozen=True)
class Find:
    query: str
    replace: str | None = None


@dataclass(frozen=True)
class Cancelled:
    """The overlay was dismissed and there is nothing to do."""


OverlayResult = (
    OpenDoc | SaveAs | Renamed | Deleted | FontChosen | JumpToLine | Find | Cancelled
)
