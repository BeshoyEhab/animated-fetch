"""Regressions for the limits listed in 0.2.0: info.valign, window titles in command panels, paused video."""

from __future__ import annotations

import time

import pytest

from animated_fetch.app import App
from animated_fetch.frame import Frame, Size, strip_ansi
from animated_fetch.panels import media
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.command import _Screen
from animated_fetch.panels.info import InfoPanel

HEIGHT = 12


class _Art:
    focus_row = 8

    def preferred_size(self, available: Size) -> Size:
        return Size(10, HEIGHT)

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        return Frame(size.columns, size.rows, ["#" * size.columns] * size.rows)


class _Provider:
    name = "fake"

    def fetch(self) -> list[str]:
        return ["one", "two"]


@pytest.mark.parametrize("options, first_row", [
    ({}, 7), ({"valign": "auto"}, 7), ({"valign": "top"}, 0), ({"valign": "center"}, 5), ({"valign": "bottom"}, 10),
])
def test_info_valign_works_beside_a_scene(options, first_row):
    app = App({"art": _Art(), "info": InfoPanel(_Provider(), **options)})
    lines = app.compose(app.plan(Size(80, 24)), RenderContext(0, 0.0, 10), 80)
    assert [i for i, line in enumerate(lines) if "one" in line] == [first_row]


def test_auto_valign_centers_without_art_to_line_up_with():
    frame = InfoPanel(_Provider()).render(Size(10, 6), RenderContext(0, 0.0, 10))
    assert [line.strip() for line in frame.lines] == ["", "", "one", "two", "", ""]


STRINGS = {
    "title-bel": "\x1b]0;my title\x07",
    "title-st": "\x1b]2;my title\x1b\\",
    "tmux-title": "\x1bkmy title\x1b\\",
    "dcs": "\x1bP1$r0m\x1b\\",
    "apc": "\x1b_Gf=100;AAAA\x1b\\",
}


@pytest.mark.parametrize("sequence", STRINGS.values(), ids=STRINGS.keys())
def test_command_screen_hides_control_strings(sequence):
    text = f"a{sequence}b\x1b[31mc"
    whole, split = _Screen(2, 40), _Screen(2, 40)
    whole.feed(text)
    for char in text:       # output may be cut anywhere between two reads
        split.feed(char)
    assert strip_ansi(whole.lines()[0]) == "abc"
    assert split.lines() == whole.lines()


def test_unfinished_title_ends_at_the_next_sequence_or_run():
    screen = _Screen(2, 40)
    screen.feed("\x1b]0;cut\x1b[1mshown")
    assert strip_ansi(screen.lines()[0]) == "shown"
    screen.feed("\x1b]0;killed here")
    screen.reset()
    screen.feed("next run")
    assert strip_ansi(screen.lines()[0]) == "next run"


def test_color_does_not_carry_over_into_the_next_run():
    screen = _Screen(2, 40)
    screen.feed("\x1b[1;31mkilled while red")
    screen.reset()
    screen.feed("plain")
    assert screen.lines()[0] == "plain"


class _FakeVideo:
    """Stands in for ffmpeg: every frame is one brighter than the last."""

    def __init__(self, *args, **kwargs) -> None:
        self.stdout, self.count = self, 0

    def read(self, size: int) -> bytes:
        self.count += 1
        return bytes([self.count % 256]) * size

    def poll(self) -> None:
        return None

    def kill(self) -> None: ...


def _until(check, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def video(monkeypatch):
    pytest.importorskip("PIL")
    monkeypatch.setattr(media.shutil, "which", lambda name: name)
    monkeypatch.setattr(media, "_probe_video", lambda path: (16, 16))
    monkeypatch.setattr(media.subprocess, "Popen", _FakeVideo)
    panel = media.MediaPanel("clip.mp4", color="truecolor", fps=100)
    yield panel
    panel.stop()


def _draw(panel, paused: bool) -> list[str]:
    return panel.render(Size(8, 4), RenderContext(0, 0.0, 10, paused=paused)).lines


def test_video_freezes_while_paused_and_resumes_where_it_stopped(video):
    first = _draw(video, False)
    assert _until(lambda: _draw(video, False) != first)
    frozen, count = _draw(video, True), video._video_proc.count
    time.sleep(0.2)                                     # 20 frames at this speed
    assert _draw(video, True) == frozen
    assert video._video_proc.count <= count + 1         # at most the frame already being read
    _draw(video, False)
    assert _until(lambda: _draw(video, False) != frozen)
    assert video._video_proc.count < count + 15         # no burst to catch up


def test_paused_video_still_shows_its_first_frame(video):
    assert _until(lambda: any(line.strip() for line in _draw(video, True)))


def test_app_tells_panels_when_it_is_paused(monkeypatch):
    seen: list[bool] = []
    keys = [" ", " ", "q"]

    class Art(_Art):
        def render(self, size, ctx):
            seen.append(ctx.paused)
            return super().render(size, ctx)

    class Term:
        interactive = True

        def __enter__(self): return self
        def __exit__(self, *exc): return None
        def reserve(self, height): ...
        def draw(self, lines, height): ...
        def read_key(self, wait): return keys.pop(0)

    monkeypatch.setattr("animated_fetch.app.TerminalSession", Term)
    assert App({"art": Art(), "info": InfoPanel(_Provider())}).run() == 0
    assert seen == [False, True, False]
