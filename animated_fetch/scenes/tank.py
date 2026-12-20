"""A rusty water tank on legs, with a leaky spout. The big-monitor easter egg."""

from __future__ import annotations

import math
import random
from typing import ClassVar

from ..canvas import Bitmap, Canvas
from ..color import RGB, lerp, scale
from ..logos import LOW_CONTRAST, logo_contrast, resolve_logo
from ..scene import Scene, register_scene

PERIOD, SWEEP = 90, 30
WHITE = (255, 255, 255)
RUST = ((214, 110, 80), (196, 82, 52), (176, 68, 42), (150, 54, 34), (120, 42, 28))
STEEL = (44, 44, 50)


def rust(u: float) -> RGB:
    return RUST[0 if u < 0.1 else 1 if u < 0.35 else 2 if u < 0.7 else 3 if u < 0.88 else 4]


class WaterTankScene(Scene):
    accepts_logo = True
    description = "A rusty water tank on legs with a leaky spout, the big-monitor easter egg"
    options: ClassVar[dict[str, str]] = {
        "logo": "logo name or none",
        "seed": "integer (optional)",
    }
    width, height, focus_y = 64.0, 62.0, 22.0
    X0, X1, Y0, Y1 = 14.0, 50.0, 6.0, 38.0     # tank body box
    NOZZLE = (56.5, 35.5)
    GROUND = 60.0

    def __init__(self, seed: int | None = None, logo: str | Bitmap | None = None) -> None:
        self.logo = resolve_logo(logo)
        self.rng = random.Random(seed)
        self.tick = 0
        self.drops: list[dict] = []
        self.splash: list[dict] = []

    def reset(self) -> None:
        self.tick, self.drops, self.splash = 0, [], []

    def step(self, tick: int) -> None:
        self.tick = tick
        r = self.rng
        if r.random() < 0.18:
            self.drops.append(dict(x=self.NOZZLE[0] + r.uniform(-0.2, 0.2), y=self.NOZZLE[1], vy=0.0))
        for d in self.drops:
            d["vy"] += 0.07
            d["y"] += d["vy"]
        for d in [d for d in self.drops if d["y"] >= self.GROUND]:
            for _ in range(3):
                self.splash.append(dict(x=d["x"], y=self.GROUND, vx=r.uniform(-0.25, 0.25), vy=-r.uniform(0.2, 0.45), age=0))
        self.drops = [d for d in self.drops if d["y"] < self.GROUND]
        for s in self.splash:
            s["x"] += s["vx"]
            s["vy"] += 0.05
            s["y"] += s["vy"]
            s["age"] += 1
        self.splash = [s for s in self.splash if s["age"] < 8 and s["y"] <= self.GROUND]

    def _gloss(self, x: float, y: float, pos: float | None) -> float:
        if pos is None:
            return 0.0
        d = x + 0.5 * (y - self.Y0)
        return math.exp(-((d - pos) / 3.5) ** 2) * 0.7

    def _shader_disc(self, cx: float, cy: float, pos: float | None, dark: bool = False):
        def fn(u: float, v: float):
            d = min(1.0, math.hypot(u - 0.5, v - 0.5) * 1.8)
            c = lerp((74, 60, 56), (42, 34, 36), d) if dark else lerp((224, 216, 198), (188, 176, 154), d)
            return lerp(c, WHITE, self._gloss(cx + (u - 0.5) * 21.2, cy + (v - 0.5) * 21.2, pos))
        return fn

    def draw(self, cv: Canvas, tick: int) -> None:
        self.tick = tick
        ph = (tick % PERIOD) / SWEEP
        pos = None if ph >= 1 else -8 + ph * (self.width + 0.5 * 28 + 16)
        X0, X1, Y0, Y1 = self.X0, self.X1, self.Y0, self.Y1
        bw, bh = X1 - X0, Y1 - Y0
        # legs and cross braces (far legs darker, near legs wider)
        for tx, bx_, w, col in ((21, 19, 1.0, (30, 30, 34)), (43, 45, 1.0, (30, 30, 34)),
                                (16, 9, 1.6, STEEL), (48, 55, 1.6, STEEL)):
            cv.line(tx, Y1 + 1, bx_, self.GROUND, w, col)
        for y in (43.0, 51.0):
            f = (y - Y1) / (self.GROUND - Y1)
            lx, rx = 16 - 7 * f, 48 + 7 * f
            cv.line(lx, y, rx, y, 0.7, (36, 36, 42))
            cv.line(lx, y, 21 - 2 * f, y + 8, 0.6, (36, 36, 42))
            cv.line(rx, y, 43 + 2 * f, y + 8, 0.6, (36, 36, 42))
        cv.rect(X0 + 1, Y1 + 2.8, bw - 2, 1.4, (26, 26, 30))               # platform
        # tank: roof rim, cylinder, rounded bottom, hoops, seam
        def shader(bbox):
            bx, by, w, h = bbox
            def fn(u: float, v: float):
                c = rust(u)
                if any(abs(v - b) < 0.8 / h for b in (0.25, 0.5, 0.75)) and h == bh:
                    c = scale(c, 0.78)
                if abs(u - 0.49) < 0.6 / w:
                    c = (240, 236, 225)
                return lerp(c, WHITE, self._gloss(bx + u * w, by + v * h, pos))
            return fn
        cv.ellipse((X0 + X1) / 2, Y0, bw / 2, 2.2, lambda u, v: scale(rust(u), 0.55))
        cv.rect(X0, Y0, bw, bh, shader((X0, Y0, bw, bh)))
        cv.ellipse((X0 + X1) / 2, Y1, bw / 2, 2.4, shader((X0, Y1 - 2.4, bw, 4.8)))
        if self.logo is not None:                                         # painted emblem on the tank
            cx, cy = (X0 + X1) / 2, (Y0 + Y1) / 2 - 1.0
            dark = logo_contrast(self.logo, (206, 196, 176)) < LOW_CONTRAST
            cv.ellipse(cx, cy, 11.4, 11.4, (84, 44, 30))
            cv.ellipse(cx, cy, 10.6, 10.6, self._shader_disc(cx, cy, pos, dark))
            cv.bitmap(self.logo, cx - 8.4, cy - 8.4, 16.8, 16.8,
                      post=lambda c, wx, wy: lerp(c, WHITE, self._gloss(wx, wy, pos)))
        # swinging spout: bracket, pipe, flared nozzle
        cv.rect(X1 - 1.5, 27, 2.2, 3.4, (50, 50, 48))
        cv.line(X1 - 0.5, 29.0, 55.5, 34.0, 1.8, (74, 74, 70))
        cv.poly([(54.4, 33.4), (58.0, 36.0), (56.4, 37.4), (53.8, 35.0)], (60, 60, 58))
        # water
        puddle = 2.6 + 0.6 * math.sin(tick / 6)
        cv.ellipse(self.NOZZLE[0], self.GROUND + 0.4, puddle, 0.55, (64, 96, 126))
        for d in self.drops:
            cv.ellipse(d["x"], d["y"], 0.35, 0.6, (130, 180, 226))
        for s in self.splash:
            cv.ellipse(s["x"], s["y"], 0.3, 0.3, (150, 196, 236))


register_scene("water-tank", WaterTankScene)
