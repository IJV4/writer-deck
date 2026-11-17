"""Per-character glyph bitmap cache for fast repeated text rendering.

font.getmask()/draw.text() cost real per-character FreeType rasterization
time on weak hardware (~1-2ms/char measured on a Pi Zero 2W) regardless of
how many times the same character has already been drawn — PIL does not
cache rasterized glyph bitmaps across draw.text() calls. Caching each
(font, character) glyph's rendered mask + advance width once turns repeated
characters into cheap bitmap composites: measured ~76x faster on real
hardware for a full page of ordinary prose. This mirrors the per-character
width cache already used in writerdeck/utils/text_wrapper.py, but also
caches the rasterized mask needed to actually draw the glyph.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

if TYPE_CHECKING:
    from PIL import ImageFont

_glyph_cache: dict[tuple[int, str], tuple[Image.Image, tuple[int, int], float]] = {}


_THRESHOLD = 128


def clear_glyph_cache() -> None:
    """Drop all cached glyph bitmaps.

    Entries are keyed on ``id(font)``. After a font change the old
    FreeTypeFont may be evicted from ``fonts.get_font``'s LRU and garbage
    collected, freeing its address for reuse by a *different* font — at which
    point stale entries would render the wrong glyph. Call this whenever the
    active font changes (see the App font-change handler).
    """
    _glyph_cache.clear()


def _get_glyph(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, ch: str) -> tuple[Image.Image, tuple[int, int], float]:
    key = (id(font), ch)
    entry = _glyph_cache.get(key)
    if entry is None:
        getmask2 = getattr(font, "getmask2", None)
        if getmask2 is not None:
            mask_core, offset = getmask2(ch, mode="L")
        else:
            mask_core = font.getmask(ch, mode="L")
            offset = (0, 0)
        mask_img = Image.new("L", mask_core.size)
        mask_img.im = mask_core
        # ImageDraw.bitmap() onto a "1"-mode target applies a much stricter
        # cutoff to an antialiased "L" mask than draw.text() does internally
        # (empirically near-total ink loss — most edge/interior antialiased
        # pixels of a small font are well below 255). Threshold to "1" mode
        # ourselves first so compositing is predictable and matches
        # draw.text()'s visual weight (verified against draw.text() output:
        # <0.1% pixel difference over a full line of prose).
        mask_img = mask_img.point(lambda p: 255 if p >= _THRESHOLD else 0, mode="1")
        getlength = getattr(font, "getlength", None)
        advance = float(getlength(ch)) if getlength is not None else float(font.getbbox(ch)[2])
        entry = (mask_img, offset, advance)
        _glyph_cache[key] = entry
    return entry


def draw_text_cached(
    draw: ImageDraw.ImageDraw, xy: tuple[float, int], text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, fill: int
) -> float:
    """Draw text using cached per-character glyph bitmaps.

    Behaves like draw.text(xy, text, font=font, fill=fill) but reuses
    rasterized glyph bitmaps across calls. Returns the end x position
    (useful for cursor/selection placement, replacing font.getbbox() calls).
    """
    x, y = xy
    for ch in text:
        mask_img, offset, advance = _get_glyph(font, ch)
        if mask_img.size[0] and mask_img.size[1]:
            draw.bitmap((round(x) + offset[0], y + offset[1]), mask_img, fill=fill)
        x += advance
    return x


def text_width_cached(text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> float:
    """Measure text width using the same cached per-character advances."""
    total = 0.0
    for ch in text:
        _, _, advance = _get_glyph(font, ch)
        total += advance
    return total
