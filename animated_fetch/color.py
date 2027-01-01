"""Color helpers: xterm-256 quantising and SGR escape building."""

from __future__ import annotations

import os
from functools import lru_cache

RGB = tuple[int, int, int]
RGBA = tuple[int, int, int, int]      # a see-through pixel; alpha 1 to 254
Pixel = RGB | RGBA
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


def see_through(color: Pixel | None) -> bool:
    return color is not None and len(color) == 4


def mix(a: Pixel | None, b: Pixel | None, k: float) -> Pixel | None:
    """Like lerp, for pixels that can be see-through or empty (None)."""
    wa = (0 if a is None else a[3] if len(a) == 4 else 255) * (1 - k)
    wb = (0 if b is None else b[3] if len(b) == 4 else 255) * k
    alpha = round(wa + wb)
    if alpha <= 0:
        return None
    rgb = lerp((a or b)[:3], (b or a)[:3], wb / (wa + wb))    # type: ignore[index]
    return rgb if alpha >= 255 else (*rgb, alpha)


def over(base: Pixel | None, color: RGB, alpha: int) -> Pixel:
    """Lay a see-through color (alpha 1 to 255) on a pixel, keeping what is still see-through."""
    below = 0 if base is None else base[3] if len(base) == 4 else 255
    total = alpha + below * (255 - alpha) / 255
    rgb = color if base is None else lerp(base[:3], color, alpha / total)
    return rgb if total >= 254.5 else (*rgb, round(total))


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
