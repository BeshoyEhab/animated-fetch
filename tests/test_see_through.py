"""See-through steam: real alpha in images and files, shade characters in text."""

import re

import pytest

from animated_fetch.canvas import Canvas, render_halfblocks
from animated_fetch.color import mix, over
from animated_fetch.frame import Size
from animated_fetch.graphics import Graphics
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.scenes.mug import MugScene
from animated_fetch.steam import ALPHAS, GRAYS

WHITE, RED = (255, 255, 255), (200, 0, 0)


def panel(steam="alpha", view="side", **kw):
    return ScenePanel("mug", eggs=False, max_scale=None, seed=7, color="truecolor", steam=steam, view=view, **kw)


def pixels(p, elapsed=3.0):
    return [c for row in p.build_canvas(Size(40, 22), elapsed).rows for c in row if c]


def plain(lines):
    return re.sub(r"\x1b\[[0-9;]*m", "", "".join(lines))


def test_steam_is_see_through_by_default():
    assert MugScene().see_through
    soft = [c for c in pixels(panel()) if len(c) == 4]
    assert {c[3] for c in soft} == set(ALPHAS) and {c[:3] for c in soft} == {WHITE}
    solid = pixels(panel(steam=True))
    assert all(len(c) == 3 for c in solid) and GRAYS[0] in solid
    assert all(len(c) == 3 for c in pixels(panel(steam=False)))


def test_everything_but_the_steam_stays_the_same():
    a = panel().build_canvas(Size(40, 22), 3.0).rows
    b = panel(steam=True).build_canvas(Size(40, 22), 3.0).rows
    for ra, rb in zip(a, b, strict=True):
        for p, q in zip(ra, rb, strict=True):
            assert p == q or (len(p) == 4 and q in GRAYS)


@pytest.mark.parametrize("view", ["angled", "top"])
def test_steam_over_the_coffee_leaves_the_mug_solid(view):
    scene = MugScene(view=view, steam="alpha", seed=7)
    scene.reset()
    cv = Canvas(40, 40, scene.width, scene.height)
    scene.draw(cv, 5)
    x, y = (0.5, 0.5) if view == "top" else (0.4, 0.44)
    assert len(cv.rows[int(y * 40)][int(x * 40)]) == 3


def test_unknown_steam_is_an_error():
    with pytest.raises(ValueError, match="true, false or alpha"):
        MugScene(steam="alhpa")


def test_mixing_and_stacking():
    assert mix(None, (*WHITE, 200), 0.5) == (*WHITE, 100)
    assert mix((*WHITE, 200), None, 1.0) is None
    assert mix(RED, (*WHITE, 128), 0.0) == RED
    assert over(None, WHITE, 128) == (*WHITE, 128)
    assert over(RED, WHITE, 128) == (228, 128, 128)
    r, g, b, a = over((*RED, 128), WHITE, 128)
    assert a == 192 and 200 < r < 255 and g == b


@pytest.mark.parametrize("alpha,char", [(30, " "), (71, "░"), (128, "▒"), (184, "▓"), (235, "█")])
def test_text_uses_shade_characters(alpha, char):
    soft = (*WHITE, alpha)
    (line,) = render_halfblocks([[soft], [soft]])
    assert plain([line]) == char and "48;2" not in line


def test_a_cell_shared_with_a_solid_pixel_keeps_it():
    assert plain(render_halfblocks([[(*WHITE, 71)], [RED]])) == "▄"
    assert plain(render_halfblocks([[RED], [(*WHITE, 71)]])) == "▀"
    (line,) = render_halfblocks([[(*WHITE, 235)], [RED]])
    assert "38;2;255;255;255" in line and "48;2;200;0;0" in line


@pytest.mark.parametrize("options", [{}, {"pixel_size": 2}, {"color": "256"}])
def test_the_whole_mug_as_text(options):
    p = ScenePanel("mug", eggs=False, max_scale=None, seed=7, steam="alpha", **{"color": "truecolor", **options})
    frames = [p.render(Size(40, 22), RenderContext(k, k / 20, 20)) for k in range(30)]
    assert all(len(plain([line])) == 40 for f in frames for line in f.lines)
    assert set("░▒▓") <= set(plain(line for f in frames for line in f.lines))


def test_images_carry_the_alpha_and_screenshots_shade_it():
    ctx = RenderContext(30, 3.0, 10, graphics=Graphics(4))
    (image,) = panel().render(Size(40, 22), ctx).images
    assert set(ALPHAS) <= set(image.data[3::4])
    assert set("░▒▓") & set(plain(image.blocks()))


def test_saved_files(tmp_path):
    image = pytest.importorskip("PIL.Image")
    from animated_fetch import preview
    args = ["--cols", "24", "--rows", "14", "--frames", "3", "--bg", "transparent", "-O", "steam=alpha", "-O", "seed=7"]
    for name in ("m.webp", "m.png"):
        preview.main(["mug", "-o", str(tmp_path / name), "--zoom", "2", *args])
        with image.open(tmp_path / name) as saved:
            assert saved.n_frames > 1           # equal frames are stored once
            for k in range(saved.n_frames):
                saved.seek(k)
                assert set(ALPHAS) & set(saved.convert("RGBA").getchannel("A").tobytes())
    preview.main(["mug", "-o", str(tmp_path / "m.gif"), *args])
    with image.open(tmp_path / "m.gif") as saved:
        rgba = saved.convert("RGBA")
        assert set(rgba.getchannel("A").tobytes()) == {0, 255}
        top = rgba.crop((0, 0, rgba.width, rgba.height // 3)).getchannel("A").tobytes()
        assert 0.02 < top.count(255) / len(top) < 0.9
