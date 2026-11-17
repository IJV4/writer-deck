"""Overlay ABC — base class for modal UI overlays."""

from __future__ import annotations

from abc import ABC, abstractmethod

from writerdeck.input.keymapper import KeyAction
from writerdeck.modes.base_mode import RenderFrame
from writerdeck.modes.results import OverlayResult


class Overlay(ABC):
    @abstractmethod
    def handle_input(self, action: KeyAction, char: str) -> OverlayResult | None:
        """Handle input. Return None while open, or a result when finished."""
        ...

    @abstractmethod
    def render(self, base_frame: RenderFrame) -> RenderFrame:
        """Render the overlay on top of the base frame."""
        ...
