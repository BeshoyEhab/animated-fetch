"""--pixel-size: art drawn as even squares of blocks, never as an image."""

import shutil
import subprocess
import time

import pytest

from animated_fetch import cli
from animated_fetch.canvas import enlarge
from animated_fetch.config import from_dict
from animated_fetch.frame import Size, strip_ansi, visible_width
from animated_fetch.graphics import Graphics
from animated_fetch.panels import scene as scene_module
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.factory import build_panel
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.providers.base import ProviderChain

AREA = Size(60, 24)


def draw(panel, size, elapsed=1.0, graphics=None):
    return panel.render(size, RenderContext(0, elapsed, 10, graphics=graphics))


def spy_on_rows(monkeypatch, module):
    seen = []
    original = module.render_halfblocks
    monkeypatch.setattr(module, "render_halfblocks", lambda rows, mode: seen.append(rows) or original(rows, mode))
    return seen


def assert_squares(rows, n):
    assert len(rows) % n == 0 and len(rows[0]) % n == 0
    for y, row in enumerate(rows):
        for x, color in enumerate(row):
            assert color == rows[y // n * n][x // n * n]


def test_enlarge_repeats_pixels_both_ways():
    assert enlarge([[1, None]], 2) == [[1, 1, None, None], [1, 1, None, None]]


@pytest.mark.parametrize("n", [1, 2, 3, 5])
def test_scene_is_drawn_in_even_squares_without_images(monkeypatch, n):
    seen = spy_on_rows(monkeypatch, scene_module)
    panel = ScenePanel("mug", eggs=False, seed=1, color="truecolor", pixel_size=n)
    size = panel.preferred_size(AREA)
    assert 0 < size.columns <= AREA.columns and 0 < size.rows <= AREA.rows
    frame = draw(panel, size, graphics=Graphics())
    assert not frame.images and len(frame.lines) == size.rows
    assert {visible_width(line) for line in frame.lines} == {size.columns}
    assert any(strip_ansi(line).strip() for line in frame.lines)
    assert_squares(seen[-1], n)
    assert abs(panel.focus_row - size.rows / 2) < size.rows / 2


def test_size_one_matches_plain_blocks_and_zero_keeps_images():
    plain, one, off = (ScenePanel("mug", eggs=False, seed=1, color="truecolor", pixel_size=n) for n in (0, 1, 0))
    assert draw(one, AREA, graphics=Graphics()).lines == draw(plain, AREA).lines
    assert draw(off, AREA, graphics=Graphics()).images


@pytest.mark.parametrize("n", [2, 3, 7, 1000])
@pytest.mark.parametrize("area", [Size(1, 1), Size(9, 3), Size(31, 11), Size(200, 70)])
def test_art_never_leaves_its_area(area, n):
    panel = ScenePanel("mug", eggs=False, seed=1, color="truecolor", pixel_size=n)
    size = panel.preferred_size(area)
    assert size.columns <= area.columns and size.rows <= area.rows
    frame = draw(panel, area)
    assert len(frame.lines) == area.rows and {visible_width(line) for line in frame.lines} == {area.columns}


@pytest.mark.parametrize("n", [1, 2, 3, 5])
def test_pictures_are_drawn_in_even_squares(monkeypatch, tmp_path, n):
    pil = pytest.importorskip("PIL.Image")
    from animated_fetch.panels import media
    seen = spy_on_rows(monkeypatch, media)
    pil.effect_noise((64, 48), 80).convert("RGB").save(tmp_path / "a.png")
    panel = media.MediaPanel(str(tmp_path / "a.png"), color="truecolor", pixel_size=n, logo="python")
    size = panel.preferred_size(AREA)
    frame = draw(panel, size, graphics=Graphics())
    assert not frame.images and len(frame.lines) == size.rows
    assert {visible_width(line) for line in frame.lines} == {size.columns}
    assert_squares(seen[-1], n)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_video_is_drawn_in_even_squares(monkeypatch, tmp_path):
    pytest.importorskip("PIL")
    from animated_fetch.panels import media
    seen = spy_on_rows(monkeypatch, media)
    clip = tmp_path / "a.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=5:duration=1",
                    str(clip)], check=True)
    panel = media.MediaPanel(str(clip), color="truecolor", pixel_size=3)
    size = panel.preferred_size(AREA)
    try:
        deadline = time.monotonic() + 10
        while not seen and time.monotonic() < deadline:
            frame = draw(panel, size, graphics=Graphics())
            time.sleep(0.05)
    finally:
        panel.stop()
    assert seen and not frame.images
    assert {visible_width(line) for line in frame.lines} == {size.columns}
    assert_squares(seen[-1], 3)


def test_setting_reaches_art_and_a_panel_can_override_it():
    chain = ProviderChain([])
    assert build_panel({"scene": "mug"}, chain, pixel_size=3).pixel_size == 3
    assert build_panel({"scene": "mug", "pixel_size": 0}, chain, pixel_size=3).pixel_size == 0
    build_panel({"type": "info"}, chain, pixel_size=3)
    with pytest.raises(ValueError, match="pixel_size must be"):
        build_panel({"scene": "mug", "pixel_size": "big"}, chain)


def test_config_value():
    assert from_dict({}).pixel_size == 0 and from_dict({"pixel_size": 2}).pixel_size == 2
    for bad in (-1, 1.5, "2", True):
        with pytest.raises(ValueError, match="pixel_size must be"):
            from_dict({"pixel_size": bad})


def test_option_wins_over_config(monkeypatch, tmp_path):
    config = tmp_path / "c.toml"
    config.write_text("pixel_size = 2\n")
    sizes = []

    class FakeApp:
        def __init__(self, panels, *args, **kwargs):
            sizes.append(panels["art"].pixel_size)

        def run(self):
            return 0

    monkeypatch.setattr(cli, "App", FakeApp, raising=False)
    for extra in ([], ["--pixel-size", "4"], ["--pixel-size", "0"]):
        assert cli.main(["--config", str(config), "--info", "true", *extra]) == 0
    assert sizes == [2, 4, 0]
    with pytest.raises(SystemExit):
        cli.main(["--pixel-size", "-1"])


def test_doctor_reports_it(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("TERM", "xterm-kitty")
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("STY", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    config = tmp_path / "c.toml"
    config.write_text('images = "auto"\npixel_size = 2\n')
    assert cli.main(["--doctor", "--config", str(config)]) == 0
    assert "images: off (pixel size is 2)" in capsys.readouterr().out
    assert cli.main(["--doctor", "--config", str(config), "--pixel-size", "0"]) == 0
    assert "images: on" in capsys.readouterr().out
