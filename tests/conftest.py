import pytest

from animated_fetch import scene as scene_mod


@pytest.fixture
def user_dir(tmp_path, monkeypatch):
    """An empty personal scenes folder, with scene discovery starting afresh."""
    monkeypatch.setenv("ANIMATED_FETCH_SCENES", str(tmp_path))
    monkeypatch.setattr(scene_mod, "_loaded", False)
    monkeypatch.setattr(scene_mod, "_SCENES", dict(scene_mod._SCENES))
    monkeypatch.setattr(scene_mod, "_PLUGIN_SCENES", set(scene_mod._PLUGIN_SCENES))
    monkeypatch.setattr(scene_mod, "PLUGIN_ERRORS", [])
    return tmp_path
