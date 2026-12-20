"""Color helpers: xterm-256 quantising and SGR escape building."""

from __future__ import annotations

import os
from functools import lru_cache

RGB = tuple[int, int, int]
LV = (0, 95, 135, 175, 215, 255)


@lru_cache(maxsize=16384)
def nearest(rgb: RGB) -> int:
    """Closest xterm-256 color number for an (r, g, b) tuple."""
    ci = [min(range(6), key=lambda i: abs(LV[i] - v)) for v in rgb]
    cube: RGB = (LV[ci[0]], LV[ci[1]], LV[ci[2]])
    gi = min(23, max(0, round((sum(rgb) / 3 - 8) / 10)))
    gray: RGB = (8 + 10 * gi, 8 + 10 * gi, 8 + 10 * gi)
    def distance(p: RGB) -> int:
        return sum((p[i] - rgb[i]) ** 2 for i in range(3))

    return 16 + 36 * ci[0] + 6 * ci[1] + ci[2] if distance(cube) <= distance(gray) else 232 + gi


def lerp(a: RGB, b: RGB, k: float) -> RGB:
    k = max(0.0, min(1.0, k))
    return (round(a[0] + (b[0] - a[0]) * k),
            round(a[1] + (b[1] - a[1]) * k),
            round(a[2] + (b[2] - a[2]) * k))


def scale(c: RGB, k: float) -> RGB:
    return (min(255, max(0, round(c[0] * k))),
            min(255, max(0, round(c[1] * k))),
            min(255, max(0, round(c[2] * k))))


def detect_mode(requested: str = "auto") -> str:
    """'truecolor' or '256'. Truecolor only when the terminal says it supports it."""
    if requested in ("truecolor", "256"):
        return requested
    return "truecolor" if os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit") else "256"


def sgr_update(fg: RGB | None, bg: RGB | None, mode: str,
               prev_fg: RGB | None, prev_bg: RGB | None) -> str:
    """Emit only the SGR colour changes needed to go from the previous cell."""
    params: list[str] = []
    if fg != prev_fg:
        if fg is None:
            params.append("39")
        elif mode == "truecolor":
            params.append(f"38;2;{fg[0]};{fg[1]};{fg[2]}")
        else:
            params.append(f"38;5;{nearest(fg)}")
    if bg != prev_bg:
        if bg is None:
            params.append("49")
        elif mode == "truecolor":
            params.append(f"48;2;{bg[0]};{bg[1]};{bg[2]}")
        else:
            params.append(f"48;5;{nearest(bg)}")
    return f"\x1b[{';'.join(params)}m" if params else ""


def sgr(fg: RGB | None, bg: RGB | None, mode: str) -> str:
    code = "\x1b[0m"
    if mode == "truecolor":
        if fg is not None:
            code += f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m"
        if bg is not None:
            code += f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m"
    else:
        if fg is not None:
            code += f"\x1b[38;5;{nearest(fg)}m"
        if bg is not None:
            code += f"\x1b[48;5;{nearest(bg)}m"
    return code
