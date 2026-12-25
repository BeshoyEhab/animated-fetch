import subprocess
import sys

import pytest

from animated_fetch.app import App
from animated_fetch.cli import art_spec, coerce, main
from animated_fetch.config import from_dict, load_file
from animated_fetch.frame import Size, visible_width
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.factory import build_panel
from animated_fetch.providers.base import ProviderChain
from animated_fetch.providers.builtin import BuiltinProvider
from animated_fetch.providers.command import CommandProvider


def make_app(chain=None, **art):
    chain = chain or ProviderChain([CommandProvider("echo", ["echo", "hello"])])
    panels = {"art": build_panel({"type": "scene", "scene": "mug", "eggs": False, **art}, chain, "truecolor"),
              "info": build_panel({"type": "info"}, chain)}
    return App(panels), panels


@pytest.mark.parametrize("cols,rows", [(100, 30), (60, 20), (30, 12), (230, 70)])
def test_composed_frame_fits_terminal(cols, rows):
    app, panels = make_app()
    plan = app.plan(Size(cols, rows))
    for p in panels.values():
        p.start()
    lines = app.compose(plan, RenderContext(3, 0.3, 10), cols)
    assert len(lines) == plan.height <= rows - 1
    assert max(visible_width(line) for line in lines) <= cols - 1


def test_info_text_is_centered_on_art_focus():
    app, _ = make_app()
    plan = app.plan(Size(100, 30))
    lines = app.compose(plan, RenderContext(3, 0.3, 10), 100)
    row = next(i for i, line in enumerate(lines) if "hello" in line)
    assert abs(row - plan.height / 2) < plan.height * 0.25


def test_narrow_terminal_hides_art_keeps_info():
    app, _ = make_app()
    plan = app.plan(Size(20, 10))
    assert plan.rects["art"].columns == 0


def test_requires_art_and_info_without_layout():
    with pytest.raises(ValueError):
        App({"art": object()})


def test_config_parsing():
    cfg = from_dict({"fps": 5, "info": {"providers": ["builtin"]}, "panels": {"art": {"type": "scene", "scene": "water-tank"}}})
    assert cfg.fps == 5 and cfg.providers == ["builtin"] and cfg.panels["art"]["scene"] == "water-tank"


def test_art_spec_resolution(tmp_path):
    assert art_spec("mug", {"view": "top"}) == {"type": "scene", "scene": "mug", "view": "top"}
    assert art_spec("cmd:date", {})["type"] == "command"
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"x")
    assert art_spec(str(gif), {})["type"] == "media"
    with pytest.raises(ValueError):
        art_spec("definitely-not-a-thing", {})
    assert coerce("3") == 3 and coerce("1.5") == 1.5 and coerce("true") is True and coerce("rust") == "rust"


def test_cli_list_and_once(capsys, monkeypatch):
    assert main(["--list"]) == 0
    assert "mug" in capsys.readouterr().out
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("LINES", "30")
    assert main(["--once", "--info", "echo hi", "-o", "view=top"]) == 0


def test_cli_bad_option_reports_error_not_traceback(capsys):
    assert main(["--once", "-o", "view=sideways"]) == 2
    assert "view must be" in capsys.readouterr().err


def test_legacy_neural_entry_still_runs():
    out = subprocess.run([sys.executable, "neural.py", "--once", "--info", "echo hi"], capture_output=True,
                         text=True, env={"COLUMNS": "100", "LINES": "30", "PATH": "/usr/bin:/bin", "PYTHONPATH": "."}, timeout=20)
    assert out.returncode == 0 and "hi" in out.stdout


def test_provider_chain_falls_back():
    chain = ProviderChain([CommandProvider("bad", ["definitely-missing-binary-xyz"]), BuiltinProvider()])
    assert chain.fetch() and chain.errors


def test_info_with_blank_separators_keeps_its_last_lines():
    lines = [
        "Arch Linux x86_64",
        "Linux 7.3.6-arch1-1",
        "packages",
        "fish",
        "",
        "Hyprland",
        "kitty",
        "",
        "Host",
        "CPU",
        "GPU",
        "Display",
        "Memory",
        "Disk /",
        "Disk /mnt/C",
        "Disk /mnt/D",
        "Uptime 14 hours",
    ]

    class Provider:
        def fetch(self):
            return lines

    chain = ProviderChain([Provider()])
    panels = {"art": build_panel({"type": "scene", "scene": "mug", "eggs": False}, chain, "truecolor"),
              "info": build_panel({"type": "info"}, chain)}
    app = App(panels)
    plan = app.plan(Size(160, 45))
    out = "\n".join(app.compose(plan, RenderContext(3, 0.3, 10), 160))
    for line in lines:
        if line:
            assert line in out, line


def test_cli_unknown_scene_option_reports_error(capsys):
    assert main(["--once", "--info", "echo hi", "-o", "nonsense=1"]) == 2
    err = capsys.readouterr().err
    assert "nonsense" in err and "Traceback" not in err


def test_cli_option_without_equals_reports_error(capsys):
    assert main(["--once", "--info", "echo hi", "-o", "logo"]) == 2
    err = capsys.readouterr().err
    assert "KEY=VALUE" in err


def test_cli_info_command_keeps_quoted_argument(capsys):
    assert main(["--once", "--info", "printf '%s\\n' 'hello world'", "--color", "256"]) == 0
    out = capsys.readouterr().out
    assert "hello world" in out


def test_cli_bad_or_missing_config_reports_error(capsys, tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("fps = [oops")
    assert main(["--config", str(bad), "--once", "--info", "echo hi"]) == 2
    assert "animated-fetch:" in capsys.readouterr().err
    assert main(["--config", str(tmp_path / "missing.toml"), "--once", "--info", "echo hi"]) == 2
    assert "animated-fetch:" in capsys.readouterr().err


def test_layout_with_missing_panel_is_rejected(capsys, tmp_path):
    path = tmp_path / "layout.toml"
    path.write_text(
        '[panels.art]\ntype = "scene"\nscene = "mug"\n'
        '[panels.info]\ntype = "info"\n'
        '[layout]\ntype = "columns"\nchildren = [{ panel = "art" }, { panel = "missing" }]\n'
    )
    assert main(["--config", str(path), "--once", "--info", "echo hi"]) == 2
    err = capsys.readouterr().err
    assert "missing" in err


def test_python_m_animated_fetch_entrypoint():
    out = subprocess.run(
        [sys.executable, "-m", "animated_fetch", "--once", "--info", "echo hi"],
        capture_output=True, text=True,
        env={"COLUMNS": "100", "LINES": "30", "PATH": "/usr/bin:/bin", "PYTHONPATH": "."},
        timeout=20,
    )
    assert out.returncode == 0 and "hi" in out.stdout, out.stderr


@pytest.mark.parametrize("bad", [
    {"fps": "fast"}, {"fps": 0}, {"fps": True}, {"gap": -1}, {"color": "rainbow"},
    {"debug": "yes"}, {"info": {"providers": "builtin"}}, {"info": {"providers": [1]}},
    {"info": {"providers": [""]}}, {"info": {"bogus": 1}}, {"nope": 1},
    {"panels": {"art": "mug"}}, {"panels": {"art": []}}, {"layout": "columns"},
])
def test_config_rejects_invalid_types_and_unknown_keys(bad):
    with pytest.raises(ValueError):
        from_dict(bad)


def test_cli_invalid_config_value_reports_friendly_error(capsys, tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text("fps = 'fast'\n")
    assert main(["--config", str(path), "--once", "--info", "echo hi"]) == 2
    err = capsys.readouterr().err
    assert "fps" in err and "Traceback" not in err


def test_config_search_uses_xdg_and_never_the_current_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert load_file(None) == {}
    xdg = tmp_path / "xdg" / "animated-fetch"
    xdg.mkdir(parents=True)
    (xdg / "config.toml").write_text("fps = 7\n")
    assert load_file(None)["fps"] == 7
    (tmp_path / "neural.toml").write_text("fps = 4\n")
    assert load_file(None)["fps"] == 7


def test_cli_unknown_art_reports_friendly_exit_2(capsys):
    assert main(["--art", "definitely-not-a-thing", "--once", "--info", "echo hi"]) == 2
    err = capsys.readouterr().err
    assert "animated-fetch:" in err and "Traceback" not in err


def test_cli_unknown_panel_option_reports_friendly_exit_2(capsys, tmp_path):
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"not really a gif")
    assert main(["--art", str(gif), "-o", "bogus=1", "--once", "--info", "echo hi"]) == 2
    err = capsys.readouterr().err
    assert "animated-fetch:" in err and "bogus" in err and "Traceback" not in err


def test_no_color_app_compose_and_cli_wiring(monkeypatch):
    app, panels = make_app()
    for p in panels.values():
        p.start()
    plain_app = App(panels, no_color=True)
    plan = plain_app.plan(Size(100, 30))
    color_lines = app.compose(plan, RenderContext(3, 0.3, 10), 100)
    plain_lines = plain_app.compose(plan, RenderContext(3, 0.3, 10), 100)
    assert any("\x1b[" in line for line in color_lines)
    assert all("\x1b[" not in line for line in plain_lines)

    seen = []

    class FakeApp:
        def __init__(self, *args, **kwargs):
            seen.append(kwargs)

        def run(self):
            return 0

    monkeypatch.setattr("animated_fetch.cli.App", FakeApp)
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert main(["--once", "--info", "echo hi", "--no-color"]) == 0
    assert seen[-1].get("no_color") is True
    assert main(["--once", "--info", "echo hi"]) == 0
    assert seen[-1].get("no_color") is False
    monkeypatch.setenv("NO_COLOR", "1")
    assert main(["--once", "--info", "echo hi"]) == 0
    assert seen[-1].get("no_color") is True


def test_compose_does_not_mutate_panel_frames():
    from animated_fetch.frame import Frame

    shared = ["line one", "", "line three"]
    frame = Frame(20, 5, shared)

    class SharedInfo:
        def preferred_size(self, available):
            return Size(20, 5)

        def start(self): pass
        def stop(self): pass

        def render(self, size, ctx):
            return frame

    chain = ProviderChain([CommandProvider("echo", ["echo", "hello"])])
    art = build_panel({"type": "scene", "scene": "mug", "eggs": False}, chain, "truecolor")
    app = App({"art": art, "info": SharedInfo()})
    plan = app.plan(Size(100, 30))
    app.compose(plan, RenderContext(3, 0.3, 10), 100)
    assert shared == ["line one", "", "line three"]


def test_cli_doctor_reports_backends_and_config(capsys, tmp_path):
    cfg = tmp_path / "custom.toml"
    cfg.write_text("fps = 5\n")
    assert main(["--doctor", "--config", str(cfg)]) == 0
    out = capsys.readouterr().out
    assert "fastfetch" in out and "ffmpeg" in out
    assert str(cfg) in out
    assert main(["--doctor"]) == 0
    assert "config" in capsys.readouterr().out


def test_cli_code_panel_renders(tmp_path):
    src = tmp_path / "hello.py"
    src.write_text("def greet():\n    return 'hello-code'\n\nprint(greet())\n")
    cfg = tmp_path / "code.toml"
    cfg.write_text(
        "[panels.art]\ntype = 'code'\n"
        f"path = {str(src)!r}\nlanguage = 'python'\nvalign = 'top'\n"
        "[panels.info]\ntype = 'info'\n"
    )
    import os
    os.environ["COLUMNS"], os.environ["LINES"] = "100", "30"
    assert main(["--config", str(cfg), "--once", "--info", "echo hi"]) == 0
