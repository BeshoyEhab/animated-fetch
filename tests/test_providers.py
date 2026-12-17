import sys

import pytest

from animated_fetch.frame import sanitize_text
from animated_fetch.providers.base import (
    InfoProvider,
    ProviderChain,
    ProviderError,
)
from animated_fetch.providers.builtin import BuiltinProvider
from animated_fetch.providers.command import CommandProvider
from animated_fetch.providers.fastfetch import FastfetchProvider
from animated_fetch.providers.neofetch import NeofetchProvider


class WorkingProvider:
    def fetch(self):
        return ["OS      TestOS"]


class FailingProvider:
    def fetch(self):
        raise ProviderError("nope")


def test_builtin_provider_lines():
    lines = BuiltinProvider().fetch()
    assert any("OS" in line for line in lines)
    assert any("User" in line for line in lines)
    assert all(line for line in lines)


def test_builtin_provider_survives_missing_proc(monkeypatch, tmp_path):
    provider = BuiltinProvider(proc_root=str(tmp_path / "nope"), os_release=str(tmp_path / "nope"))
    lines = provider.fetch()
    assert lines
    monkeypatch.setattr("platform.system", lambda: "TestOS")
    assert any("TestOS" in line for line in BuiltinProvider(proc_root=str(tmp_path / "nope"), os_release=str(tmp_path / "nope")).fetch())


def test_chain_falls_back_and_records_errors():
    chain = ProviderChain([FailingProvider(), WorkingProvider()])
    assert chain.fetch() == ["OS      TestOS"]
    assert len(chain.errors) == 1
    assert "nope" in chain.errors[0]


def test_chain_returns_empty_when_all_fail():
    chain = ProviderChain([FailingProvider(), FailingProvider()])
    assert chain.fetch() == []
    assert len(chain.errors) == 2


def test_command_provider_captures_stdout():
    provider = CommandProvider("py", [sys.executable, "-c", "print('hello')"])
    assert provider.fetch() == ["hello"]


def test_command_provider_raises_on_nonzero_exit():
    provider = CommandProvider("py", [sys.executable, "-c", "import sys; sys.exit(3)"])
    with pytest.raises(ProviderError):
        provider.fetch()


def test_fastfetch_uses_config_when_present(monkeypatch, tmp_path):
    cfg = tmp_path / "neo.jsonc"
    cfg.write_text("{}")
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen["kwargs"] = kwargs
        return SimpleNamespace(returncode=0, stdout="OS      x\n")

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/fastfetch")
    monkeypatch.setattr("subprocess.run", fake_run)
    provider = FastfetchProvider(config_path=str(cfg))
    assert provider.fetch() == ["OS      x"]
    assert seen["argv"][0] == "fastfetch"
    assert seen["argv"][1] == "-c"
    assert seen["argv"][2] == str(cfg)
    assert "--pipe" in seen["argv"]
    assert seen["kwargs"]["timeout"] == provider.timeout


def test_fastfetch_plain_without_config(monkeypatch, tmp_path):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        return SimpleNamespace(returncode=0, stdout="OS      x\n")

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/fastfetch")
    monkeypatch.setattr("subprocess.run", fake_run)
    provider = FastfetchProvider(config_path=str(tmp_path / "missing.jsonc"))
    assert provider.fetch() == ["OS      x"]
    assert seen["argv"] == ["fastfetch", "--pipe", "false", "--logo", "none"]


def test_fastfetch_missing_binary_raises(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    with pytest.raises(ProviderError):
        FastfetchProvider().fetch()


def test_neofetch_default_args(monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        return SimpleNamespace(returncode=0, stdout="OS      x\n")

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/neofetch")
    monkeypatch.setattr("subprocess.run", fake_run)
    NeofetchProvider().fetch()
    assert seen["argv"] == ["neofetch", "--stdout", "--off"]


def test_sanitize_text_strips_cursor_and_cr():
    assert sanitize_text("a\x1b[2Jb\r") == "ab"


class SimpleNamespace:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def test_command_panel_streams_lines_while_command_runs():
    from animated_fetch.frame import Size, strip_ansi
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.command import CommandPanel

    code = "import time; print('first', flush=True); time.sleep(0.5); print('second', flush=True); time.sleep(2)"
    panel = CommandPanel([sys.executable, "-c", code], interval=0.1, timeout=0)
    try:
        panel.start()
        frame0 = panel.render(Size(30, 5), RenderContext(0, 0, 10))
        text0 = "\n".join(strip_ansi(l) for l in frame0.lines)
        assert "first" in text0
        import time
        deadline = time.monotonic() + 2.0
        seen = text0
        while time.monotonic() < deadline and "second" not in seen:
            time.sleep(0.05)
            frame = panel.render(Size(30, 5), RenderContext(1, 0.1, 10))
            seen = "\n".join(strip_ansi(l) for l in frame.lines)
        assert "second" in seen
    finally:
        panel.stop()


def test_command_panel_renders_cursor_addressed_screen():
    from animated_fetch.frame import Size, strip_ansi
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.command import CommandPanel

    code = (
        "import sys, time; sys.stdout.write('\\x1b[2J\\x1b[1;1Hhello\\x1b[2;3Hworld\\x1b[32m\\x1b[1;1H\x1b[32mhi\\x1b[0m'); "
        "sys.stdout.flush(); time.sleep(2)"
    )
    panel = CommandPanel([sys.executable, "-c", code], interval=0.1, timeout=0)
    try:
        panel.start()
        frame = panel.render(Size(20, 4), RenderContext(0, 0, 10))
        rows = [strip_ansi(l) for l in frame.lines]
        assert "hi" in rows[0]
        assert "world" in rows[1]
    finally:
        panel.stop()


def test_ansi_screen_full_width_line_does_not_double_wrap():
    from animated_fetch.panels.command import _Screen

    screen = _Screen(3, 5)
    screen.feed("\x1b[2J\x1b[1;1Habcde\nnext")
    lines = ["".join(char for char, _ in row).rstrip() for row in screen.grid]
    assert lines[:2] == ["abcde", "next"]


def test_command_panel_gives_cmatrix_one_extra_column_to_fill_panel(tmp_path):
    from animated_fetch.frame import Size, strip_ansi
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.command import CommandPanel

    script = tmp_path / "cmatrix"
    script.write_text(
        f"#!{sys.executable}\n"
        "import os, sys, time\n"
        "cols, rows = int(os.environ['COLUMNS']), int(os.environ['LINES'])\n"
        "line = ''.join(str(i % 10) for i in range(cols - 1))\n"
        "sys.stdout.write('\\x1b[2J\\x1b[1;1H' + '\\n'.join([line] * rows))\n"
        "sys.stdout.flush()\n"
        "time.sleep(5)\n"
    )
    script.chmod(0o755)
    panel = CommandPanel([str(script), "-b"], interval=0.1, timeout=0)
    try:
        panel.start()
        frame = panel.render(Size(10, 2), RenderContext(0, 0, 10))
        rows = [strip_ansi(line).rstrip() for line in frame.lines]
        assert rows == ["0123456789", "0123456789"]
    finally:
        panel.stop()
