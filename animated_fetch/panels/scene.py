"""Panel that fits any Scene into a rectangle at any zoom, with size-triggered easter eggs."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from ..canvas import Bitmap, Canvas, enlarge, fit_pixel_size, render_halfblocks
from ..color import detect_mode, lerp, mix, scale, see_through
from ..frame import Frame, Size, blank_frame
from ..graphics import DIACRITICS, Graphics, Image, ImageSlot, pack_rgba
from ..logos import resolve_logo
from ..scene import Scene, available_scenes, make_scene, scene_sim_hz
from .base import RenderContext

_UNSET = object()
TRANSITION_SECONDS = 0.4  # crossfade duration when the scene / egg changes


@dataclass(frozen=True)
class EggRule:
    """When the art area is at least this big, swap in `scene` with this probability.

    `art` scopes the rule to one base scene name (e.g. "mug"); None lets the rule
    apply to any art.  Easter eggs are meant to be rare surprises for a specific
    piece of art, not a global scene swap.
    """
    min_cols: int
    min_rows: int
    scene: str
    probability: float = 0.3
    art: str | None = None


DEFAULT_EGGS = (EggRule(160, 64, "water-tank", 0.15, art="mug"),)


class ScenePanel:
    def __init__(self, scene: str = "mug", eggs: bool | list[EggRule] = True, force_egg: str | None = None,
                 max_scale: float | str | None = "auto", color: str = "auto", seed: int | None = None,
                 logo: Any = _UNSET, pixel_size: int = 0, **opts) -> None:
        self.name = scene
        self.opts = opts
        self._base_name = scene
        self._base_opts = dict(opts)
        self.logo_opt = logo
        self.logo: Bitmap | None = None if logo is _UNSET else resolve_logo(logo)
        self._watermark: Bitmap | None = None
        self.max_scale = max_scale
        self.mode = detect_mode(color)
        self.pixel_size = pixel_size        # 0: images where possible, otherwise blocks of this size
        self.rules = [] if eggs is False else list(DEFAULT_EGGS if eggs is True else eggs)
        self.force_egg = force_egg
        self.seed = seed
        self._roll = random.Random(seed).random()       # fixed per session: no flicker on resize
        self.scene: Scene = self._create_scene(scene)
        self.active = scene
        self.internal_tick = 0
        self._dims: tuple[int, int] | None = None
        self._sim_canvas: Canvas | None = None
        self._prev_rows: list[list] | None = None
        self._has_rendered = False
        self._fade_scene: Scene | None = None
        self._fade_watermark: Bitmap | None = None
        self._fade_tick = 0
        self._fade_start: float | None = None
        self._clock_start: float | None = 0.0
        self.focus_row = 0
        self._cap_rows = 0
        self._pixel = 1                 # columns per art pixel
        self._cells = (0, 0)            # size on screen: columns, half rows
        self._slot = ImageSlot()

    def _scene_opts(self, opts: dict) -> dict:
        return {**opts, "seed": self.seed} if self.seed is not None else opts

    def _create_scene(self, name: str) -> Scene:
        opts = self._scene_opts(self.opts if name == self.name else {})
        scene = make_scene(name, **opts)
        self._watermark = None
        if self.logo_opt is _UNSET:
            return scene
        if getattr(scene, "accepts_logo", False):
            return make_scene(name, logo=self.logo, **opts)
        # any other scene still gets the logo as a dim backdrop behind its action
        self._watermark = self.logo
        return scene

    def _draw_watermark(self, cv: Canvas, scene: Scene, watermark) -> None:
        if watermark is None:
            return
        size = min(scene.width * 0.55, scene.height * 0.65)
        cv.bitmap(watermark, (scene.width - size) / 2, (scene.height - size) / 2, size, size,
                  post=lambda c, wx, wy: scale(c, 0.30))

    # ---- scene selection ----
    def _pick(self, avail: Size) -> str:
        if self.force_egg:
            return self.force_egg
        for rule in self.rules:
            if rule.art is not None and rule.art != self.name:
                continue
            if avail.columns >= rule.min_cols and avail.rows >= rule.min_rows and self._roll < rule.probability:
                return rule.scene
        return self.name

    def _clear_canvas_cache(self) -> None:
        self._dims = None
        self._sim_canvas = None
        self._prev_rows = None

    def _clear_fade(self) -> None:
        self._fade_scene = None
        self._fade_watermark = None
        self._fade_start = None

    def _activate(self, wanted: str) -> None:
        old_scene, old_watermark, old_tick = self.scene, self._watermark, self.internal_tick
        try:
            new_scene = self._create_scene(wanted)
            new_watermark = self._watermark
        except Exception:
            self._watermark = old_watermark
            raise
        if self._has_rendered:
            self._fade_scene = old_scene
            self._fade_watermark = old_watermark
            self._fade_tick = old_tick
            self._fade_start = None
        else:
            self._clear_fade()
        self.active = wanted
        self.scene = new_scene
        self._watermark = new_watermark
        self.internal_tick = 0
        self._clock_start = None          # starts at the elapsed time of its first frame
        self._clear_canvas_cache()

    def _select(self, avail: Size) -> None:
        wanted = self._pick(avail)
        if wanted != self.active:
            self._activate(wanted)

    # ---- geometry ----
    def _fit(self, avail: Size) -> tuple[int, int, int] | None:
        """Columns per art pixel, and the art's size in art pixels."""
        sc = self.scene
        s = min(avail.columns / sc.width, avail.rows * 2 / sc.height)
        cap = self.max_scale
        if cap == "auto":   # ordinary terminals get a normal mug; zoom grows quadratically on tall ones
            cap = 1.1 * max(1.0, (self._cap_rows / 36) ** 2)
        if cap:
            s = min(s, float(cap))
        n = fit_pixel_size(self.pixel_size, avail.columns, avail.rows)
        if s > n and getattr(sc, "whole_zoom", False):
            s = float(int(s / n) * n)
        if s < sc.min_scale:
            return None
        if n > 1:       # 1e-9: fitting the size this returned must return it again
            return n, max(1, int(sc.width * s / n + 1e-9)), max(2, int(sc.height * s / n + 1e-9))
        return n, max(1, min(avail.columns, int(sc.width * s))), max(2, min(avail.rows * 2, int(sc.height * s)) // 2 * 2)

    def preferred_size(self, available: Size) -> Size:
        self._cap_rows = available.rows
        self._select(available)
        fit = self._fit(available)
        return Size(0, 0) if fit is None else Size(fit[1] * fit[0], (fit[2] * fit[0] + 1) // 2)

    def next_scene(self) -> str:
        """Switch to the next registered scene (used by the interactive ``n`` key)."""
        names = available_scenes()
        if not names:
            return self.active
        current = self.active if self.active in names else (self.name if self.name in names else None)
        index = names.index(current) if current in names else -1
        error: Exception | None = None
        for step in range(1, len(names) + 1):       # step over scenes that cannot be loaded
            wanted = names[(index + step) % len(names)]
            if wanted == self.active:
                break
            try:
                self._switch_to(wanted)
            except Exception as exc:
                error = exc
            else:
                return wanted
        if error is not None:
            raise error
        return self.active

    def _switch_to(self, wanted: str) -> None:
        old_name, old_opts, old_force = self.name, self.opts, self.force_egg
        try:
            self.name = wanted
            self.opts = dict(self._base_opts) if wanted == self._base_name else {}
            self.force_egg = None
            self._activate(wanted)
        except Exception:
            self.name, self.opts, self.force_egg = old_name, old_opts, old_force
            raise

    def start(self) -> None:
        self.internal_tick = 0
        self._clock_start = 0.0
        self._clear_canvas_cache()
        self._clear_fade()
        self._has_rendered = False
        self.scene.reset()

    def stop(self) -> None:
        self._clear_canvas_cache()
        self._clear_fade()
        self._has_rendered = False

    # ---- simulation + drawing ----
    def _advance_to(self, target: int) -> None:
        if target < self.internal_tick or target - self.internal_tick > 100:
            self.internal_tick = max(0, target - 1)
        while self.internal_tick < target:
            self.internal_tick += 1
            self.scene.step(self.internal_tick)

    def _local_elapsed(self, elapsed: float) -> float:
        if self._clock_start is None:
            self._clock_start = elapsed
        return max(0.0, elapsed - self._clock_start)

    def advance(self, elapsed: float) -> None:
        local = self._local_elapsed(elapsed)
        self._advance_to(max(0, int(local * scene_sim_hz(self.scene))))

    def _paint(self, scene: Scene, watermark, tick: int, pw: int, ph: int) -> Canvas:
        cv = Canvas(pw, ph, scene.width, scene.height)
        self._draw_watermark(cv, scene, watermark)
        scene.draw(cv, tick)
        return cv

    def _draw_canvas(self, pw: int, ph: int) -> Canvas:
        cv = self._paint(self.scene, self._watermark, self.internal_tick, pw, ph)
        self.focus_row = self._focus_in_cells()
        return cv

    def _focus_in_cells(self) -> int:
        focus = self.scene.focus_y if self.scene.focus_y is not None else self.scene.height / 2
        return int(focus * (self._cells[1] / self.scene.height)) // 2

    @property
    def fading(self) -> bool:
        """A scene change is being crossfaded, which draws two scenes per frame."""
        return self._fade_scene is not None

    def _fade_frame(self, pw: int, ph: int, elapsed: float) -> tuple[Canvas, float] | None:
        if self._fade_scene is None:
            return None
        if self._fade_start is None:
            self._fade_start = elapsed
        progress = (elapsed - self._fade_start) / TRANSITION_SECONDS
        if progress >= 1.0:
            self._clear_fade()
            return None
        old = self._paint(self._fade_scene, self._fade_watermark, self._fade_tick, pw, ph)
        return old, max(0.0, progress)

    @staticmethod
    def _blend_rows(prev: list[list], cur: list[list], alpha: float) -> list[list]:
        """Interpolate pixel colours between two simulation states.

        `None` is the terminal background rather than a colour, so a pixel that
        exists in only one state switches at the halfway point. See-through
        pixels fade in and out instead.
        """
        out: list[list] = []
        for pa, pb in zip(prev, cur, strict=True):
            row: list = []
            for a, b in zip(pa, pb, strict=True):
                if a == b:
                    row.append(a)
                elif see_through(a) or see_through(b):
                    row.append(mix(a, b, alpha))
                elif a is None:
                    row.append(b if alpha >= 0.5 else None)
                elif b is None:
                    row.append(a if alpha < 0.5 else None)
                else:
                    row.append(lerp(a, b, alpha))
            out.append(row)
        return out

    def build_canvas(self, size: Size, elapsed: float, graphics: Graphics | None = None,
                     blend: bool = True) -> Canvas | None:
        """Draw the current frame: one pixel per column, or more when *graphics* is given.

        With a pixel size, the canvas has one pixel per square; `render` enlarges it.
        """
        self._select(size)
        fit = self._fit(size)
        if fit is None:
            return None
        n, pw, ph = fit
        self._pixel = n
        self._cells = (pw * n, ph * n)
        if graphics is not None:
            pw, ph = graphics.pixels(pw, ph // 2)
        dims = (pw, ph)
        if dims != self._dims:
            # A resize keeps the scene and its simulation tick, but old pixels
            # cannot be blended with a different resolution.
            self._dims = dims
            self._sim_canvas = None
            self._prev_rows = None

        local = self._local_elapsed(elapsed)
        hz = scene_sim_hz(self.scene)
        target = max(0, int(local * hz))
        if target != self.internal_tick:
            normal_step = target == self.internal_tick + 1
            if normal_step and self._sim_canvas is not None:
                self._prev_rows = self._sim_canvas.rows
            else:
                self._prev_rows = None
            self._advance_to(target)
            self._sim_canvas = self._draw_canvas(pw, ph)
        elif self._sim_canvas is None:
            self._sim_canvas = self._draw_canvas(pw, ph)
        self._has_rendered = True

        if blend and getattr(self.scene, "blend", True) and self._prev_rows is not None:
            alpha = min(1.0, max(0.0, local * hz - target))
            rows = self._blend_rows(self._prev_rows, self._sim_canvas.rows, alpha)
        else:
            rows = self._sim_canvas.rows
        fade = self._fade_frame(pw, ph, elapsed)
        if fade is not None:
            old, progress = fade
            rows = self._blend_rows(old.rows, rows, progress)
        if rows is self._sim_canvas.rows:
            return self._sim_canvas
        cv = Canvas(pw, ph, self.scene.width, self.scene.height)
        cv.rows = rows
        return cv

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        graphics = getattr(ctx, "graphics", None) if size.rows <= len(DIACRITICS) and not self.pixel_size else None
        # sharp frames are costly, and at the simulation rate there is nothing to blend between steps
        blend = graphics is None or ctx.fps > scene_sim_hz(self.scene)
        cv = self.build_canvas(size, ctx.elapsed, graphics, blend)
        if cv is None:
            return blank_frame(size.columns, size.rows)
        width = self._cells[0]
        images: tuple[Image, ...] = ()
        if graphics is None:
            lines = render_halfblocks(enlarge(cv.rows, self._pixel), self.mode)
        else:
            image = self._slot.image(width, self._cells[1] // 2, cv.width, cv.height, pack_rgba(cv.rows))
            lines, images = image.lines(), (image,)
        left = max(0, (size.columns - width) // 2)
        top = max(0, (size.rows - len(lines)) // 2)
        self.focus_row = self._focus_in_cells() + top   # not +=: a canvas can be rendered many times
        out = [" " * size.columns for _ in range(size.rows)]
        for k, line in enumerate(lines):
            if 0 <= top + k < size.rows:
                out[top + k] = " " * left + line + " " * max(0, size.columns - left - width)
        return Frame(size.columns, size.rows, out, images)
