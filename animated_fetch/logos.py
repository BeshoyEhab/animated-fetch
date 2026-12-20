"""Logo registry. A logo is a Bitmap (transparent background) that scenes can wear.

Packages add logos through the ``animated_fetch.logos`` entry-point group; a logo
factory takes no arguments and returns a Bitmap.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from importlib import metadata

from .canvas import Bitmap
from .color import RGB

LogoFactory = Callable[[], Bitmap]
_LOGOS: dict[str, LogoFactory] = {}
_CACHE: dict[str, Bitmap] = {}
_PLUGIN_NAMES: set[str] = set()
PLUGIN_ERRORS: list[str] = []
_loaded = False
BLUE, BLUE_LIGHT, YELLOW, WHITE = (96, 136, 176), (140, 178, 220), (255, 214, 92), (255, 255, 255)


def register_logo(name: str, factory: LogoFactory | None = None):
    def deco(fn: LogoFactory) -> LogoFactory:
        _LOGOS[name] = fn
        return fn
    return deco(factory) if factory is not None else deco


def _bilinear(grid: list[str], u: float, v: float) -> float:
    n = len(grid)
    x, y = u * n - 0.5, v * n - 0.5
    x0, y0 = int(x // 1), int(y // 1)
    fx, fy = x - x0, y - y0
    def at(i: int, j: int) -> float:
        return int(grid[min(max(j, 0), n - 1)][min(max(i, 0), n - 1)]) / 9
    return (at(x0, y0) * (1 - fx) * (1 - fy) + at(x0 + 1, y0) * fx * (1 - fy)
            + at(x0, y0 + 1) * (1 - fx) * fy + at(x0 + 1, y0 + 1) * fx * fy)


@register_logo("python")
def python_logo(size: int = 72) -> Bitmap:
    """The Python logo, upsampled from a coverage map so edges stay smooth at any size."""
    from .panels.mug import BIG_BLUE, BIG_EYE, BIG_YELLOW
    rows: list[list[RGB | None]] = []
    for j in range(size):
        row: list[RGB | None] = []
        for i in range(size):
            u, v = (i + 0.5) / size, (j + 0.5) / size
            cb, cy, ce = _bilinear(BIG_BLUE, u, v), _bilinear(BIG_YELLOW, u, v), _bilinear(BIG_EYE, u, v)
            if max(cb, cy) < 0.4 and cb + cy < 0.5:
                row.append(None)
            elif ce >= 0.45:
                row.append(WHITE)
            elif cb >= cy:
                row.append(BLUE_LIGHT if u + v < 0.39 else BLUE)
            else:
                row.append(YELLOW)
        rows.append(row)
    return Bitmap(rows)


def load_plugins() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for ep in metadata.entry_points(group="animated_fetch.logos"):
        try:
            factory = ep.load()
        except Exception as exc:  # a broken logo plugin must not break the prompt
            PLUGIN_ERRORS.append(f"logo plugin {ep.name}: {exc}")
            continue
        if ep.name not in _LOGOS:
            _LOGOS[ep.name] = factory
            _PLUGIN_NAMES.add(ep.name)


def reset_plugins() -> None:
    """Forget entry-point plugins and errors so discovery can be retried (used by tests)."""
    global _loaded
    for name in _PLUGIN_NAMES:
        _LOGOS.pop(name, None)
        _CACHE.pop(name, None)
    _PLUGIN_NAMES.clear()
    PLUGIN_ERRORS.clear()
    _loaded = False


def available_logos() -> list[str]:
    load_plugins()
    return sorted(_LOGOS)


def get_logo(name: str) -> Bitmap:
    load_plugins()
    if name not in _LOGOS:
        raise ValueError(f"unknown logo {name!r}; available: {', '.join(sorted(_LOGOS))}")
    if name not in _CACHE:
        _CACHE[name] = _LOGOS[name]()
    return _CACHE[name]


def resolve_logo(logo: str | Bitmap | bool | None) -> Bitmap | None:
    """Resolve a logo option: a logo name, an already loaded Bitmap, or none/off/empty."""
    if logo is None or logo is False:
        return None
    if isinstance(logo, Bitmap):
        return logo
    if isinstance(logo, str):
        name = logo.strip().lower()
        if name in ("", "none", "off", "no", "false"):
            return None
        return get_logo(name)
    raise ValueError("logo must be a logo name, Bitmap, or 'none'")


@lru_cache(maxsize=512)
def _opaque_colours(bmp: Bitmap) -> tuple[tuple[int, int, int], ...]:
    return tuple(c for row in bmp.rows for c in row if c is not None)


@lru_cache(maxsize=512)
def logo_luminance(bmp: Bitmap) -> float:
    """Average perceived brightness of a logo's opaque pixels (0..255)."""
    cols = _opaque_colours(bmp)
    if not cols:
        return 0.0
    return sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in cols) / len(cols)


@lru_cache(maxsize=512)
def logo_contrast(bmp: Bitmap, background: tuple[int, int, int]) -> float:
    """Average colour distance between a logo and a surface it is painted on."""
    cols = _opaque_colours(bmp)
    if not cols:
        return 0.0
    br, bg, bb = background
    return sum(((r - br) ** 2 + (g - bg) ** 2 + (b - bb) ** 2) ** 0.5
               for r, g, b in cols) / len(cols)


LOW_CONTRAST = 90.0


@lru_cache(maxsize=512)
def logo_plate(bmp: Bitmap, dark: tuple[int, int, int] = (40, 20, 28),
               light: tuple[int, int, int] = (238, 210, 158)) -> tuple[int, int, int]:
    """Pick a dark or light backing plate that contrasts with the logo itself."""
    return dark if logo_luminance(bmp) >= 128 else light
