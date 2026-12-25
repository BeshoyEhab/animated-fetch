"""Running from a shell startup file must be safe, and the bugs found alongside it stay fixed."""

import fcntl
import os
import pty
import select
import struct
import subprocess
import sys
import termios
import time
from pathlib import Path

import pytest

from animated_fetch.cli import main
from animated_fetch.config import load_file
from animated_fetch.frame import Size, sanitize_text, visible_width
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.command import CommandPanel, _Screen
from animated_fetch.panels.scene import ScenePanel

ROOT = Path(__file__).resolve().parents[1]


# ---- rendering and parsing ----
@pytest.mark.parametrize("times", [[1.0] * 8, [k / 30 for k in range(8)]], ids=["paused", "30fps"])
def test_focus_row_does_not_drift_between_simulation_ticks(times):
    panel = ScenePanel("mug", seed=1, eggs=False)
    size = Size(40, 34)
    panel.preferred_size(size)
    panel.start()
    rows = set()
    for tick, elapsed in enumerate(times):
        panel.render(size, RenderContext(tick, elapsed, 30))
        rows.add(panel.focus_row)
    assert len(rows) == 1
    assert 0 < rows.pop() < size.rows


@pytest.mark.parametrize("end", ["\x1b\\", "\x07"], ids=["ST", "BEL"])
def test_hyperlinks_keep_their_text(end):
    text = f"\x1b]8;;http://x{end}Kernel\x1b]8;;{end} tail"
    assert sanitize_text(text) == "Kernel tail"
    assert visible_width(text) == len("Kernel tail")


def test_command_panel_respects_quotes():
    assert CommandPanel("sh -c 'echo hello world'").argv == ["sh", "-c", "echo hello world"]
    with pytest.raises(ValueError, match="quot"):
        CommandPanel("sh -c 'oops")


def test_cli_reports_unbalanced_command_quotes(capsys):
    assert main(["--art", "cmd:sh -c 'oops", "--once", "--info", "echo hi"]) == 2
    err = capsys.readouterr().err
    assert "animated-fetch:" in err and "Traceback" not in err


def test_media_panel_expands_home(tmp_path, monkeypatch):
    image = pytest.importorskip("PIL.Image")
    from animated_fetch.panels.media import MediaPanel
    image.new("RGB", (8, 8), (255, 0, 0)).save(tmp_path / "x.png")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert MediaPanel("~/x.png").preferred_size(Size(8, 8)).columns > 0


@pytest.mark.parametrize(("on", "off"), [(2, 22), (3, 23), (4, 24), (7, 27)])
def test_command_screen_keeps_text_attributes(on, off):
    screen = _Screen(1, 20)
    screen.feed(f"\x1b[{on}mA\x1b[{off}mB")
    assert screen.lines() == [f"\x1b[0;{on}mA\x1b[0mB"]


def test_command_screen_combines_attributes_and_colors():
    screen = _Screen(1, 20)
    screen.feed("\x1b[1;4;31mA\x1b[24mB\x1b[0mC")
    assert screen.lines() == ["\x1b[0;1;4;31mA\x1b[0;1;31mB\x1b[0mC"]


def test_command_screen_is_not_frozen_by_unusual_sequences():
    screen = _Screen(1, 20)
    screen.feed("\x1b[>4;1mA\x1b[2 qB\x1b[4:3mC\x1b[4:0mD")
    assert screen.lines() == ["AB\x1b[0;4mC\x1b[0mD"]


# ---- config in the current folder ----
def test_local_config_is_only_loaded_on_request(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert main(["--doctor"]) == 0
    assert "neural.toml" not in capsys.readouterr().out
    (tmp_path / "neural.toml").write_text("fps = 4\n")
    assert load_file(None) == {}
    assert load_file("neural.toml") == {"fps": 4}
    assert main(["--doctor"]) == 0
    out = capsys.readouterr().out
    assert "ignored" in out and "--config neural.toml" in out
    assert main(["--doctor", "--config", "neural.toml"]) == 0
    assert "ignored" not in capsys.readouterr().out


# ---- --greet ----
def _env(home):
    return {**os.environ, "PYTHONPATH": str(ROOT), "HOME": str(home), "XDG_CONFIG_HOME": str(home / "xdg"),
            "PYTHONDONTWRITEBYTECODE": "1", "TERM": "xterm-256color"}


def _greet(home, seconds, before=b"", during=b"", env=None):
    """Run --greet on a pseudo-terminal; return (exit code, seconds, output, input left for the shell)."""
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        os.write(master, before)
        started = time.monotonic()
        proc = subprocess.Popen(
            [sys.executable, "-m", "animated_fetch", "--greet", str(seconds), "--info", "echo hi"],
            stdin=slave, stdout=slave, stderr=slave, cwd=home, env=env or _env(home))
        out, sent = b"", False
        try:
            while proc.poll() is None and time.monotonic() - started < 20:
                if select.select([master], [], [], 0.02)[0]:
                    out += os.read(master, 65536)
                if during and not sent and b"\x1b[?25l" in out and b"hi" in out:
                    os.write(master, during)
                    sent = True
        finally:
            if proc.poll() is None:
                proc.kill()
            code = proc.wait()
        took = time.monotonic() - started
        while select.select([master], [], [], 0)[0]:
            out += os.read(master, 65536)
        assert termios.tcgetattr(slave)[3] & termios.ICANON, "terminal mode was not restored"
        left = b""
        if select.select([slave], [], [], 0)[0]:
            left = os.read(slave, 1024)
        return code, took, out, left
    finally:
        os.close(master)
        os.close(slave)


def test_greet_hands_typed_keys_to_the_shell(tmp_path):
    code, took, _, left = _greet(tmp_path, 15, during=b"ssh host\n")
    assert (code, left) == (0, b"ssh host\n")
    assert took < 10                               # a key ends it early
    assert not list(tmp_path.glob("*.ansi"))       # "s" is not the screenshot key here


def test_greet_keeps_keys_typed_before_it_starts(tmp_path):
    code, took, out, left = _greet(tmp_path, 15, before=b"python\n")
    assert (code, left) == (0, b"python\n")
    assert took < 10
    assert "▀".encode() in out                     # still draws one frame


def test_greet_ends_by_itself(tmp_path):
    code, took, out, left = _greet(tmp_path, 0.5)
    assert (code, left) == (0, b"")
    assert 0.5 <= took < 10
    assert out.rstrip().endswith(b"\x1b[?25h")     # cursor is visible again


def test_greet_is_silent_without_a_terminal(tmp_path):
    config = tmp_path / "xdg" / "animated-fetch"
    config.mkdir(parents=True)
    (config / "config.toml").write_text("fps = 'broken'\n")
    proc = subprocess.run([sys.executable, "-m", "animated_fetch", "--greet"], stdin=subprocess.DEVNULL,
                          capture_output=True, cwd=tmp_path, env=_env(tmp_path), timeout=20)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, b"", b"")


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "soon"])
def test_greet_rejects_bad_durations(value, capsys):
    with pytest.raises(SystemExit) as exc:
        main([f"--greet={value}"])
    assert exc.value.code == 2
    assert "--greet" in capsys.readouterr().err


def test_once_wins_over_greet(capsys):
    assert main(["--greet", "--once", "--info", "echo hi"]) == 0
    assert "hi" in capsys.readouterr().out
