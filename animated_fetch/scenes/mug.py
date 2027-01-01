"""A mug that is drawn, not baked: any size, three camera angles, any logo.

view="side"    flat rim, no coffee visible (you cannot see into a cup from the side)
view="angled"  elliptical rim, coffee surface visible, steam rises over it
view="top"     looking straight down: round rim, round coffee, logo as latte art
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from typing import ClassVar

from ..canvas import Bitmap, Canvas
from ..color import RGB, lerp
from ..logos import LOW_CONTRAST, logo_contrast, logo_plate, resolve_logo
from ..scene import Scene, register_scene
from ..steam import SteamSim

VIEWS = ("side", "angled", "top")
PERIOD, SWEEP = 70, 26          # ticks between glossy sweeps / ticks a sweep lasts
WHITE = (255, 255, 255)
CREAM = (232, 210, 174)
TAN = (176, 132, 92)
COCOA = (90, 52, 32)
TOP_CX, TOP_CY = 14.2, 15.0


def _latte_palette(logo: Bitmap) -> dict[RGB, RGB]:
    """Map a logo's colours to foam tones without losing two-tone or white details."""
    colors = {c for row in logo.rows for c in row if c is not None}
    whites = {c for c in colors if min(c) >= 230}
    tones = sorted(colors - whites, key=lambda c: sum(c) / 3)
    palette: dict[RGB, RGB] = {}
    if not tones:
        return {c: CREAM for c in whites}
    lo, hi = sum(tones[0]) / 3, sum(tones[-1]) / 3
    if len(tones) == 1 or hi - lo < 20:
        base = TAN if (lo + hi) / 2 < 145 else CREAM
        palette.update((c, base) for c in tones)
        other = CREAM if base == TAN else TAN
        palette.update((c, other) for c in whites)
        return palette
    split = (lo + hi) / 2
    for c in tones:
        palette[c] = TAN if sum(c) / 3 < split else CREAM
    detail = COCOA if hi >= 175 else CREAM
    palette.update((c, detail) for c in whites)
    return palette


def _smooth(a: float, b: float, x: float) -> float:
    k = max(0.0, min(1.0, (x - a) / (b - a)))
    return k * k * (3 - 2 * k)


def ceramic(u: float) -> RGB:
    """Four-band toon shading across a cylinder, lit from the left."""
    if u < 0.14:
        return (224, 224, 224)
    if u > 0.9:
        return (162, 162, 162)
    if u > 0.78:
        return (190, 190, 190)
    return (208, 208, 208)


class MugScene(Scene):
    accepts_logo = True
    LIQUID_PERIOD = 56
    description = "A ceramic mug that draws itself at any size, with steam and an optional logo"
    options: ClassVar[dict[str, str]] = {
        "view": "side | angled | top",
        "logo": "logo name or none (default: python)",
        "steam": "alpha: see-through | true: solid gray | false (default: alpha)",
    }

    def __init__(self, view: str = "side", logo: str | Bitmap | None = "python",
                 steam: bool | str = "alpha", seed: int | None = None) -> None:
        if view not in VIEWS:
            raise ValueError(f"view must be one of {VIEWS}")
        if isinstance(steam, str) and steam != "alpha":
            raise ValueError("steam must be true, false or alpha")
        self.view = view
        self.see_through = steam == "alpha"
        self.steam_on = bool(steam)
        logo = resolve_logo(logo)
        self.logo = logo
        self.latte_palette = _latte_palette(logo) if logo is not None else {}
        self.rng = random.Random(seed)
        self.tick = 0
        if view == "top":
            self.width, self.height, self.focus_y = 32.0, 30.0, 15.0
            self.sim = None
            self.puffs: list[dict] = []
        else:
            self.width, self.height, self.focus_y = 30.0, 40.0, 25.0
            self.ry = 3.2 if view == "angled" else 0.0
            self.rim_y = 17.4 if view == "angled" else 15.0
            self.sim = SteamSim(cx=12.0, x_min=1.5, x_max=22.5, height=self.rim_y - self.ry - 1.5,
                                rng=self.rng)

    def reset(self) -> None:
        self.tick = 0
        if self.sim:
            self.sim.preroll()
        self.puffs = []
        if self.view == "top" and self.steam_on:
            for _ in range(60):
                self._step_puffs()

    def step(self, tick: int) -> None:
        self.tick = tick
        if self.sim and self.steam_on:
            self.sim.step(tick)
        elif self.view == "top" and self.steam_on:
            self._step_puffs()

    def _step_puffs(self) -> None:
        r = self.rng
        if r.random() < 0.35:
            a, d = r.uniform(0, math.tau), r.uniform(1.5, 7.0)
            self.puffs.append(dict(x=TOP_CX + d * math.cos(a), y=TOP_CY + d * math.sin(a), age=0,
                                   life=r.randint(36, 60)))
        for p in self.puffs:
            p["age"] += 1
            p["x"] += r.gauss(0, 0.015)
            p["y"] += r.gauss(0, 0.015)
        self.puffs = [p for p in self.puffs if p["age"] < p["life"]]

    # ---- shared helpers ----
    def _shine(self) -> float | None:
        ph = (self.tick % PERIOD) / SWEEP
        return None if ph >= 1 else -6 + ph * (self.width + 0.6 * 18 + 14)

    def _gloss(self, x: float, y: float, pos: float | None, y0: float) -> float:
        if pos is None:
            return 0.0
        d = x + 0.6 * (y - y0)
        return min(1.0, math.exp(-((d - pos) / 2.3) ** 2) + 0.55 * math.exp(-((d - pos + 5) / 1.0) ** 2))

    def _shader(self, bbox: tuple[float, float, float, float], base, pos, y0, k: float = 0.3):
        bx, by, bw, bh = bbox
        def shader(u: float, v: float):
            c = base(u) if callable(base) else base
            return lerp(c, WHITE, k * self._gloss(bx + u * bw, by + v * bh, pos, y0))
        return shader

    # ---- drawing ----
    def draw(self, cv: Canvas, tick: int) -> None:
        self.tick = tick
        (self._draw_top if self.view == "top" else self._draw_upright)(cv)

    def _draw_upright(self, cv: Canvas) -> None:
        pos = self._shine()
        cx, bw, y1, ry = 12.0, 10.5, 33.0, self.ry
        y0 = self.rim_y
        steam_base = y0 - ry - 0.6
        if self.sim and self.steam_on and self.view == "side":
            self.sim.splat(cv, steam_base, see_through=self.see_through)
        # saucer
        cv.ellipse(cx, 34.3, 11.9, 1.6, (88, 88, 88))
        cv.ellipse(cx, 33.7, 11.9, 1.5, (138, 138, 138))
        # handle: a ring, drawn first so the body overlaps its inner half
        hx, hy = cx + bw + 1.2, (y0 + y1) / 2 + 0.5
        cv.ellipse(hx, hy, 5.2, 6.2, self._shader((hx - 5.2, hy - 6.2, 10.4, 12.4), (200, 200, 200), pos, y0))
        from ..canvas import ERASE
        cv.ellipse(hx + 0.9, hy, 2.9, 3.7, ERASE)
        # body + rounded bottom
        bot_ry = 1.2 + 0.4 * ry
        cv.rect(cx - bw, y0, 2 * bw, y1 - y0, self._shader((cx - bw, y0, 2 * bw, y1 - y0), ceramic, pos, y0))
        cv.ellipse(cx, y1, bw, bot_ry, self._shader((cx - bw, y1 - bot_ry, 2 * bw, 2 * bot_ry), ceramic, pos, y0))
        # rim (+ coffee when the camera is above the cup)
        rim_col = (206, 206, 206)
        if ry == 0:
            cv.rect(cx - bw, y0 - 0.9, 2 * bw, 1.2, self._shader((cx - bw, y0 - 0.9, 2 * bw, 1.2), rim_col, pos, y0))
        else:
            cv.ellipse(cx, y0, bw, ry, self._shader((cx - bw, y0 - ry, 2 * bw, 2 * ry), rim_col, pos, y0))
            cv.ellipse(cx, y0 + 0.2, bw - 0.9, ry - 0.7, (150, 150, 150))
            phase = self._liquid_phase()
            cv.ellipse(cx + 0.24 * math.sin(phase), y0 + 0.5 - 0.04 * math.cos(phase),
                       bw - 1.4, ry - 1.1, self._coffee_shader())
        # logo, squeezed a little toward the edges like it is wrapped around a cylinder
        if self.logo is not None:
            size = min(11.5, (y1 - y0) * 0.72)
            ly = (y0 + ry * 0.6 + y1) / 2 - size / 2
            k = 0.75
            if logo_contrast(self.logo, (208, 208, 208)) < LOW_CONTRAST:
                plate = logo_plate(self.logo, dark=(40, 36, 48), light=(238, 228, 208))
                pr = size * 0.62
                cv.ellipse(cx, ly + size / 2, pr, pr,
                           self._shader((cx - pr, ly + size / 2 - pr, 2 * pr, 2 * pr), plate, pos, y0))
            def warp(u):
                return 0.5 + math.asin(max(-1.0, min(1.0, (2 * u - 1) * k))) / (2 * math.asin(k))

            cv.bitmap(self.logo, cx - size / 2, ly, size, size, u_map=warp,
                      post=lambda c, wx, wy: lerp(c, WHITE, 0.65 * self._gloss(wx, wy, pos, y0)))
            self._sparkle(cv, pos, cx - size / 2 + 0.2 * size, ly + 0.2 * size, y0)
        if self.sim and self.steam_on and self.view == "angled":
            self.sim.splat(cv, steam_base + ry, see_through=self.see_through)

    def _sparkle(self, cv: Canvas, pos, ax: float, ay: float, y0: float) -> None:
        if pos is None:
            return
        s = 1 - abs(pos - (ax + 0.6 * (ay - y0))) / 4
        if s <= 0.25:
            return
        cv.ellipse(ax, ay, 0.6, 0.6, WHITE)
        for k in range(1, 3 if s > 0.8 else 2):
            if s > 0.5 or k == 1:
                col = (245, 245, 245) if k == 1 else (225, 225, 225)
                cv.rect(ax + k - 0.5, ay - 0.5, 1, 1, col)
                cv.rect(ax - k - 0.5, ay - 0.5, 1, 1, col)
                cv.rect(ax - 0.5, ay + k - 0.5, 1, 1, col)
                cv.rect(ax - 0.5, ay - k - 0.5, 1, 1, col)

    def _liquid_phase(self) -> float:
        return (self.tick % self.LIQUID_PERIOD) * math.tau / self.LIQUID_PERIOD

    def _liquid_warp(self, u: float, v: float) -> tuple[float, float]:
        phase = self._liquid_phase()
        du, dv = u - 0.5, v - 0.5
        r = math.hypot(du, dv)
        scale = 1.0 + 0.018 * math.sin(10.0 * r - phase)
        angle = 0.045 * math.sin(phase)
        ca, sa = math.cos(angle), math.sin(angle)
        return (0.5 + scale * (du * ca - dv * sa),
                0.5 + scale * (du * sa + dv * ca))

    def _coffee_shader(self) -> Callable[[float, float], RGB]:
        phase = self._liquid_phase()
        hx = 0.3 + 0.04 * math.sin(phase)
        hy = 0.35 + 0.03 * math.cos(phase)

        def shader(u: float, v: float) -> RGB:
            d = math.hypot(u - 0.5, v - 0.5) * 2
            c = lerp((56, 34, 24), (120, 80, 52), _smooth(0.55, 1.0, d))
            c = lerp(c, (170, 120, 80), 0.5 * _smooth(0.45, 0.2, math.hypot(u - hx, v - hy)))
            for ring_index in range(2):
                age = (phase / math.tau + 0.5 * ring_index) % 1.0
                if age <= 0.0 or age >= 1.0:
                    continue
                radius = 0.18 + 0.72 * age
                ring = math.exp(-((d - radius) / 0.05) ** 2)
                c = lerp(c, (170, 120, 80), 0.16 * ring * math.sin(math.pi * age))
            return c
        return shader

    def _draw_top(self, cv: Canvas) -> None:
        pos = self._shine()
        cx, cy = TOP_CX, TOP_CY
        # looking straight down a vertical handle loop is solid, not a ring:
        # its hole faces sideways, so it cannot be seen from directly above
        hx = cx + 13.0
        cv.ellipse(hx, cy, 4.0, 4.2, self._shader((hx - 4.0, cy - 4.2, 8.0, 8.4), (200, 200, 200), pos, 0, 0.35))
        cv.ellipse(cx, cy, 13.2, 13.2, (88, 88, 88))
        cv.ellipse(cx, cy, 12.6, 12.6, (138, 138, 138))
        cv.ellipse(cx, cy, 11.4, 11.4, (152, 152, 152))
        cv.ellipse(cx, cy, 10.2, 10.2, self._shader((cx - 10.2, cy - 10.2, 20.4, 20.4), (206, 206, 206), pos, 0, 0.35))
        cv.ellipse(cx, cy, 9.0, 9.0, (168, 168, 168))
        cv.ellipse(cx, cy, 8.0, 8.0, self._coffee_shader())
        if self.logo is not None:                     # logo as latte art: only visible from above
            size = 11.0
            cv.bitmap(self.logo, cx - size / 2, cy - size / 2, size, size,
                      post=lambda c, wx, wy: self.latte_palette.get(c, CREAM),
                      warp=self._liquid_warp)
        for p in self.puffs:                          # steam drifting up toward the camera
            life = p["age"] / p["life"]
            r = 1.5 + 5.5 * life
            cv.glow(p["x"], p["y"], r, r, (236, 236, 236), 0.2 * math.sin(math.pi * life),
                    see_through=self.see_through)


register_scene("mug", MugScene)
