"""Drawings: the file format, and playing them as scenes."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from animated_fetch import drawing
from animated_fetch import scene as scene_mod
from animated_fetch.cli import main
from animated_fetch.drawing import Drawing, DrawingError
from animated_fetch.frame import Size
from animated_fetch.panels.scene import ScenePanel

ORANGE, BLUE = (255, 160, 40), (0, 16, 255)


def make(size=24, frames=2, fps=8):
    """Frame k has an orange pixel at (k, 0) and a blue one at (k, 1)."""
    out = []
    for k in range(frames):
        cells = bytearray(size * size)
        cells[k], cells[size + k] = 1, 2
        out.append(bytes(cells))
    return Drawing(size, size, fps, (ORANGE, BLUE), tuple(out))


# ---- files ----
def test_round_trip():
    d = make()
    assert drawing.parse(drawing.dump(d)) == d


def test_file_layout_is_stable():
    data = json.loads(drawing.dump(make()))
    assert (data["format"], data["version"]) == ("animated-fetch-drawing", 1)
    assert (data["width"], data["height"], data["fps"]) == (24, 24, 8)
    assert data["palette"] == ["#ffa028", "#0010ff"]
    assert data["frames"][1][0] == "0001" + "00" * 22


def _edit(**changes):
    return json.dumps({**json.loads(drawing.dump(make())), **changes}).encode()


GOOD_ROWS = ["00" * 24] * 24


@pytest.mark.parametrize("data", [
    b"not json", b"\xff\xfe", b"[]", b"[" * 100_000,
    _edit(format="other"), _edit(version=2), _edit(width=24, height=48), _edit(width=50, height=50),
    _edit(width=24.0), _edit(width=[24]),
    _edit(fps=0), _edit(fps=11), _edit(fps=True), _edit(fps=2.5),
    _edit(frames=[]), _edit(frames=[GOOD_ROWS] * 201), _edit(frames=None), _edit(frames=[None]),
    _edit(palette=["#000000"] * 256), _edit(palette=["red"]), _edit(palette=[1]), _edit(palette="x"),
    _edit(frames=[GOOD_ROWS[:-1]]), _edit(frames=[["00" * 23, *GOOD_ROWS[1:]]]),
    _edit(frames=[["0 " * 24, *GOOD_ROWS[1:]]]), _edit(frames=[["zz" * 24, *GOOD_ROWS[1:]]]),
    _edit(frames=[["03" * 24, *GOOD_ROWS[1:]]]), _edit(frames=[[None, *GOOD_ROWS[1:]]]),
])
def test_rejects_bad_files(data):
    with pytest.raises(DrawingError):
        drawing.parse(data)


def test_failed_save_keeps_old_file(tmp_path):
    path = tmp_path / "my-cat.drawing.json"
    drawing.save(path, drawing.dump(make()))
    with pytest.raises(DrawingError):
        drawing.save(path, b"{}")
    assert drawing.load(path) == make()
    assert list(tmp_path.iterdir()) == [path]


def test_save_creates_the_folder(tmp_path):
    path = tmp_path / "new" / "my-cat.drawing.json"
    drawing.save(path, drawing.dump(make()))
    assert drawing.load(path) == make()


def test_names(user_dir):
    assert drawing.drawing_path("my-cat") == user_dir / "my-cat.drawing.json"
    for bad in ("../x", "My Cat", "", "cat\n"):
        with pytest.raises(DrawingError):
            drawing.drawing_path(bad)


def test_find_drawings_does_not_read_files(user_dir):
    (user_dir / "my-cat.drawing.json").write_text("not json")
    (user_dir / "Bad Name.drawing.json").write_text("{}")
    assert drawing.find_drawings() == {"my-cat": user_dir / "my-cat.drawing.json"}


def test_find_drawings_without_a_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("ANIMATED_FETCH_SCENES", str(tmp_path / "missing"))
    assert drawing.find_drawings() == {}


def test_load_names_the_file_and_refuses_large_ones(tmp_path):
    path = tmp_path / "my-cat.drawing.json"
    path.write_bytes(b" " * (drawing.MAX_BYTES + 1))
    with pytest.raises(DrawingError, match=r"my-cat\.drawing\.json.*too large"):
        drawing.load(path)
    path.write_text("{}")
    with pytest.raises(DrawingError, match=r"my-cat\.drawing\.json"):
        drawing.load(path)
    with pytest.raises(DrawingError, match=r"gone\.drawing\.json"):
        drawing.load(tmp_path / "gone.drawing.json")


def test_largest_drawing_fits_the_size_limit():
    d = replace(make(96), frames=(bytes(96 * 96),) * drawing.MAX_FRAMES)
    assert len(drawing.dump(d)) < drawing.MAX_BYTES


# ---- playing ----
CASES = json.loads(Path(__file__).with_name("reduce_cases.json").read_text())
FULL = Size(48, 24)         # one terminal block per pixel of a 48x48 drawing


def save_as(folder, name, d):
    drawing.save(folder / f"{name}.drawing.json", drawing.dump(d))


def panel_for(name, size=FULL):
    panel = ScenePanel(name, eggs=False)
    panel.preferred_size(size)
    panel.start()
    return panel


def expected_rows(d, k):
    colors = (None, *d.palette)
    return [[colors[c] for c in d.frames[k][y * d.width:(y + 1) * d.width]] for y in range(d.height)]


def test_drawing_plays_by_name(user_dir):
    d = make(48)
    save_as(user_dir, "my-cat", d)
    assert "my-cat" in scene_mod.available_scenes()
    panel = panel_for("my-cat")
    for step, frame in ((0, 0), (1, 1), (2, 0)):
        assert panel.build_canvas(FULL, step / d.fps).rows == expected_rows(d, frame)


def test_frames_are_not_blended(user_dir):
    d = make(48, frames=3)
    save_as(user_dir, "my-cat", d)
    panel = panel_for("my-cat")
    panel.build_canvas(FULL, 0.0)
    panel.build_canvas(FULL, 1 / d.fps)
    assert panel.build_canvas(FULL, 1.6 / d.fps).rows == expected_rows(d, 1)


def test_one_frame_drawing_plays(user_dir):
    d = make(48, frames=1)
    save_as(user_dir, "still", d)
    assert panel_for("still").build_canvas(FULL, 3.3).rows == expected_rows(d, 0)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_reduce_frame_cases(case):
    from animated_fetch.scenes.drawing import reduce_frame
    got = reduce_frame(bytes(case["frame"]), case["w"], case["h"], case["pw"], case["ph"], case.get("uses"))
    assert list(got) == case["expected"]


@pytest.mark.parametrize("small", [46, 24, 10])
def test_thin_lines_survive_small_terminals(small):
    from animated_fetch.scenes.drawing import reduce_frame
    for x in range(48):
        line = bytes(1 if i % 48 == x else 0 for i in range(48 * 48))
        got = reduce_frame(line, 48, 48, small, small)
        assert all(any(got[y * small:(y + 1) * small]) for y in range(small))


@pytest.mark.parametrize(("size", "small"), [(48, 46), (48, 38), (96, 78), (96, 46), (96, 38)])
def test_thin_lines_survive_on_a_filled_background(size, small):
    from animated_fetch.scenes.drawing import reduce_frame
    for x in range(size):
        line = bytes(2 if i % size == x else 1 for i in range(size * size))
        got = reduce_frame(line, size, size, small, small)
        assert all(2 in got[y * small:(y + 1) * small] for y in range(small)), x


@pytest.mark.parametrize(("lines", "size", "columns"), [
    (24, 48, 46), (26, 48, 48), (30, 48, 48), (40, 48, 48), (60, 48, 96), (30, 24, 24), (40, 24, 24)])
def test_drawings_only_grow_by_whole_numbers(user_dir, lines, size, columns):
    """Anything in between makes some cells wider than others."""
    save_as(user_dir, "my-cat", make(size))
    panel = ScenePanel("my-cat", eggs=False)
    got = panel.preferred_size(Size(200, lines - 1))
    assert (got.columns, got.rows) == (columns, columns // 2)


def test_colors_do_not_flicker_when_shrunk(user_dir):
    """The same cells look the same in every frame, whatever else is in the frame."""
    top = bytes([1, 2]) * 24 + bytes(48 * 23)
    frames = (top + bytes([1]) * 48 * 24, top + bytes([2]) * 48 * 24)
    save_as(user_dir, "my-cat", Drawing(48, 48, 8, (ORANGE, BLUE), frames))
    size = Size(24, 12)
    panel = panel_for("my-cat", size)
    first = panel.build_canvas(size, 0.0).rows[0]
    assert panel.build_canvas(size, 1 / 8).rows[0] == first


def test_startup_does_not_read_drawings(user_dir, monkeypatch):
    save_as(user_dir, "my-cat", make())
    monkeypatch.setattr(drawing, "load", lambda path: pytest.fail("read a drawing at startup"))
    assert "my-cat" in scene_mod.available_scenes()


def test_broken_drawing_is_reported(user_dir, capsys):
    (user_dir / "broken.drawing.json").write_text("{}")
    assert main(["--art", "broken", "--once", "--info", "echo hi"]) == 2
    err = capsys.readouterr().err
    assert "broken.drawing.json" in err and "Traceback" not in err
    assert main(["--list"]) == 0
    out, err = capsys.readouterr()
    assert "broken" in out and "warning: broken.drawing.json" in err


def test_list_describes_drawings(user_dir, capsys):
    save_as(user_dir, "my-cat", make())
    assert main(["--list"]) == 0
    out, err = capsys.readouterr()
    assert "A drawing (edit it with --draw my-cat)" in out and err == ""


def test_next_scene_skips_broken_drawing(user_dir):
    save_as(user_dir, "aa", make())
    (user_dir / "ab.drawing.json").write_text("{}")
    save_as(user_dir, "ac", make())
    panel = panel_for("aa")
    assert panel.next_scene() == "ac"
    assert panel.name == panel.active == "ac"


def test_name_already_taken(user_dir):
    save_as(user_dir, "mug", make())
    assert type(scene_mod.make_scene("mug")).__name__ == "MugScene"
    assert any("mug.drawing.json" in e for e in scene_mod.PLUGIN_ERRORS)


def test_drawing_accepts_the_common_options(user_dir):
    save_as(user_dir, "my-cat", make())
    assert ScenePanel("my-cat", seed=3, logo="python").build_canvas(FULL, 0.0) is not None
