"""Seamless GIF loops: seed N1 drives A -> B, seed N2 drives a different B -> A."""

import pytest

pytest.importorskip("PIL")

from PIL import Image

from animated_fetch import preview
from animated_fetch.canvas import Canvas
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.scene import Scene

SEEDS = (4817, 9203)


def _panel(name="mug", **opts):
    return ScenePanel(name, eggs=False, max_scale=None, **opts)


class _Drifter(Scene):
    """Never returns to an earlier state."""
    width, height = 10.0, 10.0

    def reset(self):
        self.x = 0

    def step(self, tick):
        self.x += 1

    def draw(self, cv: Canvas, tick):
        cv.rect(0, 0, 5, 5, (255, 0, 0))


@pytest.mark.parametrize("name,opts", [("mug", {"view": "side"}), ("mug", {"view": "angled"}),
                                       ("mug", {"view": "top"}), ("water-tank", {})])
def test_cycle_closes_and_halves_differ(name, opts):
    scene = _panel(name, **opts).scene
    preview.close_loop(scene, 56, SEEDS)
    states = []
    for _ in range(2):
        for t in range(56):
            preview.loop_step(scene, t, 56, SEEDS)
            states.append(preview.snapshot(scene))
    assert states[:56] == states[56:]
    assert states[27] != states[55]


def test_scene_that_never_closes_is_an_error():
    with pytest.raises(ValueError, match="never returns"):
        preview.close_loop(_Drifter(), 20, SEEDS)


@pytest.mark.parametrize("length,clean", [(56, True), (112, True), (168, True), (280, True),
                                          (60, False), (224, False)])
def test_mug_clean_lengths(length, clean):
    assert preview.is_clean(_panel(view="angled"), 40, 22, length) is clean


def test_nearest_clean_length_defaults_to_112_for_the_mug():
    assert preview.nearest_clean(_panel(), 40, 22, preview.DEFAULT_LOOP) == 112


def test_cli_writes_a_loop_of_the_requested_length(tmp_path, capsys):
    out = tmp_path / "m.gif"
    preview.main(["mug", "-o", str(out), "--cols", "20", "--rows", "12", "--zoom", "2", "--loop", "56"])
    with Image.open(out) as im:
        total = 0
        for k in range(im.n_frames):       # Pillow merges identical neighbours, so count time instead
            im.seek(k)
            total += im.info["duration"]
        assert total == 5600 and im.info["loop"] == 0
    assert "jump" not in capsys.readouterr().err


def test_cli_warns_about_a_length_that_jumps(tmp_path, capsys):
    preview.main(["mug", "-o", str(tmp_path / "m.gif"), "--cols", "20", "--rows", "12", "--zoom", "1",
                  "--loop", "60", "-O", "view=angled"])
    err = capsys.readouterr().err
    assert "jump" in err and "--loop 56" in err


@pytest.mark.parametrize("extra", [["--loop", "7"], ["--loop", "0"], ["--loop", "--frames", "9"],
                                   ["--seeds", "1", "2"], ["--loop", "--seeds", "5", "5"], ["--bg", "nope"]])
def test_cli_rejects_bad_arguments(tmp_path, extra):
    out = tmp_path / "m.gif"
    with pytest.raises(SystemExit) as exc:
        preview.main(["mug", "-o", str(out), *extra])
    assert exc.value.code == 2 and not out.exists()


def test_cli_rejects_loop_for_still_formats(tmp_path):
    with pytest.raises(SystemExit) as exc:
        preview.main(["mug", "-o", str(tmp_path / "m.jpg"), "--loop"])
    assert exc.value.code == 2


def test_background_color_and_transparency(tmp_path):
    args = ["mug", "--cols", "20", "--rows", "12", "--zoom", "1"]
    for name, bg, want in (("d.png", [], (18, 16, 14, 255)), ("w.png", ["--bg", "#ffffff"], (255, 255, 255, 255)),
                           ("t.png", ["--bg", "transparent"], (0, 0, 0, 0))):
        preview.main([*args, "-o", str(tmp_path / name), *bg])
        with Image.open(tmp_path / name) as im:
            assert im.convert("RGBA").getpixel((0, 0)) == want


def test_transparent_gif_leaves_no_trails(tmp_path):
    out = tmp_path / "t.gif"
    preview.main(["mug", "-o", str(out), "--cols", "20", "--rows", "12", "--zoom", "1", "--loop", "56",
                  "--bg", "transparent"])
    with Image.open(out) as im:
        for k in range(im.n_frames):
            im.seek(k)
            assert im.convert("RGBA").getpixel((0, im.height - 1))[3] == 0
        assert im.disposal_method == 2
