"""Rendering performance budgets."""

from __future__ import annotations

import statistics
import time

from animated_fetch.canvas import Canvas
from animated_fetch.drawing import Drawing
from animated_fetch.frame import Size
from animated_fetch.graphics import Graphics
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.scenes.drawing import DrawingScene

FRAME_BUDGET_SECONDS = 0.15
CANVAS_BUDGET_SECONDS = 0.10


def _median_seconds(call, repeats: int = 7) -> float:
    timings = []
    for index in range(repeats):
        start = time.perf_counter()
        call(index)
        timings.append(time.perf_counter() - start)
    return statistics.median(timings)


def test_warm_scene_frame_stays_within_budget():
    panel = ScenePanel("mug", eggs=False, seed=1, max_scale=None, color="truecolor")
    panel.render(Size(80, 24), RenderContext(0, 0.0, 10))       # warm caches
    elapsed = _median_seconds(
        lambda index: panel.render(Size(80, 24), RenderContext(10 + index, 1.0 + index / 10, 10))
    )
    assert elapsed < FRAME_BUDGET_SECONDS, f"warm mug frame took {elapsed * 1000:.1f} ms"


def test_warm_sharp_frame_stays_within_budget():
    panel = ScenePanel("mug", eggs=False, seed=1, color="truecolor")
    elapsed = _median_seconds(
        lambda index: panel.render(Size(80, 24), RenderContext(index, 1.0 + index / 10, 10, graphics=Graphics()))
    )
    assert elapsed < FRAME_BUDGET_SECONDS, f"sharp mug frame took {elapsed * 1000:.1f} ms"


def test_dense_canvas_drawing_stays_within_budget():
    def draw(_index: int) -> None:
        cv = Canvas(200, 120, 100, 60)
        for k in range(50):
            cv.ellipse(50, 30, 10, 5, (k * 3 % 255, 120, 200))
        cv.glow(50, 30, 20, 10, (255, 255, 255), 0.4)

    elapsed = _median_seconds(draw, repeats=5)
    assert elapsed < CANVAS_BUDGET_SECONDS, f"dense canvas took {elapsed * 1000:.1f} ms"


def test_large_drawing_is_quick_to_enlarge():
    """A 96x96 drawing shown as a sharp image has 4x4 pixels per cell."""
    frame = bytes(i % 7 for i in range(96 * 96))
    scene = DrawingScene(Drawing(96, 96, 10, ((1, 2, 3),) * 6, (frame,)))
    elapsed = _median_seconds(lambda index: scene.draw(Canvas(384, 384, 96, 96), index))
    assert elapsed < CANVAS_BUDGET_SECONDS, f"large drawing took {elapsed * 1000:.1f} ms"
