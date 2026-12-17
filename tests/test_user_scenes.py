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


class _EntryPoint:
    def __init__(self, name, factory=None, error=None):
        self.name, self._factory, self._error = name, factory, error

    def load(self):
        if self._error:
            raise self._error
        return self._factory


def test_broken_logo_plugin_is_reported_in_list_and_registries_reset(monkeypatch, capsys):
    from animated_fetch import logos as logos_mod

    def fake_entry_points(group):
        if group == "animated_fetch.logos":
            return [_EntryPoint("broken-logo", error=RuntimeError("boom"))]
        return []

    monkeypatch.setattr(logos_mod.metadata, "entry_points", fake_entry_points)
    logos_mod.reset_plugins()
    scene_mod.reset_plugins()
    try:
        assert "python" in logos_mod.available_logos()
        assert any("broken-logo" in e and "boom" in e for e in logos_mod.PLUGIN_ERRORS)
        scene_mod.PLUGIN_ERRORS.clear()
        assert main(["--list"]) == 0
        assert "broken-logo" in capsys.readouterr().err
    finally:
        logos_mod.reset_plugins()
        scene_mod.reset_plugins()
    assert logos_mod.PLUGIN_ERRORS == [] and scene_mod.PLUGIN_ERRORS == []


def test_plugin_factories_can_be_reloaded_after_reset(monkeypatch):
    from animated_fetch import logos as logos_mod
    from animated_fetch.canvas import Bitmap

    calls = []

    def fake_entry_points(group):
        if group == "animated_fetch.logos":
            calls.append(group)
            if len(calls) == 1:
                return [_EntryPoint("fancy", lambda: Bitmap([[(1, 2, 3)] * 4 for _ in range(4)]))]
        return []

    monkeypatch.setattr(logos_mod.metadata, "entry_points", fake_entry_points)
    logos_mod.reset_plugins()
    scene_mod.reset_plugins()
    try:
        assert "fancy" in logos_mod.available_logos()
        logos_mod.reset_plugins()
        assert "fancy" not in logos_mod.available_logos()
        assert len(calls) == 2
    finally:
        logos_mod.reset_plugins()
        scene_mod.reset_plugins()
