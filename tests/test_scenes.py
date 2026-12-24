import pytest

from animated_fetch.canvas import Bitmap, Canvas
from animated_fetch.frame import Size, visible_width
from animated_fetch.logos import available_logos, get_logo, register_logo
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.scene import EggRule, ScenePanel
from animated_fetch.scene import Scene, available_scenes, make_scene, register_scene


def ctx(t=0.0):
    return RenderContext(0, t, 10)


register_logo("test-red", lambda: Bitmap([[(220, 30, 30)] * 8 for _ in range(8)]))
register_logo("test-light", lambda: Bitmap([[(215, 215, 215)] * 8 for _ in range(8)]))


def test_builtin_scenes_and_logos_registered():
    assert {"mug", "water-tank"} <= set(available_scenes())
    assert "python" in available_logos() and get_logo("python").width > 0


def test_unknown_scene_and_logo_have_helpful_errors():
    with pytest.raises(ValueError, match="available"):
        make_scene("nope")
    with pytest.raises(ValueError):
        make_scene("mug", logo="nope")
    with pytest.raises(ValueError):
        make_scene("mug", view="sideways")


@pytest.mark.parametrize("view", ["side", "angled", "top"])
@pytest.mark.parametrize("cols,rows", [(20, 10), (40, 22), (120, 60)])
def test_mug_renders_at_any_size_within_its_rectangle(view, cols, rows):
    panel = ScenePanel("mug", eggs=False, view=view, color="truecolor")
    panel.preferred_size(Size(cols, rows))
    frame = panel.render(Size(cols, rows), ctx(1.5))
    assert len(frame.lines) == rows
    assert all(visible_width(line) == cols for line in frame.lines)
    assert any("▀" in line or "█" in line or "▄" in line for line in frame.lines)


def test_side_view_has_no_coffee_but_angled_does():
    def has_brown(view):
        panel = ScenePanel("mug", eggs=False, view=view, steam=False)
        cv = panel.build_canvas(Size(60, 30), 0)
        return any(c and c[0] > 90 and c[1] < 90 and c[2] < 70 for row in cv.rows for c in row)
    assert not has_brown("side") and has_brown("angled")


def _mug_frame(view, tick, *, logo="none", steam=False, seed=1, cols=64, rows=60):
    scene = make_scene("mug", view=view, logo=logo, steam=steam, seed=seed)
    cv = Canvas(cols, rows, scene.width, scene.height)
    scene.draw(cv, tick)
    return scene, cv


def test_mug_liquid_rocks_even_without_steam():
    for view in ("angled", "top"):
        scene_a, a = _mug_frame(view, 0)
        _, b = _mug_frame(view, 14)
        if view == "angled":
            cx, cy, rx, ry = 12.0, scene_a.rim_y + 0.45, 9.1, 2.1
        else:
            cx, cy, rx, ry = 14.2, 15.0, 8.0, 8.0
        changed = 0
        for j, row in enumerate(a.rows):
            for i, c in enumerate(row):
                wx, wy = (i + 0.5) / a.sx, (j + 0.5) / a.sy
                if ((wx - cx) / rx) ** 2 + ((wy - cy) / ry) ** 2 <= 1.0 and c != b.rows[j][i]:
                    changed += 1
        assert changed >= 8, (view, changed)


def test_mug_liquid_is_deterministic_and_seed_independent():
    for view in ("angled", "top"):
        frames = []
        for seed in (1, 99, None):
            scene = make_scene("mug", view=view, logo="python", steam=False, seed=seed)
            cv = Canvas(64, 60, scene.width, scene.height)
            scene.draw(cv, 13)
            frames.append(cv.rows)
        assert frames[0] == frames[1] == frames[2], view


def test_mug_coffee_stays_inside_the_rim_through_the_wobble():
    for view in ("angled", "top"):
        for cols, rows in ((24, 20), (64, 60), (160, 160)):
            for tick in range(0, 56, 7):
                scene, cv = _mug_frame(view, tick, cols=cols, rows=rows)
                brown = []
                for j, row in enumerate(cv.rows):
                    for i, c in enumerate(row):
                        if c and c[0] > c[1] + 8 and c[1] > c[2] + 5:
                            brown.append(((i + 0.5) / cv.sx, (j + 0.5) / cv.sy))
                assert brown, (view, cols, rows, tick)
                if view == "top":
                    assert all((x - 14.2) ** 2 + (y - 15.0) ** 2 <= 8.1 ** 2 for x, y in brown)
                else:
                    cy = scene.rim_y + 0.2
                    assert all(((x - 12.0) / 9.65) ** 2 + ((y - cy) / 2.55) ** 2 <= 1.0
                               for x, y in brown), (cols, rows, tick)


def test_top_view_latte_art_follows_the_liquid_and_stays_readable():
    def logo_mask(tick):
        _, plain = _mug_frame("top", tick)
        _, art = _mug_frame("top", tick, logo="python")
        return {
            (i, j): art.rows[j][i]
            for j, row in enumerate(art.rows)
            for i, c in enumerate(row)
            if c != plain.rows[j][i]
            and abs((i + 0.5) / art.sx - 14.2) <= 5.7
            and abs((j + 0.5) / art.sy - 15.0) <= 5.7
        }

    masks = [logo_mask(tick) for tick in (0, 7, 15, 22, 29, 43)]
    assert all(masks)
    first = masks[0]
    assert any(set(mask) != set(first) or any(mask[p] != first[p] for p in set(mask) & set(first))
               for mask in masks[1:])
    for mask in masks:
        lums = [sum(c) / 3 for c in mask.values()]
        assert max(lums) - min(lums) >= 120


def test_scale_grows_with_available_space():
    panel = ScenePanel("mug", eggs=False, max_scale=None)
    small, big = panel.preferred_size(Size(40, 20)), panel.preferred_size(Size(160, 80))
    assert big.columns > 2 * small.columns and big.rows > 2 * small.rows


def test_too_small_hides_scene():
    assert ScenePanel("mug", eggs=False).preferred_size(Size(8, 4)) == Size(0, 0)


def test_auto_zoom_cap_only_lifts_on_tall_terminals():
    p = ScenePanel("mug", eggs=False)
    assert p.preferred_size(Size(200, 30)).rows <= 24
    assert p.preferred_size(Size(200, 69)).rows > 50


def test_easter_egg_triggers_by_size_and_roll():
    always = [EggRule(100, 50, "water-tank", 1.0)]
    never = [EggRule(100, 50, "water-tank", 0.0)]
    panel = ScenePanel("mug", eggs=always)
    panel.preferred_size(Size(60, 20))
    assert panel.active == "mug"
    panel.preferred_size(Size(150, 60))
    assert panel.active == "water-tank"
    panel.preferred_size(Size(60, 20))
    assert panel.active == "mug"
    quiet = ScenePanel("mug", eggs=never)
    quiet.preferred_size(Size(150, 60))
    assert quiet.active == "mug"
    assert ScenePanel("mug", eggs=False, force_egg="water-tank").preferred_size(Size(60, 30)).columns > 0


def test_default_easter_egg_is_rarer_and_only_for_the_mug():
    panel = ScenePanel("mug", eggs=True, seed=1)          # roll 0.134 < 0.15
    panel.preferred_size(Size(120, 55))                   # old threshold (110x52) must no longer trigger
    assert panel.active == "mug"
    panel.preferred_size(Size(170, 66))                   # new, much bigger threshold triggers
    assert panel.active == "water-tank"

    @register_scene("test-plain-art")
    class Plain(Scene):
        width = height = 10.0

        def __init__(self, seed=None):
            pass

        def draw(self, cv, tick):
            pass

    other = ScenePanel("test-plain-art", eggs=True, seed=1)
    other.preferred_size(Size(300, 120))
    assert other.active == "test-plain-art"              # water tank belongs to mug art only


def test_egg_rules_can_be_scoped_to_one_art():
    rule = EggRule(100, 50, "water-tank", 1.0, art="mug")

    @register_scene("test-other-art")
    class Other(Scene):
        width = height = 10.0

        def __init__(self, seed=None):
            pass

        def draw(self, cv, tick):
            pass

    mug = ScenePanel("mug", eggs=[rule])
    mug.preferred_size(Size(150, 60))
    assert mug.active == "water-tank"
    other = ScenePanel("test-other-art", eggs=[rule])
    other.preferred_size(Size(150, 60))
    assert other.active == "test-other-art"
    # rules without an art still work for every scene (backwards compatible)
    any_art = ScenePanel("test-other-art", eggs=[EggRule(100, 50, "water-tank", 1.0)])
    any_art.preferred_size(Size(150, 60))
    assert any_art.active == "water-tank"


def test_tank_animates_drips():
    scene = make_scene("water-tank", seed=1)
    for t in range(1, 80):
        scene.step(t)
    assert scene.drops or scene.splash


def test_custom_scene_registration_and_panel_use():
    @register_scene("test-dot")
    class Dot(Scene):
        width = height = 10.0
        def draw(self, cv, tick):
            cv.ellipse(5, 5, 3, 3, (255, 255, 255))
    frame = ScenePanel("test-dot", eggs=False).render(Size(10, 5), ctx())
    assert any("█" in line for line in frame.lines)


def test_mug_seed_makes_steam_reproducible():
    def canvas():
        panel = ScenePanel("mug", eggs=False, seed=3)
        return panel.build_canvas(Size(40, 22), 2.0).rows
    assert canvas() == canvas()


def _top_canvas(logo="none", seed=1):
    panel = ScenePanel("mug", eggs=False, view="top", logo=logo, steam=False, seed=seed)
    cv = panel.build_canvas(Size(64, 30), 1.0)
    return panel, cv


def test_top_view_cup_and_handle_fit_inside_the_scene():
    _, cv = _top_canvas()
    painted = [(i, j) for j, row in enumerate(cv.rows) for i, c in enumerate(row) if c is not None]
    xs, ys = [p[0] for p in painted], [p[1] for p in painted]
    assert min(xs) >= 1 and max(xs) <= cv.width - 2
    assert min(ys) >= 1 and max(ys) <= cv.height - 2


def test_top_view_handle_is_solid():
    _, cv = _top_canvas()
    j = int(15.0 * cv.sy)
    row = cv.rows[j]
    painted = [i for i, c in enumerate(row) if c is not None]
    assert painted
    # cup and handle form one continuous solid silhouette at the handle's centre line
    assert all(row[i] is not None for i in range(min(painted), max(painted) + 1))


def test_top_view_latte_art_preserves_logo_details():
    _, plain = _top_canvas("none")
    _, art = _top_canvas("python")
    changed = {tuple(y) for a, b in zip(plain.rows, art.rows, strict=True) for x, y in zip(a, b, strict=True) if x != y and y is not None}
    assert len(changed) >= 3
    lums = [sum(c) / 3 for c in changed]
    assert max(lums) - min(lums) >= 120


def test_top_view_steam_does_not_blow_across_the_cup():
    scene = make_scene("mug", view="top", seed=1)
    for t in range(1, 31):
        scene.step(t)
    tracked = [(p, p["x"], p["y"]) for p in scene.puffs]
    for t in range(31, 61):
        scene.step(t)
    alive = {id(p) for p in scene.puffs}
    drifted = [abs(p["x"] - x0) + abs(p["y"] - y0) for p, x0, y0 in tracked if id(p) in alive]
    assert drifted and max(drifted) < 1.0


def test_top_view_starts_with_steam_ready():
    scene = make_scene("mug", view="top", seed=1)
    assert scene.puffs


def test_any_scene_supports_logo_overlay_and_none():
    @register_scene("test-blank")
    class Blank(Scene):
        width = height = 20.0

        def draw(self, cv, tick):
            cv.rect(0, 0, 2, 2, (10, 200, 10))

    def rows(logo):
        panel = ScenePanel("test-blank", eggs=False, logo=logo, color="truecolor")
        return panel.build_canvas(Size(40, 20), 0).rows

    plain, python, red = rows("none"), rows("python"), rows("test-red")
    assert plain != python and plain != red and python != red
    assert all(not (c and c[0] > c[1] + 20 and c[0] > 30) for row in plain for c in row)
    assert any(c and c[0] > c[1] + 20 and c[0] > 30 for row in red for c in row)
    with pytest.raises(ValueError, match="available"):
        ScenePanel("test-blank", eggs=False, logo="nope")


def test_water_tank_can_wear_a_logo_or_go_plain():
    def rows(logo):
        panel = ScenePanel("water-tank", eggs=False, logo=logo, color="truecolor")
        return panel.build_canvas(Size(64, 31), 0.5).rows

    plain, python, red = rows("none"), rows("python"), rows("test-red")
    assert plain != python and plain != red and python != red


def test_mug_classic_logo_can_be_removed_or_swapped():
    from animated_fetch.panels.mug import MugPanel

    def lines(**kw):
        panel = MugPanel(**kw)
        return panel.render(Size(60, 30), RenderContext(0, 0, 10)).lines

    default, plain, red = lines(), lines(logo="none"), lines(logo="test-red")
    assert default != plain and plain != red and default != red
    with pytest.raises(ValueError, match="available"):
        MugPanel(logo="nope")


def test_light_logo_gets_a_contrast_plate_on_the_mug():
    panel = ScenePanel("mug", eggs=False, view="side", logo="test-light", steam=False, color="truecolor")
    cv = panel.build_canvas(Size(80, 40), 0)
    dark = sum(1 for row in cv.rows for c in row if c and sum(c) < 220)
    assert dark > 30
    plain = ScenePanel("mug", eggs=False, view="side", logo="none", steam=False, color="truecolor")
    plain_cv = plain.build_canvas(Size(80, 40), 0)
    assert all(sum(c) >= 220 for row in plain_cv.rows for c in row if c)


def test_water_tank_light_logo_gets_a_dark_emblem():
    panel = ScenePanel("water-tank", eggs=False, logo="test-light", color="truecolor")
    cv = panel.build_canvas(Size(128, 62), 0.5)
    dark = 0
    for j, row in enumerate(cv.rows):
        for i, c in enumerate(row):
            if c and sum(c) < 260:
                wx, wy = (i + 0.5) / cv.sx, (j + 0.5) / cv.sy
                if (wx - 32) ** 2 + (wy - 21) ** 2 < 10 ** 2:
                    dark += 1
    assert dark > 50
