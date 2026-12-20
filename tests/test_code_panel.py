import os

import pytest

from animated_fetch.frame import Size, strip_ansi
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.code import CodePanel
from animated_fetch.panels.factory import build_panel
from animated_fetch.providers.base import ProviderChain
from animated_fetch.providers.command import CommandProvider


def render(panel, cols=40, rows=10, tick=0):
    panel.start()
    return panel.render(Size(cols, rows), RenderContext(tick, tick / 10, 10))


def test_code_panel_renders_plain_text_file(tmp_path):
    path = tmp_path / "hello.txt"
    path.write_text("alpha\nbeta\ngamma\n")
    panel = CodePanel(str(path))
    pref = panel.preferred_size(Size(40, 10))
    assert pref.columns <= 40 and pref.rows == 3
    lines = [strip_ansi(line) for line in render(panel).lines]
    joined = "\n".join(lines)
    assert "alpha" in joined and "beta" in joined and "gamma" in joined


def test_code_panel_start_and_end_line(tmp_path):
    path = tmp_path / "lines.txt"
    path.write_text("one\ntwo\nthree\nfour\nfive\n")
    panel = CodePanel(str(path), start_line=2, end_line=4, valign="top")
    joined = "\n".join(strip_ansi(line) for line in render(panel, rows=8).lines)
    assert "two" in joined and "three" in joined and "four" in joined
    assert "one" not in joined and "five" not in joined


def test_code_panel_missing_file_shows_error_line(tmp_path):
    panel = CodePanel(str(tmp_path / "nope.py"))
    joined = "\n".join(strip_ansi(line) for line in render(panel).lines)
    assert "nope.py" in joined or "not found" in joined.lower()


def test_code_panel_falls_back_without_rich(tmp_path, monkeypatch):
    path = tmp_path / "plain.py"
    path.write_text("print('plain-fallback')\n")
    import builtins
    real_import = builtins.__import__

    def no_rich(name, *args, **kwargs):
        if name == "rich" or name.startswith("rich."):
            raise ImportError("no rich")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_rich)
    panel = CodePanel(str(path), language="python")
    joined = "\n".join(strip_ansi(line) for line in render(panel).lines)
    assert "plain-fallback" in joined


def test_code_panel_reloads_when_file_changes_and_refresh_enabled(tmp_path):
    path = tmp_path / "live.txt"
    path.write_text("before\n")
    panel = CodePanel(str(path), refresh=0.05, valign="top")
    first = "\n".join(strip_ansi(line) for line in render(panel, tick=0).lines)
    assert "before" in first
    path.write_text("after\n")
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    second = "\n".join(strip_ansi(line) for line in render(panel, tick=1).lines)
    assert "after" in second and "before" not in second


def test_code_panel_builds_through_factory(tmp_path):
    path = tmp_path / "x.py"
    path.write_text("x = 1\n")
    chain = ProviderChain([CommandProvider("echo", ["echo", "hi"])])
    panel = build_panel({"type": "code", "path": str(path), "language": "python"}, chain)
    assert isinstance(panel, CodePanel)
    with pytest.raises(ValueError):
        build_panel({"type": "code", "bogus": 1}, chain)
