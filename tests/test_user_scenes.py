import pytest

from animated_fetch import scene as scene_mod
from animated_fetch.canvas import Canvas
from animated_fetch.cli import main


@pytest.fixture
def user_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("ANIMATED_FETCH_SCENES", str(tmp_path))
    monkeypatch.setattr(scene_mod, "_loaded", False)
    monkeypatch.setattr(scene_mod, "_SCENES", dict(scene_mod._SCENES))
    monkeypatch.setattr(scene_mod, "PLUGIN_ERRORS", [])
    return tmp_path


def test_new_scene_creates_a_working_scene_without_editing_anything(user_dir, capsys):
    assert main(["--new-scene", "my-ball"]) == 0
    assert (user_dir / "my_ball.py").exists()
    scene = scene_mod.make_scene("my-ball")
    for t in range(1, 50):
        scene.step(t)
    cv = Canvas(80, 48, scene.width, scene.height)
    scene.draw(cv, 49)
    assert any(c is not None for row in cv.rows for c in row)


def test_new_scene_refuses_bad_names_and_never_overwrites(user_dir, capsys):
    assert main(["--new-scene", "Bad Name"]) == 2
    assert main(["--new-scene", "ok"]) == 0
    assert main(["--new-scene", "ok"]) == 2


def test_broken_user_scene_is_reported_not_fatal(user_dir):
    (user_dir / "oops.py").write_text("this is not python(")
    assert "mug" in scene_mod.available_scenes()
    assert any("oops.py" in e for e in scene_mod.PLUGIN_ERRORS)
