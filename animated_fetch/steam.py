"""Steam physics shared by every scene that has a hot drink (or a leaky pipe).

Hot particles leave the source, rise on buoyancy, get pushed by a swirling air
field, slow down by drag, cool and fade. Nothing is scripted: the wisps and
curls come out of these rules. Everything is in world units, so the plume is
the same shape at any zoom; only the splat (drawing) depends on resolution.
"""

from __future__ import annotations

import math
import random
from functools import lru_cache

from .canvas import Canvas

WHITE = (255, 255, 255)
ALPHAS = (71, 128, 184, 235)        # the same four steps, as see-through white
GRAYS = ((58, 58, 58), (108, 108, 108), (168, 168, 168), (218, 218, 218))


@lru_cache(maxsize=32)
def _kernel(r: float) -> tuple[tuple[int, int, float], ...]:
    """Gaussian splat offsets/weights for a plume radius, cached by radius."""
    radius = math.ceil(r * 1.6)
    out = []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            k = math.exp(-(dx * dx + dy * dy) / (r * r))
            if k > 0.06:
                out.append((dx, dy, k))
    return tuple(out)


class SteamSim:
    def __init__(self, cx: float, x_min: float, x_max: float, height: float,
                 sigma: float = 2.4, emit: float = 1.8, weight: float = 0.27,
                 rng: random.Random | None = None) -> None:
        self.cx, self.x_min, self.x_max = cx, x_min, x_max
        self.height, self.sigma, self.emit, self.weight = height, sigma, emit, weight
        self.rng = rng or random.Random()
        self.parts: list[dict] = []
        self.heat = 0.6

    def preroll(self, n: int = 150) -> None:
        self.parts.clear()
        self.heat = 0.6
        for t in range(-n, 0):
            self.step(t)

    def step(self, t: int) -> None:
        r = self.rng
        self.heat = min(1.0, max(0.4, self.heat + r.uniform(-0.07, 0.07)))
        rise = self.height / 12
        for _ in range(int(self.heat * self.emit + r.random())):
            self.parts.append(dict(x=r.gauss(self.cx, self.sigma), h=0.0, vx=r.gauss(0, 0.03),
                                   vy=r.uniform(0.1, 0.25) * rise, temp=1.0,
                                   cool=r.uniform(0.974, 0.985), trail=[]))
        for p in self.parts:
            x, h = p["x"], p["h"]
            wind = 0.012 * (math.sin(0.55 * h + 0.21 * t + 0.9 * math.sin(0.3 * x))
                            + 0.6 * math.sin(1.3 * x - 0.17 * t + 0.4 * h))
            p["vx"] = (p["vx"] + wind + r.gauss(0, 0.004)) * 0.92
            p["vy"] = (p["vy"] + 0.026 * rise * p["temp"]) * 0.94
            if x < self.x_min + 2:
                p["vx"] += 0.02
            if x > self.x_max - 2:
                p["vx"] -= 0.02
            p["trail"] = (p["trail"] + [(p["x"], p["h"])])[-5:]
            p["x"] += p["vx"]
            p["h"] += p["vy"]
            p["temp"] *= p["cool"]
        self.parts[:] = [p for p in self.parts if p["h"] < self.height - 0.3 and p["temp"] > 0.18]

    def splat(self, cv: Canvas, base_y: float, gain: float = 0.4, see_through: bool = False) -> None:
        """Draw the plume. `base_y` is the world y of the source; the plume rises above it.

        It is solid gray, or see-through white if asked.
        """
        s = cv.scale
        r = max(0.8, 0.95 * s)
        kernel = _kernel(r)
        sx, sy = cv.sx, cv.sy
        width, height = cv.width, cv.height
        dens: dict[tuple[int, int], float] = {}
        for p in self.parts:
            w = self.weight * p["temp"] * gain
            for X, hh in p["trail"] + [(p["x"], p["h"])]:
                ix, iy = int(X * sx), int((base_y - hh) * sy)
                for dx, dy, k in kernel:
                    kx, ky = ix + dx, iy + dy
                    if 0 <= kx < width and 0 <= ky < height:
                        key = (kx, ky)
                        dens[key] = dens.get(key, 0.0) + w * k
        span = self.height + 3
        for (i, j), v in dens.items():
            if not (0 <= i < cv.width and 0 <= j < cv.height):
                continue
            h = base_y - (j + 0.5) / cv.sy                       # height above the source
            v *= 0.35 + 0.65 * math.sin(math.pi * min(max(h + 1.5, 0), span) / span)
            if v > 0.28:
                level = 0 if v < 0.5 else 1 if v < 0.8 else 2 if v < 1.15 else 3
                if see_through:
                    cv.veil(i, j, WHITE, ALPHAS[level])
                else:
                    cv.rows[j][i] = GRAYS[level]
