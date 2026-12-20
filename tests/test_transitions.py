"""Per-scene simulation rates and crossfaded scene/egg transitions."""

from __future__ import annotations

import pytest

from animated_fetch.frame import Size
from animated_fetch.panels.scene import TRANSITION_SECONDS, EggRule, ScenePanel
from animated_fetch.scene import Scene, make_scene, register_scene, scene_sim_hz

RED = (255, 0, 0)
BLUE = (0, 0, 255)


@register_scene("test-fast-scene")
class Fast(Scene):
    width, height = 10.0, 6.0
    sim_hz = 20

    def reset(self):
        self.steps = 0
        self.ticks = []

    def step(self, tick):
        self.steps += 1
        self.ticks.append(tick)

    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, RED)


@register_scene("test-bad-hz")
class BadHz(Scene):
    width, height = 10.0, 6.0
    sim_hz = 0

    def reset(self):
        pass

    def draw(self, cv, tick):
        pass


@register_scene("test-fade-base")
class FadeBase(Scene):
    width, height = 10.0, 6.0

    def reset(self):
        pass

    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, RED)


@register_scene("test-fade-egg")
class FadeEgg(Scene):
    width, height = 10.0, 6.0

    def reset(self):
        pass

    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, BLUE)


def test_scene_can_override_the_simulation_rate():
    panel = ScenePanel("test-fast-scene", eggs=False, max_scale=None, color="truecolor")
    panel.build_canvas(Size(10, 3), 0.5)
    assert panel.scene.steps == 10 and panel.scene.ticks[-1] == 10


def test_default_scene_still_simulates_at_10_hz():
    @register_scene("test-default-hz")
    class Normal(Scene):
        width, height = 10.0, 6.0

        def reset(self):
            self.steps = 0

        def step(self, tick):
            self.steps += 1

        def draw(self, cv, tick):
            pass

    panel = ScenePanel("test-default-hz", eggs=False, max_scale=None, color="truecolor")
    panel.build_canvas(Size(10, 3), 0.5)
    assert panel.scene.steps == 5


def test_invalid_scene_simulation_rate_is_rejected():
    with pytest.raises(ValueError, match="sim_hz"):
        make_scene("test-bad-hz")
    with pytest.raises(ValueError, match="sim_hz"):
        ScenePanel("test-bad-hz", eggs=False)
    for value in (float("nan"), float("inf"), float("-inf")):
        scene = Fast()
        scene.sim_hz = value
        with pytest.raises(ValueError, match="sim_hz"):
            scene_sim_hz(scene)


def test_egg_switch_crossfades_from_the_old_scene_at_the_new_size():
    rule = [EggRule(15, 3, "test-fade-egg", 1.0, art="test-fade-base")]
    panel = ScenePanel("test-fade-base", eggs=rule, max_scale=None, color="truecolor")
    small, large = Size(10, 3), Size(20, 6)
    cv = panel.build_canvas(small, 0.0)
    assert cv.rows[0][0] == RED
    panel.preferred_size(large)                  # triggers the egg at the larger size
    assert panel.active == "test-fade-egg"

    start = 0.5
    cv = panel.build_canvas(large, start)        # fade starts on the first new-scene frame
    assert cv.rows[0][0] == RED                  # old scene drawn at the new resolution
    cv = panel.build_canvas(large, start + TRANSITION_SECONDS / 2)
    r, g, b = cv.rows[0][0]
    assert abs(r - 128) <= 1 and g == 0 and abs(b - 128) <= 1
    cv = panel.build_canvas(large, start + TRANSITION_SECONDS + 0.01)
    assert cv.rows[0][0] == BLUE                 # fade complete


def test_no_crossfade_on_the_very_first_frame():
    panel = ScenePanel("test-fade-base", eggs=False, max_scale=None, color="truecolor")
    cv = panel.build_canvas(Size(10, 3), 0.0)
    assert cv.rows[0][0] == RED


@register_scene("test-clock-a")
class ClockA(Scene):
    width, height = 10.0, 6.0

    def reset(self):
        self.steps = 0

    def step(self, tick):
        self.steps += 1

    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, RED)


@register_scene("test-clock-b")
class ClockB(ClockA):
    def draw(self, cv, tick):
        cv.rect(0, 0, self.width, self.height, BLUE)


def test_switching_scene_starts_the_new_scene_clock_at_zero(monkeypatch):
    import animated_fetch.panels.scene as scene_panel_mod

    monkeypatch.setattr(scene_panel_mod, "available_scenes", lambda: ["test-clock-a", "test-clock-b"])
    panel = ScenePanel("test-clock-a", eggs=False, max_scale=None, color="truecolor")
    size = Size(10, 3)
    panel.build_canvas(size, 5.0)
    assert panel.scene.steps == 50
    assert panel.next_scene() == "test-clock-b"
    panel.build_canvas(size, 5.0)                # new scene starts at its own tick 0
    assert panel.scene.steps == 0
    panel.build_canvas(size, 6.0)
    assert panel.scene.steps == 10
