"""Pixel-aware word wrapping for e-ink rendering."""

from __future__ import annotations

from typing import TYPE_CHECKING

from writerdeck.display.fonts import get_font
from writerdeck.utils.perf import get_perf

if TYPE_CHECKING:
    from PIL import ImageFont

_WRAP_CACHE_MIN = 4096
_wrap_cache: dict[tuple[str, str, int, int], list[str]] = {}


def clear_wrap_cache() -> None:
    """Clear the font-dependent wrap and per-character width caches.

    Both are keyed on ``id(font)``; call this on any font change so a reused
    ``id()`` (after the font LRU evicts + GC frees the old font) can't return
    a stale width. The glyph-bitmap cache is cleared separately via
    ``glyph_cache.clear_glyph_cache()``.
    """
    _wrap_cache.clear()
    _char_width_cache.clear()


def wrap_lines(
    doc_lines: list[str],
    cursor_line: int,
    cursor_col: int,
    font_family: str,
    font_size: int,
    max_width_px: int,
) -> tuple[list[str], int, int, list[tuple[int, int]]]:
    """Wrap document lines to fit within max_width_px.

    Returns:
        (wrapped_lines, new_cursor_line, new_cursor_col, row_map)

        row_map[i] = (doc_line_idx, char_start_in_doc_line) for visual row i.
        Use row_map for visual up/down navigation.
    """
    font = get_font(font_family, font_size)

    with get_perf().time("wrap_lines"):
        wrapped: list[str] = []
        row_map: list[tuple[int, int]] = []
        new_cursor_line = 0
        new_cursor_col = cursor_col

        for line_idx, line in enumerate(doc_lines):
            if not line:
                if line_idx == cursor_line:
                    new_cursor_line = len(wrapped)
                    new_cursor_col = 0
                row_map.append((line_idx, 0))
                wrapped.append("")
                continue

            cache_key = (line, font_family, font_size, max_width_px)
            sub_lines = _wrap_cache.get(cache_key)
            if sub_lines is None:
                sub_lines = _wrap_single_line(line, font, max_width_px)
                _wrap_cache[cache_key] = sub_lines
            offsets = _subline_offsets(line, sub_lines)

            if line_idx == cursor_line:
                # Find which sub-line the cursor falls in using real char offsets
                for i, (sub, start) in enumerate(zip(sub_lines, offsets)):  # noqa: B905  # hot path; lengths equal by construction
                    end = start + len(sub)
                    if cursor_col <= end or i == len(sub_lines) - 1:
                        new_cursor_line = len(wrapped) + i
                        # Clamp to >= 0 as a belt-and-suspenders guard: a
                        # nonzero first-sub-line offset (e.g. from stripped
                        # leading whitespace) would otherwise map a cursor
                        # inside that offset to a negative column, which the
                        # renderer slices with line_text[:negative].
                        new_cursor_col = max(0, cursor_col - start)
                        break

            for sub, start in zip(sub_lines, offsets):  # noqa: B905  # hot path; lengths equal by construction
                row_map.append((line_idx, start))
                wrapped.append(sub)

        limit = max(_WRAP_CACHE_MIN, 2 * len(doc_lines))
        if len(_wrap_cache) > limit:
            live = {(line, font_family, font_size, max_width_px) for line in doc_lines if line}
            for key in [k for k in _wrap_cache if k not in live]:
                del _wrap_cache[key]

    return wrapped, new_cursor_line, new_cursor_col, row_map


def map_selection(
    ordered_sel: tuple[int, int, int, int],
    row_map: list[tuple[int, int]],
    scroll_offset: int = 0,
) -> tuple[int, int, int, int]:
    """Convert ordered doc-space (line, col) selection to visual wrapped-line coordinates.

    row_map[i] = (doc_line_idx, char_start_in_doc_line) as returned by wrap_lines.
    scroll_offset is subtracted so coords align with the visible slice of wrapped lines.
    """
    sl, sc, el, ec = ordered_sel

    def doc_to_visual(doc_line: int, doc_col: int) -> tuple[int, int]:
        best = 0
        for i, (dl, offset) in enumerate(row_map):
            if dl == doc_line and offset <= doc_col:
                best = i
            elif dl > doc_line:
                break
        return best - scroll_offset, doc_col - row_map[best][1]

    v_sl, v_sc = doc_to_visual(sl, sc)
    v_el, v_ec = doc_to_visual(el, ec)
    return v_sl, v_sc, v_el, v_ec


def _subline_offsets(line: str, sub_lines: list[str]) -> list[int]:
    """Find the start offset of each sub-line within the original line.

    Uses str.find advancing from the previous match end, so it handles
    repeated sub-strings and both word-wrap and char-break cases correctly.
    """
    offsets: list[int] = []
    search_from = 0
    for sub in sub_lines:
        if not sub:
            offsets.append(search_from)
            continue
        idx = line.find(sub, search_from)
        if idx < 0:
            # Shouldn't happen with valid wrapping, but safe fallback
            offsets.append(search_from)
        else:
            offsets.append(idx)
            search_from = idx + len(sub)
    return offsets


_char_width_cache: dict[tuple[int, str], float] = {}


def _measure_raw(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> float:
    """Measure text width via the font's native API, no caching.

    Prefers getlength() (width only, ~2x faster than getbbox() on this
    hardware) with a fallback for older Pillow builds that lack it.
    """
    getlength = getattr(font, "getlength", None)
    if getlength is not None:
        return float(getlength(text))
    return float(font.getbbox(text)[2])


def _text_width(font: ImageFont.FreeTypeFont | ImageFont.ImageFont, text: str) -> float:
    """Measure text width in pixels.

    Sums per-character widths from a memoized cache instead of calling the
    font's native measurement API on the whole string each time. On this
    hardware (Pi Zero 2W) the native call itself costs real per-character
    time (~0.6-1.2ms) plus a fixed ~2ms overhead per call — measured live
    on a Pi driving a real ~1300-char paragraph line, re-measuring it (even
    once, even with an O(n) traversal) still cost multiple seconds. Caching
    per-character widths turns repeat characters/substrings into O(1) dict
    lookups. Assumes additive glyph advances (true for this monospace font,
    no kerning) — the same assumption the wrap algorithms already rely on.
    """
    total = 0.0
    cache = _char_width_cache
    font_key = id(font)
    for ch in text:
        key = (font_key, ch)
        w = cache.get(key)
        if w is None:
            w = _measure_raw(font, ch)
            cache[key] = w
        total += w
    return total


def _wrap_single_line(line: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, max_width_px: int) -> list[str]:
    """Break a single line at word boundaries to fit within max_width_px.

    Tracks the current sub-line's pixel width incrementally instead of
    re-measuring the whole growing string on every word. The old code called
    _text_width(current + " " + word) each iteration — O(current length) per
    word — an O(n^2) pattern over a long paragraph line that measured
    seconds on real hardware for a several-hundred-character line with many
    words. Word/space widths are additive (no cross-glyph kerning on this
    font backend), so summing them matches measuring the concatenation.
    """
    if _text_width(font, line) <= max_width_px:
        return [line]

    # Preserve leading whitespace: line.split(" ") discards it, which would
    # (a) drop the visible indentation and (b) make the first wrapped sub-line
    # start at a nonzero offset within the doc line (_subline_offsets locates
    # sub-lines via str.find), so wrap_lines' cursor_col - start goes negative
    # for a cursor inside the indent. Wrap the un-indented remainder, then
    # re-attach the indent to the first sub-line so its offset is 0.
    stripped = line.lstrip(" ")
    indent_len = len(line) - len(stripped)
    if indent_len:
        indent = line[:indent_len]
        sub_lines = _wrap_single_line(stripped, font, max_width_px)
        # If the indent itself plus the first word overflows, the indent still
        # renders on the first sub-line; additive advances mean the indent's
        # width is simply prepended and the remaining words re-flow after it.
        sub_lines[0] = indent + sub_lines[0]
        return sub_lines

    space_width = _text_width(font, " ")
    words = line.split(" ")
    result: list[str] = []
    current = ""
    current_width = 0.0

    for word in words:
        word_width = _text_width(font, word)
        trial_width = current_width + (space_width + word_width if current else word_width)
        if trial_width <= max_width_px:
            current = (current + " " + word) if current else word
            current_width = trial_width
        else:
            if current:
                result.append(current)
            # If a single word exceeds width, force-break it
            if word_width > max_width_px:
                result.extend(_break_word(word, font, max_width_px))
                current = ""
                current_width = 0.0
            else:
                current = word
                current_width = word_width

    if current:
        result.append(current)

    return result if result else [""]


def _break_word(word: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont, max_width_px: int) -> list[str]:
    """Character-level break for words wider than max_width_px.

    Binary-searches each segment's fit point (O(log n) width measurements per
    segment) instead of growing a trial string one character at a time. The
    old approach did O(n) measurements per segment, each itself costing
    O(current length) on this font backend — an O(n^2) pattern overall that
    measured ~41s for a single ~650-character unbroken run on a Pi Zero 2W.
    """
    parts: list[str] = []
    n = len(word)
    start = 0
    while start < n:
        lo, hi = start + 1, n  # lo..hi: candidate end positions, at least 1 char
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _text_width(font, word[start:mid]) <= max_width_px:
                lo = mid
            else:
                hi = mid - 1
        parts.append(word[start:lo])
        start = lo
    return parts
