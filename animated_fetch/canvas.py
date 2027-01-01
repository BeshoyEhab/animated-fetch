"""A tiny resolution-independent pixel canvas.

Scenes draw in *world units*; the canvas maps them onto however many pixels the
terminal can give it (one terminal cell = 1 pixel wide, 2 pixels tall, via half
blocks). The same drawing code therefore works for a 20-column mug and a
200-column one.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import cast

from .color import RGB, RGBA, Pixel, lerp, nearest, over, sgr_update

ERASE = object()  # fill value that clears pixels instead of painting them
Fill = RGB | Callable[[float, float], object] | object


class Bitmap:
    """A pixel image with transparent (None) pixels, sampled with (u, v) in 0..1."""

    def __init__(self, rows: list[list[RGB | None]]) -> None:
        self.rows = rows
        self.height = len(rows)
        self.width = len(rows[0]) if rows else 0

    def sample(self, u: float, v: float) -> RGB | None:
        if not (0.0 <= u < 1.0 and 0.0 <= v < 1.0) or not self.width:
            return None
        return self.rows[int(v * self.height)][int(u * self.width)]

    @classmethod
    def from_draw(cls, draw: Callable[[Canvas], None], size: int = 64) -> Bitmap:
        """Rasterize a vector drawing. The drawing uses a 0..100 coordinate box."""
        cv = Canvas(size, size, 100, 100)
        draw(cv)
        return cls(cast(list[list[RGB | None]], cv.rows))


class Canvas:
    def __init__(self, width: int, height: int, world_w: float, world_h: float,
                 bg: RGB = (16, 14, 12)) -> None:
        self.width = max(1, int(width))
        self.height = max(2, int(height))
        self.sx = self.width / world_w
        self.sy = self.height / world_h
        self.bg = bg  # only used as the base when blending onto empty pixels
        self.rows: list[list[Pixel | None]] = [[None] * self.width for _ in range(self.height)]

    @property
    def scale(self) -> float:
        return (self.sx + self.sy) / 2

    # ---- low level ----
    def _fill_row(self, j: int, i0: int, i1: int, fill: Fill, bbox: tuple) -> None:
        if j < 0 or j >= self.height:
            return
        i0 = max(i0, 0)
        i1 = min(i1, self.width - 1)
        if i1 < i0:
            return
        row = self.rows[j]
        if fill is ERASE:
            row[i0:i1 + 1] = [None] * (i1 - i0 + 1)
        elif callable(fill):
            x0, y0, bw, bh = bbox
            v = (j + 0.5 - y0) / bh if bh else 0.0
            for i in range(i0, i1 + 1):
                c = fill((i + 0.5 - x0) / bw if bw else 0.0, v)
                if c is ERASE:
                    row[i] = None
                elif c is not None:
                    row[i] = cast(RGB, c)
        else:
            row[i0:i1 + 1] = [cast(RGB, fill)] * (i1 - i0 + 1)

    def blend(self, i: int, j: int, color: RGB, alpha: float) -> None:
        if not (0 <= i < self.width and 0 <= j < self.height) or alpha <= 0.02:
            return
        base = self.rows[j][i]
        if base is not None and len(base) == 4:
            self.rows[j][i] = over(base, color, round(alpha * 255))
        else:
            self.rows[j][i] = lerp(cast(RGB, base or self.bg), color, alpha)

    def veil(self, i: int, j: int, color: RGB, alpha: int) -> None:
        """Like blend, but empty pixels stay see-through. Alpha is 0 to 255."""
        if 0 <= i < self.width and 0 <= j < self.height and alpha > 5:
            self.rows[j][i] = over(self.rows[j][i], color, min(255, alpha))

    # ---- primitives (world coordinates) ----
    def rect(self, x: float, y: float, w: float, h: float, fill: Fill) -> None:
        X, Y, Wp, Hp = x * self.sx, y * self.sy, w * self.sx, h * self.sy
        i0, i1 = math.ceil(X - 0.5), math.floor(X + Wp - 0.5)
        j0, j1 = math.ceil(Y - 0.5), math.floor(Y + Hp - 0.5)
        for j in range(max(j0, 0), min(j1, self.height - 1) + 1):
            self._fill_row(j, i0, i1, fill, (X, Y, Wp, Hp))

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, fill: Fill) -> None:
        CX, CY, RX, RY = cx * self.sx, cy * self.sy, rx * self.sx, ry * self.sy
        if RX <= 0 or RY <= 0:
            return
        bbox = (CX - RX, CY - RY, 2 * RX, 2 * RY)
        for j in range(max(0, math.ceil(CY - RY - 0.5)), min(self.height - 1, math.floor(CY + RY - 0.5)) + 1):
            dy = (j + 0.5 - CY) / RY
            q = 1 - dy * dy
            if q < 0:
                continue
            half = RX * math.sqrt(q)
            self._fill_row(j, math.ceil(CX - half - 0.5), math.floor(CX + half - 0.5), fill, bbox)

    def poly(self, points: list[tuple[float, float]], fill: Fill) -> None:
        pts = [(x * self.sx, y * self.sy) for x, y in points]
        if len(pts) < 3:
            return
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bbox = (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        edges = [(pts[k], pts[(k + 1) % len(pts)]) for k in range(len(pts))]
        for j in range(max(0, math.ceil(min(ys) - 0.5)), min(self.height - 1, math.floor(max(ys) - 0.5)) + 1):
            y = j + 0.5
            hits = []
            for (x0, y0), (x1, y1) in edges:
                if (y0 <= y < y1) or (y1 <= y < y0):
                    hits.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            hits.sort()
            for k in range(0, len(hits) - 1, 2):
                self._fill_row(j, math.ceil(hits[k] - 0.5), math.floor(hits[k + 1] - 0.5), fill, bbox)

    def line(self, x0: float, y0: float, x1: float, y1: float, width: float, fill: Fill) -> None:
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], fill)

    def sector(self, cx: float, cy: float, r: float, a0: float, a1: float, fill: Fill) -> None:
        """Pie slice / pac-man: angles in radians, a0 -> a1 counter-clockwise on screen."""
        n = max(8, int(abs(a1 - a0) * r * max(self.sx, self.sy) / 1.5) + 2)
        pts = [(cx, cy)] + [(cx + r * math.cos(a0 + (a1 - a0) * k / n),
                             cy + r * math.sin(a0 + (a1 - a0) * k / n)) for k in range(n + 1)]
        self.poly(pts, fill)

    def glow(self, cx: float, cy: float, rx: float, ry: float, color: RGB, alpha: float,
             see_through: bool = False) -> None:
        """Soft translucent blob (used for steam over surfaces).

        Over empty pixels it is mixed with a dark background, or kept see-through if asked.
        """
        CX, CY, RX, RY = cx * self.sx, cy * self.sy, rx * self.sx, ry * self.sy
        if RX <= 0 or RY <= 0:
            return
        for j in range(max(0, math.floor(CY - RY)), min(self.height - 1, math.ceil(CY + RY)) + 1):
            dy = (j + 0.5 - CY) / RY
            for i in range(max(0, math.floor(CX - RX)), min(self.width - 1, math.ceil(CX + RX)) + 1):
                q = ((i + 0.5 - CX) / RX) ** 2 + dy * dy
                if q < 1 and see_through:
                    self.veil(i, j, color, round(255 * alpha * (1 - q)))
                elif q < 1:
                    self.blend(i, j, color, alpha * (1 - q))

    def bitmap(self, bmp: Bitmap, x: float, y: float, w: float, h: float,
               u_map: Callable[[float], float] | None = None,
               post: Callable[[RGB, float, float], RGB] | None = None,
               warp: Callable[[float, float], tuple[float, float]] | None = None) -> None:
        """Draw a bitmap into a world rectangle. `post(color, wx, wy)` can tint each pixel.

        `warp(u, v)` can displace sampling coordinates before `u_map` is applied.
        """
        X, Y, Wp, Hp = x * self.sx, y * self.sy, w * self.sx, h * self.sy
        for j in range(max(0, math.ceil(Y - 0.5)), min(self.height - 1, math.floor(Y + Hp - 0.5)) + 1):
            v = (j + 0.5 - Y) / Hp
            row = self.rows[j]
            for i in range(max(0, math.ceil(X - 0.5)), min(self.width - 1, math.floor(X + Wp - 0.5)) + 1):
                u = (i + 0.5 - X) / Wp
                su, sv = warp(u, v) if warp else (u, v)
                c = bmp.sample(u_map(su) if u_map else su, sv)
                if c is None:
                    continue
                row[i] = post(c, (i + 0.5) / self.sx, (j + 0.5) / self.sy) if post else c


def blit(rows: list[list[RGB | None]], bmp: Bitmap, x: float, y: float, w: float, h: float,
         alpha: float = 1.0, bg: RGB = (16, 14, 12)) -> None:
    """Draw a bitmap onto pixel rows (mutating them), optionally alpha blended."""
    if not rows or w <= 0 or h <= 0:
        return
    height, width = len(rows), len(rows[0])
    for j in range(max(0, math.floor(y)), min(height, math.ceil(y + h))):
        v = (j + 0.5 - y) / h
        for i in range(max(0, math.floor(x)), min(width, math.ceil(x + w))):
            c = bmp.sample((i + 0.5 - x) / w, v)
            if c is None:
                continue
            if alpha >= 1.0:
                rows[j][i] = c
            else:
                rows[j][i] = lerp(rows[j][i] or bg, c, alpha)


# A terminal cell cannot be see-through, but these leave part of the terminal's background visible.
SHADES = ((48, " "), (100, "░"), (158, "▒"), (212, "▓"), (256, "█"))


def _shade(t: Pixel | None, b: Pixel | None) -> tuple[Pixel | None, Pixel | None, str | None]:
    """Draw a cell with see-through pixels: as a shade character, or as plain pixels beside a solid one."""
    soft_t, soft_b = t is not None and len(t) == 4, b is not None and len(b) == 4
    if (t is None or soft_t) and (b is None or soft_b):
        alphas = [cast(RGBA, c)[3] if c else 0 for c in (t, b)]
        alpha = sum(alphas) / 2
        color = cast(RGBA, t if alphas[0] >= alphas[1] else b)[:3]
        char = next(ch for limit, ch in SHADES if alpha < limit)
        return (None, None, " ") if char == " " else (color, None, char)
    plain = [cast(RGBA, c)[:3] if soft and cast(RGBA, c)[3] >= 128 else None if soft else c
             for c, soft in ((t, soft_t), (b, soft_b))]
    return plain[0], plain[1], None


def _halfblock_row(pairs, quant, mode: str) -> str:
    line: list[str] = []
    prev_fg: RGB | None = None
    prev_bg: RGB | None = None
    for t, b in pairs:
        shade = None
        if (t is not None and len(t) == 4) or (b is not None and len(b) == 4):
            t, b, shade = _shade(t, b)
        t, b = quant(t), quant(b)
        if shade:
            fg, bg, ch = t, None, shade
        elif t is None and b is None:
            fg, bg, ch = None, None, " "
        elif t == b:
            fg, bg, ch = t, None, "█"
        elif t is None:
            fg, bg, ch = b, None, "▄"
        elif b is None:
            fg, bg, ch = t, None, "▀"
        else:
            fg, bg, ch = t, b, "▀"
        if fg != prev_fg or bg != prev_bg:
            line.append(sgr_update(fg, bg, mode, prev_fg, prev_bg))
            prev_fg, prev_bg = fg, bg
        line.append(ch)
    return "".join(line) + "\x1b[0m"


def enlarge(rows: list[list[Pixel | None]], n: int) -> list[list[Pixel | None]]:
    """Turn every pixel into an n x n square."""
    if n == 1:
        return rows
    return [wide for row in rows for wide in [[c for c in row for _ in range(n)]] for _ in range(n)]


def fit_pixel_size(wanted: int, columns: int, rows: int) -> int:
    """The pixel size to use in an area: as wanted, but never larger than the area."""
    return max(1, min(wanted, columns, rows))


def render_halfblocks(rows: list[list[Pixel | None]], mode: str = "truecolor") -> list[str]:
    """Pixel rows -> text lines. Each text row packs two pixel rows into '▀▄█'."""
    quant = (lambda c: c) if mode == "truecolor" else (lambda c: None if c is None else _q(c))
    out: list[str] = []
    width = len(rows[0]) if rows else 0
    blank = [None] * width
    for y in range(0, len(rows), 2):
        top = rows[y]
        bot = rows[y + 1] if y + 1 < len(rows) else blank
        out.append(_halfblock_row(zip(top, bot, strict=True), quant, mode))
    return out


def render_halfblocks_rgb(buf: bytes | bytearray | memoryview, width: int, height: int,
                          mode: str = "truecolor") -> list[str]:
    """Fast path for opaque packed rgb24 frames (no per-pixel tuples)."""
    quant = (lambda c: c) if mode == "truecolor" else (lambda c: None if c is None else _q(c))
    out: list[str] = []
    stride = width * 3

    def colour(off: int) -> RGB:
        return (buf[off], buf[off + 1], buf[off + 2])

    for y in range(0, height, 2):
        top = y * stride
        has_bot = y + 1 < height
        bot = (y + 1) * stride

        def pairs(top=top, bot=bot, has_bot=has_bot):
            for x in range(width):
                t = colour(top + x * 3)
                b = colour(bot + x * 3) if has_bot else None
                yield t, b

        out.append(_halfblock_row(pairs(), quant, mode))
    return out


def render_halfblocks_rgba(buf: bytes | bytearray | memoryview, width: int, height: int,
                           mode: str = "truecolor", alpha_threshold: int = 128, shades: bool = False) -> list[str]:
    """Fast path for packed rgba32 frames; pixels below alpha_threshold are transparent.

    With *shades*, see-through pixels become shade characters instead.
    """
    quant = (lambda c: c) if mode == "truecolor" else (lambda c: None if c is None else _q(c))
    out: list[str] = []
    stride = width * 4

    def colour(off: int) -> Pixel | None:
        if shades and 0 < buf[off + 3] < 255:
            return (buf[off], buf[off + 1], buf[off + 2], buf[off + 3])
        if buf[off + 3] < alpha_threshold:
            return None
        return (buf[off], buf[off + 1], buf[off + 2])

    for y in range(0, height, 2):
        top = y * stride
        has_bot = y + 1 < height
        bot = (y + 1) * stride

        def pairs(top=top, bot=bot, has_bot=has_bot):
            for x in range(width):
                t = colour(top + x * 4)
                b = colour(bot + x * 4) if has_bot else None
                yield t, b

        out.append(_halfblock_row(pairs(), quant, mode))
    return out


def _q(color: RGB) -> RGB:
    """Snap to the xterm-256 palette so adjacent equal colors merge into one escape."""
    n = nearest(color)
    if n >= 232:
        v = 8 + 10 * (n - 232)
        return (v, v, v)
    n -= 16
    lv = (0, 95, 135, 175, 215, 255)
    return (lv[n // 36], lv[(n // 6) % 6], lv[n % 6])
