"""Interactive keyboard controls: pause, next scene, screenshot, help."""

from __future__ import annotations

import io

import pytest

import animated_fetch.app as app_mod
import animated_fetch.panels.scene as scene_panel_mod
import animated_fetch.session as session_mod
from animated_fetch.app import App
from animated_fetch.frame import Frame, Size, visible_width
from animated_fetch.panels.scene import ScenePanel
from animated_fetch.scene import Scene, register_scene
from animated_fetch.session import TerminalSession

RED = (255, 0, 0)
BLUE = (0, 0, 255)


class StubPanel:
    def __init__(self, width=10, height=4):
        self.size = Size(width, height)
        self.started = self.stopped = 0
        self.render_calls = 0

    def preferred_size(self, available):
        return Size(min(self.size.columns, available.columns), min(self.size.rows, available.rows))

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def render(self, size, ctx):
        self.render_calls += 1
        return Frame(size.columns, size.rows, ["." * size.columns for _ in range(size.rows)])


class NextPanel(StubPanel):
    def __init__(self):
        super().__init__()
        self.next_calls = 0

    def next_scene(self):
        self.next_calls += 1
        return "comet"


def make_app(art=None, info=None):
    art = art or StubPanel()
    info = info or StubPanel()
    return App({"art": art, "info": info}), art, info


def test_session_read_key_returns_single_keys_and_times_out(monkeypatch):
    session = TerminalSession(io.StringIO(), io.StringIO())
    session.interactive, session.fd = True, 0
    keys = iter([b"q", b"\x1b", b" "])

    monkeypatch.setattr(session_mod.select, "select", lambda r, w, x, t: ([0], [], []))
    monkeypatch.setattr(session_mod.os, "read", lambda fd, n: next(keys))
    assert session.read_key(0.1) == "q"
    assert session.read_key(0.1) == "\x1b"
    assert session.read_key(0.1) == " "
    monkeypatch.setattr(session_mod.select, "select", lambda r, w, x, t: ([], [], []))
    assert session.read_key(0.01) is None
    assert session.wait_key(0.01) is False


def test_session_eof_is_reported_as_quit_key(monkeypatch):
    session = TerminalSession(io.StringIO(), io.StringIO())
    session.interactive, session.fd = True, 0
    monkeypatch.setattr(session_mod.select, "select", lambda r, w, x, t: ([0], [], []))
    monkeypatch.setattr(session_mod.os, "read", lambda fd, n: b"")
    assert session.read_key(0.1) == ""


def test_quit_keys_and_unknown_keys_stop_the_app():
    app, _, _ = make_app()
    for key in ("q", "Q", "\x1b", "x", ""):
        assert app.handle_key(key) is False


def test_space_pauses_and_resumes_without_quitting():
    app, _, _ = make_app()
    assert app.paused is False
    assert app.handle_key(" ") is True and app.paused is True
    bar = app.decorate(["....", "...."], 10, now=0.0)
    assert "PAUSED" in bar[-1] and visible_width(bar[-1]) == 10
    assert app.handle_key(" ") is True and app.paused is False


def test_help_toggles_a_key_hint_bar():
    app, _, _ = make_app()
    assert app.handle_key("?") is True
    lines = app.decorate(["....", "...."], 70, now=0.0)
    text = "".join(lines)
    assert "pause" in text and "next scene" in text and "screenshot" in text
    assert all(visible_width(line) <= 70 for line in lines)
    narrow = app.decorate(["....", "...."], 20, now=0.0)
    assert all(visible_width(line) <= 20 for line in narrow)
    assert app.handle_key("?") is True and app.help_visible is False


def test_n_cycles_the_scene_panel_and_reports_it():
    art = NextPanel()
    app, _, _ = make_app(art=art)
    assert app.handle_key("n") is True
    assert art.next_calls == 1
    bar = app.decorate(["...."], 40, now=0.0)
    assert "comet" in "".join(bar)


def test_s_saves_an_ansi_screenshot_in_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app, _, _ = make_app()
    lines = ["\x1b[31mred\x1b[0m", "plain"]
    assert app.handle_key("s", lines) is True
    shots = list(tmp_path.glob("animated-fetch-*.ansi"))
    assert len(shots) == 1
    assert shots[0].read_text() == "\n".join(lines) + "\n"
    assert app.handle_key("s", lines) is True
    assert len(list(tmp_path.glob("animated-fetch-*.ansi"))) == 2


def test_next_scene_cycles_available_scenes_and_keeps_the_old_one_for_a_fade(monkeypatch):
    @register_scene("test-cycle-a")
    class A(Scene):
        width, height = 10.0, 6.0

        def reset(self):
            pass

        def draw(self, cv, tick):
            cv.rect(0, 0, self.width, self.height, RED)

    @register_scene("test-cycle-b")
    class B(Scene):
        width, height = 10.0, 6.0

        def reset(self):
            pass

        def draw(self, cv, tick):
            cv.rect(0, 0, self.width, self.height, BLUE)

    monkeypatch.setattr(scene_panel_mod, "available_scenes", lambda: ["test-cycle-a", "test-cycle-b"])
    panel = ScenePanel("test-cycle-a", eggs=False, max_scale=None, color="truecolor")
    size = Size(10, 3)
    assert panel.build_canvas(size, 0.0).rows[0][0] == RED
    assert panel.next_scene() == "test-cycle-b"
    assert panel.name == "test-cycle-b" and panel.active == "test-cycle-b"
    assert panel.build_canvas(size, 0.5).rows[0][0] == RED       # crossfade starts from old art
    cv = panel.build_canvas(size, 0.5 + scene_panel_mod.TRANSITION_SECONDS + 0.01)
    assert cv.rows[0][0] == BLUE


def test_interactive_loop_draws_help_and_pause_until_quit(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(App, "_size", staticmethod(lambda: Size(40, 10)))
    app, art, info = make_app()

    class FakeTerminal:
        interactive = True

        def __init__(self):
            self.keys = iter(["?", " ", "s", "q"])
            self.frames = []
            self.reserved = None
            self.cleared = 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def reserve(self, height):
            self.reserved = height

        def clear(self, height):
            self.cleared += 1

        def draw(self, lines, height):
            self.frames.append(list(lines))

        def read_key(self, timeout):
            return next(self.keys, None)

    fake = FakeTerminal()
    monkeypatch.setattr(app_mod, "TerminalSession", lambda: fake)
    assert app.run() == 0
    assert fake.reserved is not None and len(fake.frames) == 4
    assert "pause" in "".join(fake.frames[1])
    assert "PAUSED" in fake.frames[2][-1]
    assert list(tmp_path.glob("animated-fetch-*.ansi"))
    assert art.started == 1 and info.started == 1
    assert art.stopped == 1 and info.stopped == 1
