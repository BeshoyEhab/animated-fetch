"""Render-time interpolation between 10 Hz simulation states, and state-preserving resize."""

from __future__ import annotations

from animated_fetch.color import lerp
from animated_fetch.frame import Size, visible_width
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.scene import Scene, register_scene

RED = (255, 0, 0)
BLUE = (0, 0, 255)


@register_scene("test-interp-stripes")
class Stripes(Scene):
    width, height = 10.0, 6.0

    def reset(self):
        pass

    def step(self, tick):
        pass

    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, RED if tick % 2 == 0 else BLUE)


@register_scene("test-resize-state")
class Stateful(Scene):
    width, height = 20.0, 10.0

    def reset(self):
        self.steps = 0
        self.resets = getattr(self, "resets", 0) + 1

    def step(self, tick):
        self.steps += 1

    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, (0, 100, 0))


def _stripe_panel():
    return ScenePanel("test-interp-stripes", eggs=False, max_scale=None, color="truecolor")


def _pixel(panel, size, elapsed):
    cv = panel.build_canvas(size, elapsed)
    return cv.rows[0][0]


def test_frames_between_simulation_ticks_blend_simulation_states():
    size = Size(10, 3)
    panel = _stripe_panel()
    assert _pixel(panel, size, 0.0) == RED
    assert _pixel(panel, size, 0.05) == RED
    # At 0.1 s the sim has stepped to tick 1, but display stays on tick 0 and
    # then moves smoothly toward tick 1 over the next 0.1 s (no backwards jump).
    assert _pixel(panel, size, 0.1) == RED
    assert _pixel(panel, size, 0.125) == lerp(RED, BLUE, 0.25)
    assert _pixel(panel, size, 0.15) == lerp(RED, BLUE, 0.5)
    assert _pixel(panel, size, 0.175) == lerp(RED, BLUE, 0.75)
    # Reaching the next tick lands exactly on the previous frame's end state.
    assert _pixel(panel, size, 0.2) == BLUE
    assert _pixel(panel, size, 0.25) == lerp(BLUE, RED, 0.5)
    assert _pixel(panel, size, 0.3) == RED


def test_render_at_higher_fps_produces_more_distinct_frames_than_10hz():
    size = Size(20, 6)
    panel = _stripe_panel()
    frames = []
    for step in range(31):                       # 60 fps for 0.5 s
        ctx = RenderContext(step, step / 60, 60)
        frame = panel.render(size, ctx)
        assert all(visible_width(line) == size.columns for line in frame.lines)
        frames.append(frame.lines)
    assert len({repr(f) for f in frames}) > 6   # more than one frame per sim tick


def test_resize_preserves_scene_state_and_does_not_reset_the_simulation():
    panel = ScenePanel("test-resize-state", eggs=False, max_scale=None, color="truecolor")
    small, large = Size(20, 5), Size(40, 10)
    panel.build_canvas(small, 0.5)               # 5 simulation steps
    scene = panel.scene
    assert scene.steps == 5 and scene.resets == 1
    panel.build_canvas(large, 0.6)               # resize mid-session, +1 step
    assert panel.scene is scene
    assert scene.steps == 6 and scene.resets == 1
    panel.build_canvas(small, 0.6)               # resize back, no extra step
    assert panel.scene is scene and scene.steps == 6 and scene.resets == 1


def test_start_restarts_the_simulation_from_tick_zero():
    panel = ScenePanel("test-resize-state", eggs=False, max_scale=None, color="truecolor")
    size = Size(20, 5)
    panel.build_canvas(size, 0.5)
    scene = panel.scene
    assert scene.steps == 5
    panel.start()                                # fresh run: reset state and tick
    assert scene.steps == 0
    panel.build_canvas(size, 0.5)
    assert scene.steps == 5                      # stepped again from zero, not served from cache


def test_resize_clears_interpolation_snapshot_from_the_old_resolution():
    panel = _stripe_panel()
    small, large = Size(10, 3), Size(20, 6)
    panel.build_canvas(small, 0.0)
    panel.build_canvas(small, 0.05)
    panel.build_canvas(small, 0.1)               # tick 1, prev snapshot at small size
    cv = panel.build_canvas(large, 0.15)
    assert (cv.width, cv.height) == (20, 12)
    assert cv.rows[0][0] == BLUE                 # current state, not blended old-size snapshot
