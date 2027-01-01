"""Images in Kitty: encoding, when they are used, and how frames reach the terminal."""

from __future__ import annotations

import base64
import re
import zlib

import pytest

from animated_fetch import graphics
from animated_fetch.app import App
from animated_fetch.canvas import render_halfblocks
from animated_fetch.frame import Size, strip_ansi, visible_width
from animated_fetch.graphics import PLACEHOLDER, Graphics, Image, ImageSlot, decide, pack_rgba, to_blocks
from animated_fetch.panels import media
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.info import InfoPanel
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.session import TerminalSession

RED, BLUE = (255, 0, 0), (0, 0, 255)
COMMAND = re.compile(r"\x1b_G([^;\x1b]*)(?:;([^\x1b]*))?\x1b\\")


def picture(image_id=0x123456, columns=4, rows=2, scale=2, data=None, channels=4) -> Image:
    w, h = columns * scale, rows * 2 * scale
    return Image(image_id, columns, rows, w, h, data or b"\xff\x00\x00\xff"[:channels] * (w * h), channels)


def commands(text: str) -> list[tuple[dict[str, str], str]]:
    return [(dict(pair.split("=") for pair in keys.split(",")), body) for keys, body in COMMAND.findall(text)]


# ---- encoding ----
def test_placeholder_lines_measure_like_text_and_carry_the_id():
    lines = picture().lines()
    assert len(lines) == 2 and all(visible_width(line) == 4 for line in lines)
    assert lines[0].startswith("\x1b[38;2;18;52;86m" + PLACEHOLDER + "\u0305\u0305")
    assert lines[1].startswith("\x1b[38;2;18;52;86m" + PLACEHOLDER + "\u030d\u0305")
    assert len(graphics.DIACRITICS) == 297 == len(set(graphics.DIACRITICS))


def test_large_images_are_sent_in_small_chunks_that_rebuild_the_pixels():
    import random
    data = random.Random(1).randbytes(40 * 80 * 4)
    image = Image(70000, 10, 10, 40, 80, data)
    for text, first, later in ((graphics.transmit(image), {"a": "T", "U": "1", "c": "10", "r": "10"}, {}),
                               (graphics.edit(image), {"a": "f", "r": "1", "X": "1"}, {"a": "f"})):
        sent = commands(text)
        assert len(sent) > 2 and COMMAND.sub("", text) == ""
        common = {"i": "70000", "f": "32", "o": "z", "s": "40", "v": "80"}
        assert sent[0][0] == {**first, **common, "q": "2", "m": "1"}
        assert all(keys == {**later, "q": "2", "m": "1"} for keys, _ in sent[1:-1])
        assert sent[-1][0] == {**later, "q": "2", "m": "0"}
        assert all(len(body) <= 4096 and len(body) % 4 == 0 for _, body in sent)
        assert zlib.decompress(base64.b64decode("".join(body for _, body in sent))) == data


def test_slot_keeps_its_id_until_the_size_changes():
    slot, other = ImageSlot(), ImageSlot()
    first = slot.image(4, 2, 8, 8, b"")
    assert slot.image(4, 2, 8, 8, b"x").id == first.id
    assert slot.image(4, 2, 12, 12, b"").id != first.id
    assert other.image(4, 2, 8, 8, b"").id != first.id
    assert 0 < first.id < 1 << 24


@pytest.mark.parametrize("graphic, expected", [
    (Graphics(4, 10, 20), (40, 40)), (Graphics(2, 10, 20), (20, 20)), (Graphics(4, 9, 21), (40, 47)),
    (Graphics(4, 3, 6), (30, 30)),
])
def test_pixel_size_follows_the_shape_of_the_cells(graphic, expected):
    assert graphic.pixels(10, 5) == expected


KITTY = {"TERM": "xterm-kitty"}


@pytest.mark.parametrize("setting, color, no_color, env, expected", [
    ("auto", "auto", False, KITTY, True),
    ("auto", "truecolor", False, KITTY, True),
    ("auto", "auto", False, {"TERM": "xterm-256color", "KITTY_WINDOW_ID": "1"}, False),
    ("auto", "auto", False, {}, False),
    ("auto", "auto", False, {**KITTY, "TMUX": "/tmp/x"}, False),
    ("auto", "auto", False, {**KITTY, "STY": "1.x"}, False),
    ("auto", "auto", True, KITTY, False),
    ("auto", "256", False, KITTY, False),
    ("off", "auto", False, KITTY, False),
    ("kitty", "auto", False, {"TERM": "xterm-ghostty"}, True),
    ("kitty", "auto", True, KITTY, False),
])
def test_when_images_are_used(setting, color, no_color, env, expected):
    used, reason = decide(setting, color, no_color, env)
    assert used is expected and reason


# ---- back to blocks ----
def test_images_turn_back_into_blocks_even_when_cut():
    rows = [[RED, BLUE, None, RED], [BLUE, None, None, RED]]
    big = [[color for color in row for _ in range(3)] for row in rows for _ in range(3)]
    image = Image(99999, 4, 1, 12, 6, pack_rgba(big))
    assert image.blocks() == render_halfblocks(rows)
    line = "  " + image.lines()[0] + " text"
    assert to_blocks([line], [image]) == ["  " + render_halfblocks(rows)[0] + " text"]
    cut = image.lines()[0].replace(PLACEHOLDER * 3, PLACEHOLDER)
    assert visible_width(to_blocks([cut], [image])[0]) == 2
    assert PLACEHOLDER not in to_blocks([line], [picture()])[0]     # an unknown id becomes spaces
    rgb = Image(99999, 4, 1, 4, 2, bytes(range(24)), channels=3)
    assert visible_width(rgb.blocks()[0]) == 4


# ---- session ----
class Tty:
    def __init__(self) -> None:
        self.text = ""

    def isatty(self) -> bool:
        return True

    def fileno(self) -> int:
        return 0

    def write(self, text: str) -> None:
        self.text += text

    def flush(self) -> None: ...

    def take(self) -> str:
        text, self.text = self.text, ""
        return text


def test_session_sends_edits_skips_and_replaces_images():
    out = Tty()
    session = TerminalSession(Tty(), out)
    first = picture()
    session.draw(first.lines(), 2, (first,))
    text = out.take()
    assert [keys["a"] for keys, _ in commands(text)] == ["T"]
    assert text.index("\x1b_G") < text.index(PLACEHOLDER)

    session.draw(first.lines(), 2, (picture(),))                    # equal pixels: nothing to send
    assert out.take() == ""

    session.draw(first.lines(), 2, (picture(data=b"\x01" * 256),))  # same text, new pixels
    text = out.take()
    assert [keys["a"] for keys, _ in commands(text)] == ["f"] and PLACEHOLDER not in text

    bigger = picture(image_id=77777, scale=3)
    session.draw(bigger.lines(), 2, (bigger,))
    text = out.take()
    assert [(keys["a"], keys["i"]) for keys, _ in commands(text)] == [("T", "77777"), ("d", str(first.id))]
    assert text.index("a=T") < text.index(PLACEHOLDER) < text.index("a=d")

    session.draw(["plain", ""], 2)
    assert [(keys["a"], keys["i"]) for keys, _ in commands(out.take())] == [("d", "77777")]


@pytest.mark.parametrize("redraw", ["resize", "clear"])
def test_images_are_sent_again_after_a_resize(redraw):
    out = Tty()
    session = TerminalSession(Tty(), out)
    image = picture()
    session.draw(image.lines(), 2, (image,))
    out.take()
    getattr(session, redraw)(2)
    assert [keys["a"] for keys, _ in commands(out.take())] == ["d"]
    session.draw(image.lines(), 2, (image,))
    assert [keys["a"] for keys, _ in commands(out.take())] == ["T"]


def test_restoring_ends_a_half_sent_image_first():
    class Killed(Tty):
        def flush(self) -> None:
            if "\x1b_G" in self.text:
                raise SystemExit(143)       # what the SIGTERM handler raises, in the middle of a write

    out = Killed()
    session = TerminalSession(Tty(), out)
    session._active = True
    with pytest.raises(SystemExit):
        session.draw(picture().lines(), 2, (picture(),))
    out.take()
    session._restore_terminal()
    assert out.take().startswith("\x1b\\")

    done = Tty()
    session = TerminalSession(Tty(), done)
    session._active = True
    session.draw(picture().lines(), 2, (picture(),))
    done.take()
    session._restore_terminal()
    assert "\x1b\\" not in done.take()     # nothing to end after a complete frame


def test_cell_size_comes_from_the_terminal_without_reading_input():
    import fcntl
    import os
    import pty
    import struct
    import termios

    master, slave = pty.openpty()
    with os.fdopen(slave, "r") as inp, os.fdopen(os.dup(slave), "w") as out:
        session = TerminalSession(inp, out)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 720, 504))
        assert session.cell_size() == (9, 21)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        assert session.cell_size() == (10, 20)      # unknown: assume twice as tall as wide
    os.close(master)


# ---- panels ----
SIZE = Size(60, 24)


def draw(panel, size=SIZE, elapsed=1.0, graphic=None, fps=10):
    return panel.render(size, RenderContext(0, elapsed, fps, graphics=graphic))


def test_scene_images_take_the_same_cells_as_blocks():
    plain, sharp = (ScenePanel("mug", eggs=False, seed=1, color="truecolor") for _ in range(2))
    before, after = draw(plain), draw(sharp, graphic=Graphics())
    assert not before.images and PLACEHOLDER not in "".join(before.lines)
    (image,) = after.images
    assert (image.width, len(image.data)) == (image.columns * 4, image.width * image.height * 4)
    assert plain.focus_row == sharp.focus_row
    assert [visible_width(line) for line in after.lines] == [visible_width(line) for line in before.lines]

    def cells(lines):
        return [(len(line) - len(line.lstrip()), line.count(PLACEHOLDER)) for line in map(strip_ansi, lines)]

    rows = [i for i, (_, count) in enumerate(cells(after.lines)) if count]
    assert len(rows) == image.rows and {count for _, count in cells(after.lines)} <= {0, image.columns}


def test_scene_keeps_playing_when_detail_changes():
    panel = ScenePanel("mug", eggs=False, seed=1, color="truecolor")
    first = draw(panel, elapsed=1.0, graphic=Graphics(4)).images[0]
    tick = panel.internal_tick
    second = draw(panel, elapsed=1.1, graphic=Graphics(3)).images[0]
    assert panel.internal_tick == tick + 1
    assert second.id != first.id and second.width == second.columns * 3
    assert draw(panel, elapsed=1.2).images == ()


def test_scene_blends_between_steps_only_above_the_simulation_rate(monkeypatch):
    calls = []
    real = ScenePanel._blend_rows
    monkeypatch.setattr(ScenePanel, "_blend_rows", staticmethod(lambda *a: calls.append(1) or real(*a)))
    panel = ScenePanel("mug", eggs=False, seed=1, color="truecolor")
    for elapsed in (1.0, 1.1, 1.25):
        draw(panel, elapsed=elapsed, graphic=Graphics(2), fps=10)
    assert not calls
    draw(panel, elapsed=1.28, graphic=Graphics(2), fps=30)
    assert calls


def test_pictures_use_full_cells_and_gifs_use_the_detail(tmp_path):
    pil = pytest.importorskip("PIL.Image")
    pil.new("RGBA", (64, 64), (255, 0, 0, 90)).save(tmp_path / "still.png")
    frames = [pil.new("RGB", (32, 32), color) for color in (RED, BLUE)]
    frames[0].save(tmp_path / "move.gif", save_all=True, append_images=frames[1:], duration=100, loop=0)

    still = media.MediaPanel(str(tmp_path / "still.png"), color="truecolor")
    (image,) = draw(still, Size(20, 10), graphic=Graphics(2, 10, 20)).images
    assert (image.columns, image.rows, image.width, image.height) == (20, 10, 200, 200)
    assert image.data[3] == 90                                      # real transparency survives

    gif = media.MediaPanel(str(tmp_path / "move.gif"), color="truecolor")
    one = draw(gif, Size(20, 10), 0.0, Graphics(3, 10, 20)).images[0]
    two = draw(gif, Size(20, 10), 0.15, Graphics(3, 10, 20)).images[0]
    assert one.width == 60 and one.id == two.id and one.data != two.data
    assert draw(gif, Size(20, 10), 0.0).images == ()


def test_picture_badge_is_drawn_on_images(tmp_path):
    pil = pytest.importorskip("PIL.Image")
    pil.new("RGB", (64, 64), RED).save(tmp_path / "still.png")
    size, graphic = Size(20, 10), Graphics(4, 10, 20)
    plain = draw(media.MediaPanel(str(tmp_path / "still.png")), size, graphic=graphic).images[0]
    badge = draw(media.MediaPanel(str(tmp_path / "still.png"), logo="python"), size, graphic=graphic).images[0]
    assert len(plain.data) == len(badge.data) and plain.data != badge.data


# ---- app ----
@pytest.fixture
def two_scenes(monkeypatch):
    monkeypatch.setattr("animated_fetch.panels.scene.available_scenes", lambda: ["mug", "water-tank"])


class Provider:
    name = "fake"

    def fetch(self) -> list[str]:
        return ["one", "two"]


class Term:
    interactive = True

    def __init__(self, keys) -> None:
        self.keys, self.drawn = list(keys), []

    def __enter__(self): return self
    def __exit__(self, *exc): return None
    def reserve(self, height): ...
    def cell_size(self): return (10, 20)
    def draw(self, lines, height, images=()): self.drawn.append((lines, images))
    def read_key(self, wait): return self.keys.pop(0)


def play(monkeypatch, keys, interactive=True, **options):
    term = Term(keys)
    term.interactive = interactive
    monkeypatch.setattr("animated_fetch.app.TerminalSession", lambda: term)
    monkeypatch.setattr(App, "_size", staticmethod(lambda: Size(100, 30)))
    app = App({"art": ScenePanel("mug", eggs=False, seed=1, color="truecolor"), "info": InfoPanel(Provider())}, **options)
    assert app.run() == 0
    return app, term.drawn


def test_app_draws_images_only_when_allowed(monkeypatch):
    assert play(monkeypatch, "q", images=True)[1][0][1]
    for options in ({"images": False}, {"images": True, "no_color": True}, {"images": True, "interactive": False}):
        lines, images = play(monkeypatch, "q", **options)[1][0]
        assert not images and PLACEHOLDER not in "".join(lines)


def test_screenshot_of_an_image_holds_blocks(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    play(monkeypatch, "sq", images=True)
    (saved,) = tmp_path.glob("*.ansi")
    text = saved.read_text(encoding="utf-8")
    assert PLACEHOLDER not in text and "▀" in text and "one" in text


def test_detail_drops_when_frames_are_slow_and_returns_for_a_new_scene(two_scenes):
    app = App({"art": ScenePanel("mug", eggs=False), "info": InfoPanel(Provider())}, fps=10, images=True)
    for _ in range(20):
        app.note_cost(0.03)
    assert app.detail == 4
    for _ in range(3):
        app.note_cost(0.2)              # most of the last five frames are slow
    assert app.detail == 3
    for _ in range(4):
        app.note_cost(0.2)
    assert app.detail == 3              # judged on five new frames, not the old ones
    for _ in range(50):
        app.note_cost(0.2)
    assert app.detail == 2
    app.handle_key("n")
    assert app.detail == 4


def test_crossfades_do_not_lower_the_detail(two_scenes):
    app = App({"art": ScenePanel("mug", eggs=False), "info": InfoPanel(Provider())}, fps=10, images=True)
    draw(app.panels["art"])
    app.handle_key("n")
    assert app.panels["art"].fading
    for _ in range(20):
        app.note_cost(0.5)
    assert app.detail == 4


# ---- settings ----
def test_images_setting_and_option(monkeypatch, capsys, tmp_path):
    from animated_fetch import cli
    from animated_fetch.config import from_dict
    assert from_dict({}).images == "off" and from_dict({"images": "auto"}).images == "auto"
    with pytest.raises(ValueError, match="images must be one of"):
        from_dict({"images": True})
    for name in ("TMUX", "STY", "NO_COLOR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-kitty")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    for argv, expected in (([], "images: off (turned off"), (["--images", "auto"], "images: on (Kitty detected)"),
                           (["--images", "auto", "--no-color"], "images: off (colors are off)")):
        assert cli.main(["--doctor", *argv]) == 0
        assert expected in capsys.readouterr().out
