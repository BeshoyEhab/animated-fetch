"""The original animated Python mug, exposed as a panel."""

from __future__ import annotations

import math
import random
from collections import OrderedDict
from functools import lru_cache
from typing import Any

from ..frame import Frame, Size, blank_frame
from ..logos import LOW_CONTRAST, logo_contrast, logo_plate, resolve_logo
from .base import RenderContext

_DEFAULT_LOGO = object()

MAX_SCALE = 2
BASE_FPS = 10
WHITE = (255, 255, 255)

# ---- Python logo, baked from the real logo outline ----
# each digit = how much of that pixel is covered (0-9), so the shape stays accurate
BIG_BLUE = [
    "000004799987300000",
    "000029999999910000",
    "000039999999930000",
    "000039999999930000",
    "003345555999930000",
    "189999999999930000",
    "599999999999930000",
    "899999999999920000",
    "999999877777300000",
    "999982000000000000",
    "899930000000000000",
    "699910000000000000",
    "299910000000000000",
    "024510000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
]
BIG_YELLOW = [
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000015420",
    "000000000000029992",
    "000000000000029996",
    "000000000000049998",
    "000000000000289999",
    "000004777778999999",
    "000029999999999997",
    "000049999999999995",
    "000049999999999981",
    "000049999555543300",
    "000049999999930000",
    "000049999999930000",
    "000029999999920000",
    "000003789987300000",
]
BIG_EYE = [
    "000000000000000000",
    "000001610000000000",
    "000002920000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000000000000",
    "000000000029200000",
    "000000000016100000",
    "000000000000000000",
]
SMALL_BLUE = [
    "0028997100",
    "0049999400",
    "1457799400",
    "6999999400",
    "9999888100",
    "9960000000",
    "7930000000",
    "1410000000",
    "0000000000",
    "0000000000",
]
SMALL_YELLOW = [
    "0000000000",
    "0000000000",
    "0000000241",
    "0000000397",
    "0000000699",
    "0028889999",
    "0049999996",
    "0059977540",
    "0049999400",
    "0018998200",
]
SMALL_EYE = [
    "0001000000",
    "0005000000",
    "0000000000",
    "0000000000",
    "0000000000",
    "0000000000",
    "0000000000",
    "0000000000",
    "0000005000",
    "0000001000",
]


def logo_grid(blue, yellow, eye):
    """Turn coverage digits into a solid pixel map, with no gaps where the snakes interlock."""
    n = len(blue)
    if any(len(row) != n for row in (*blue, *yellow, *eye)):
        raise ValueError("logo layers must be square and equally sized")
    def cov(a, y, x):
        return int(a[y][x]) / 9

    g: list[list[str | None]] = [[None] * n for _ in range(n)]
    for y in range(n):
        for x in range(n):
            cb, cy = cov(blue, y, x), cov(yellow, y, x)
            if max(cb, cy) >= 0.4 or cb + cy >= 0.5:            # the second rule closes the seam
                g[y][x] = "B" if cb >= cy else "Y"
    for _ in range(2):                                           # fill pinholes surrounded by logo
        for y in range(1, n - 1):
            for x in range(1, n - 1):
                if g[y][x] is None and cov(blue, y, x) + cov(yellow, y, x) >= 0.2:
                    around = [g[y - 1][x], g[y + 1][x], g[y][x - 1], g[y][x + 1]]
                    if sum(a is not None for a in around) >= 3:
                        g[y][x] = "B" if cov(blue, y, x) >= cov(yellow, y, x) else "Y"
    return [[(g[y][x], cov(eye, y, x) >= 0.45) if g[y][x] else None for x in range(n)] for y in range(n)]


# ---- the two mug sizes ----
PROFILES: dict[str, dict[str, Any]] = {
    "big": dict(W=29, H=42, STEAM_H=12, RIM=13, OPEN=2, BX0=2, BX1=23, BODY_H=22, HL=3, MD=2, DK=2,
                bottom=(2, 4), handle=dict(HW=5, top=3, bot=16, bar=2, vert=2),
                LG=18, LY=2, lite=7, logo=(BIG_BLUE, BIG_YELLOW, BIG_EYE), sc=1.0, sig=2.4, star=(3, 3), emit=1.8, wt=0.27),
    "small": dict(W=18, H=26, STEAM_H=8, RIM=9, OPEN=1, BX0=2, BX1=13, BODY_H=12, HL=1, MD=1, DK=1,
                  bottom=(2,), handle=dict(HW=4, top=2, bot=8, bar=1, vert=2),
                  LG=10, LY=1, lite=4, logo=(SMALL_BLUE, SMALL_YELLOW, SMALL_EYE), sc=0.75, sig=1.5, star=(2, 2), emit=1.1, wt=0.19),
}
for P in PROFILES.values():
    P["BODY0"] = P["RIM"] + 1 + P["OPEN"]
    P["BODY1"] = P["BODY0"] + P["BODY_H"] - 1
    P["LX"], P["LYY"] = P["BX0"] + 1, P["BODY0"] + P["LY"]
    P["pix"] = logo_grid(*P["logo"])
    P["cx"] = (P["BX0"] + P["BX1"]) / 2

LV = (0, 95, 135, 175, 215, 255)


@lru_cache(maxsize=4096)
def nearest(rgb):
    """Closest xterm-256 color for an (r, g, b) tuple."""
    ci = [min(range(6), key=lambda i: abs(LV[i] - v)) for v in rgb]
    cube = tuple(LV[i] for i in ci)
    gi = min(23, max(0, round((sum(rgb) / 3 - 8) / 10)))
    gray = (8 + 10 * gi,) * 3
    def distance(p):
        return sum((p[i] - rgb[i]) ** 2 for i in range(3))

    return 16 + 36 * ci[0] + 6 * ci[1] + ci[2] if distance(cube) <= distance(gray) else 232 + gi


def lerp(a, b, k):
    k = max(0.0, min(1.0, k))
    return tuple(round(a[i] + (b[i] - a[i]) * k) for i in range(3))


# ---- reflection: a glossy band sweeps over the mug now and then ----
PERIOD, SWEEP = 70, 26


def shine_pos(t, P):
    ph = (t % PERIOD) / SWEEP
    return None if ph >= 1 else -6 + ph * (P["W"] + 0.6 * P["BODY_H"] + 14)


def gloss(x, y, pos, P):
    if pos is None:
        return 0.0
    sc = P["sc"]
    d = x + 0.6 * (y - P["BODY0"])
    return min(1.0, math.exp(-((d - pos) / (2.3 * sc)) ** 2)
                    + 0.55 * math.exp(-((d - pos + 5 * sc) / sc) ** 2))


def body_base(x, P):
    i = x - P["BX0"]
    if i < P["HL"]:
        return (224, 224, 224)
    if x > P["BX1"] - P["DK"]:
        return (162, 162, 162)
    if x > P["BX1"] - P["DK"] - P["MD"]:
        return (190, 190, 190)
    return (208, 208, 208)


BLUE_RAMP = (67, 110, 153, 195)
YELLOW_RAMP = (221, 228, 230, 231)


def shade(ramp, lvl):
    return ramp[min(len(ramp) - 1, int(lvl * len(ramp)))]


MAX_LAYERS = 64


def _layer_key(P, logo_mode, logo_bmp, pos):
    return (id(P), logo_mode, id(logo_bmp), pos)


def _static_layer(P, logo_mode, logo_bmp, pos):
    """The mug body/logo/saucer layer, independent of the steam particles."""
    W, H, RIM, BODY0, BODY1 = P["W"], P["H"], P["RIM"], P["BODY0"], P["BODY1"]
    BX0, BX1 = P["BX0"], P["BX1"]
    c = [[None] * W for _ in range(H)]

    def put(x, y, col):
        if 0 <= x < W and 0 <= y < H:
            c[y][x] = col

    for x in range(BX0, BX1 + 1):
        put(x, RIM, (200, 200, 200))
    for r in range(P["OPEN"]):
        for x in range(BX0, BX1 + 1):
            edge = x in (BX0, BX1)
            put(x, RIM + 1 + r, (200, 200, 200) if edge else (40 + 30 * r, 38 + 30 * r, 38 + 30 * r))
    for y in range(BODY0, BODY1 + 1):
        for x in range(BX0, BX1 + 1):
            put(x, y, lerp(body_base(x, P), WHITE, 0.30 * gloss(x, y, pos, P)))
    for i, inset in enumerate(P["bottom"]):
        for x in range(BX0 + inset, BX1 - inset + 1):
            put(x, BODY1 + 1 + i, (160, 160, 160))
    hd = P["handle"]
    h0, h1 = BODY0 + hd["top"], BODY0 + hd["bot"]
    for y in range(h0, h1 + 1):
        for x in range(BX1 + 1, BX1 + 1 + hd["HW"]):
            if x > BX1 + hd["HW"] - hd["vert"] or y < h0 + hd["bar"] or y > h1 - hd["bar"]:
                put(x, y, lerp((200, 200, 200), WHITE, 0.30 * gloss(x, y, pos, P)))
    sy = BODY1 + len(P["bottom"]) + 1
    for x in range(0, W):
        put(x, sy, (138, 138, 138))
    for x in range(3, W - 3):
        put(x, sy + 1, (88, 88, 88))

    if logo_mode == "default":
        for ly, row in enumerate(P["pix"]):
            for lx, cell in enumerate(row):
                if cell is None:
                    continue
                piece, eye = cell
                x, y = P["LX"] + lx, P["LYY"] + ly
                g = gloss(x, y, pos, P)
                if eye:
                    put(x, y, 255)
                elif piece == "B":
                    put(x, y, shade(BLUE_RAMP[(lx + ly < P["lite"]):], g))
                else:
                    put(x, y, shade(YELLOW_RAMP, g))
    elif logo_bmp is not None:
        size = P["LG"]
        if logo_contrast(logo_bmp, (208, 208, 208)) < LOW_CONTRAST:
            plate = logo_plate(logo_bmp, dark=(42, 38, 48), light=(238, 228, 208))
            x0, x1 = P["LX"] - 1, P["LX"] + size
            y0, y1 = P["LYY"] - 1, P["LYY"] + size
            corners = {(x0, y0), (x1, y0), (x0, y1), (x1, y1),
                       (x0 + 1, y0), (x1 - 1, y0), (x0 + 1, y1), (x1 - 1, y1),
                       (x0, y0 + 1), (x1, y0 + 1), (x0, y1 - 1), (x1, y1 - 1)}
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    if (x, y) in corners:
                        continue                                    # rounded badge corners
                    put(x, y, lerp(plate, WHITE, 0.30 * gloss(x, y, pos, P)))
        for ly in range(size):
            for lx in range(size):
                col = logo_bmp.sample((lx + 0.5) / size, (ly + 0.5) / size)
                if col is None:
                    continue
                x, y = P["LX"] + lx, P["LYY"] + ly
                put(x, y, lerp(col, WHITE, 0.30 * gloss(x, y, pos, P)))

    if pos is not None and logo_mode != "none":
        ax, ay = P["LX"] + P["star"][0], P["LYY"] + P["star"][1]
        s = 1 - abs(pos - (ax + 0.6 * (ay - P["BODY0"]))) / (4 * P["sc"])
        if s > 0.25:
            put(ax, ay, WHITE)
            for k in range(1, 3 if (s > 0.8 and P["sc"] == 1.0) else 2):
                if s > 0.5 or k == 1:
                    for dx, dy in ((k, 0), (-k, 0), (0, k), (0, -k)):
                        put(ax + dx, ay + dy, (245, 245, 245) if k == 1 else (225, 225, 225))
    return c


def build(t, P, parts, logo_mode="default", logo_bmp=None, layer_cache=None):
    """One animation frame as a pixel canvas (RGB tuples, 256-color numbers or None)."""
    W, H, RIM = P["W"], P["H"], P["RIM"]
    SH = P["STEAM_H"]
    pos = shine_pos(t, P)
    key = _layer_key(P, logo_mode, logo_bmp, pos)
    if layer_cache is not None and key in layer_cache:
        base = layer_cache[key]
        if hasattr(layer_cache, "move_to_end"):
            layer_cache.move_to_end(key)
    else:
        base = _static_layer(P, logo_mode, logo_bmp, pos)
        if layer_cache is not None:
            layer_cache[key] = base
            if hasattr(layer_cache, "popitem"):
                while len(layer_cache) > MAX_LAYERS:
                    layer_cache.popitem(last=False)
    c = [row[:] for row in base]

    dens: dict[tuple[int, int], float] = {}
    for p in parts:
        w = P["wt"] * p["temp"]
        for X, hh in p["trail"] + [(p["x"], p["h"])]:
            Y = RIM - 1 - hh
            ix, iy = math.floor(X), math.floor(Y)
            fx, fy = X - ix, Y - iy
            for dx, dy, k in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                              (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
                dens[(ix + dx, iy + dy)] = dens.get((ix + dx, iy + dy), 0.0) + w * k
    soft: dict[tuple[int, int], float] = {}
    for (x, y), v in dens.items():
        for dy, k in ((-1, 0.25), (0, 0.5), (1, 0.25)):
            soft[(x, y + dy)] = soft.get((x, y + dy), 0.0) + v * k
    for (x, y), v in soft.items():
        if not (0 <= x < W and 0 <= y < H) or c[y][x] is not None:
            continue
        h = RIM - 1 - y
        v *= 0.35 + 0.65 * math.sin(math.pi * min(max(h + 1.5, 0), SH + 3) / (SH + 3))
        if v > 0.28:
            c[y][x] = 237 if v < 0.5 else 242 if v < 0.8 else 248 if v < 1.15 else 253
    return c


def render_canvas(c, s, P):
    """Canvas -> list of text lines, scaled s times, using half-block characters."""
    c = [[nearest(v) if isinstance(v, tuple) else v for v in row] for row in c]
    rows = []
    for ty in range(P["H"] * s // 2):
        line, prev = [], (None, None)
        for x in range(P["W"] * s):
            top = c[(2 * ty) // s][x // s]
            bot = c[(2 * ty + 1) // s][x // s]
            if top is None and bot is None:
                fg, bg, ch = None, None, " "
            elif top == bot:
                fg, bg, ch = top, None, "█"
            elif top is None:
                fg, bg, ch = bot, None, "▄"
            elif bot is None:
                fg, bg, ch = top, None, "▀"
            else:
                fg, bg, ch = top, bot, "▀"
            if (fg, bg) != prev:
                code = "\x1b[0m"
                if fg is not None:
                    code += f"\033[38;5;{fg}m"
                if bg is not None:
                    code += f"\033[48;5;{bg}m"
                line.append(code)
                prev = (fg, bg)
            line.append(ch)
        rows.append("".join(line) + "\x1b[0m")
    return rows


class MugPanel:
    """The animated mug as a rectangular panel."""

    def __init__(self, profile: str = "auto", logo: Any = _DEFAULT_LOGO) -> None:
        if profile not in ("auto", "big", "small"):
            raise ValueError(f"unknown mug profile: {profile}")
        self.requested_profile = profile
        if logo is _DEFAULT_LOGO:
            self.logo_mode, self.logo_bmp = "default", None
        else:
            self.logo_bmp = resolve_logo(logo)
            self.logo_mode = "none" if self.logo_bmp is None else "custom"
        self.profile_name: str | None = None
        self.scale = 0
        self.parts: list[dict] = []
        self.heat = 0.6
        self.internal_tick = 0
        self._started = False
        self._layer_cache: OrderedDict = OrderedDict()
        self._layer_misses = 0

    def _choose(self, available: Size):
        names = (self.requested_profile,) if self.requested_profile != "auto" else ("big", "small")
        for name in names:
            P = PROFILES[name]
            for scale in range(MAX_SCALE, 0, -1):
                if P["W"] * scale <= available.columns and P["H"] * scale // 2 <= available.rows:
                    return name, P, scale
        return None

    def preferred_size(self, available: Size) -> Size:
        choice = self._choose(available)
        if choice is None:
            return Size(0, 0)
        _, P, scale = choice
        return Size(P["W"] * scale, P["H"] * scale // 2)

    def start(self) -> None:
        self._started = True

    def stop(self) -> None:
        self.parts.clear()
        self._started = False
        self.profile_name = None
        self.scale = 0
        self._layer_cache.clear()

    def _steam_step(self, t: int, P: dict) -> None:
        self.heat = min(1.0, max(0.4, self.heat + random.uniform(-0.07, 0.07)))
        rise = P["STEAM_H"] / 12
        for _ in range(int(self.heat * P["emit"] + random.random())):
            self.parts.append(dict(x=random.gauss(P["cx"], P["sig"]), h=0.0,
                                   vx=random.gauss(0, 0.03), vy=random.uniform(0.1, 0.25) * rise,
                                   temp=1.0, cool=random.uniform(0.974, 0.985), trail=[]))
        for p in self.parts:
            x, h = p["x"], p["h"]
            wind = 0.012 * (math.sin(0.55 * h + 0.21 * t + 0.9 * math.sin(0.3 * x))
                            + 0.6 * math.sin(1.3 * x - 0.17 * t + 0.4 * h))
            p["vx"] = (p["vx"] + wind + random.gauss(0, 0.004)) * 0.92
            p["vy"] = (p["vy"] + 0.026 * rise * p["temp"]) * 0.94
            if x < P["BX0"] + 2:
                p["vx"] += 0.02
            if x > P["BX1"] - 2:
                p["vx"] -= 0.02
            p["trail"] = (p["trail"] + [(p["x"], p["h"])])[-5:]
            p["x"] += p["vx"]
            p["h"] += p["vy"]
            p["temp"] *= p["cool"]
        self.parts[:] = [p for p in self.parts if p["h"] < P["STEAM_H"] - 0.3 and p["temp"] > 0.18]

    def _pre_roll(self, P: dict) -> None:
        self.parts.clear()
        self.heat = 0.6
        for tick in range(-150, 0):
            self._steam_step(tick, P)

    def _advance_to(self, elapsed: float, P: dict) -> None:
        target = max(0, int(elapsed * BASE_FPS))
        if target < self.internal_tick:
            self.internal_tick = target
        while self.internal_tick < target:
            self._steam_step(self.internal_tick, P)
            self.internal_tick += 1

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        if not self._started:
            self.start()
        choice = self._choose(size)
        if choice is None:
            return blank_frame(size.columns, size.rows)
        name, P, scale = choice
        if name != self.profile_name or scale != self.scale:
            self.profile_name = name
            self.scale = scale
            self._pre_roll(P)
            self.internal_tick = max(0, int(ctx.elapsed * BASE_FPS))
        self._advance_to(ctx.elapsed, P)
        pos = shine_pos(self.internal_tick, P)
        key = _layer_key(P, self.logo_mode, self.logo_bmp, pos)
        if key not in self._layer_cache:
            self._layer_misses += 1
        lines = render_canvas(build(self.internal_tick, P, self.parts,
                                    logo_mode=self.logo_mode, logo_bmp=self.logo_bmp,
                                    layer_cache=self._layer_cache), scale, P)
        line_width = P["W"] * scale
        line_height = P["H"] * scale // 2
        left = max(0, (size.columns - line_width) // 2)
        top = max(0, (size.rows - line_height) // 2)
        out = [" " * size.columns for _ in range(size.rows)]
        for index, line in enumerate(lines):
            row = top + index
            if 0 <= row < size.rows:
                out[row] = " " * left + line + " " * max(0, size.columns - left - line_width)
        return Frame(size.columns, size.rows, out)
