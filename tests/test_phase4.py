"""Phase 4 UI polish: scene metadata, info wrapping, panel overrides, resize refresh."""

from __future__ import annotations

import io

import pytest

from animated_fetch.app import App
from animated_fetch.cli import main
from animated_fetch.frame import Size, strip_ansi, visible_width
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.factory import build_panel
from animated_fetch.panels.info import InfoPanel
from animated_fetch.providers.base import ProviderChain


class LinesProvider:
    def __init__(self, lines):
        self._lines = lines

    def fetch(self):
        return list(self._lines)


def _info(lines, **kw):
    return InfoPanel(ProviderChain([LinesProvider(lines)]), **kw)


# ---- --list metadata ----

def test_scene_metadata_reports_description_and_options():
    from animated_fetch.scene import scene_info

    info = scene_info("mug")
    assert info["description"]
    assert "mug" in info["description"].lower()
    assert "view" in info["options"] and "side" in info["options"]["view"]
    assert "logo" in info["options"] and "steam" in info["options"]


def test_cli_list_shows_descriptions_and_options(capsys):
    assert main(["--list"]) == 0
    out = capsys.readouterr().out
    assert "scenes:" in out and "logos:" in out
    assert "mug" in out and "water-tank" in out
    assert "A ceramic mug" in out
    assert "view" in out and "side | angled | top" in out


# ---- info soft-wrap ----

def test_info_wraps_long_lines_instead_of_clipping():
    panel = _info(["short", "alpha beta gamma delta epsilon zeta"])
    frame = panel.render(Size(12, 8), RenderContext(0, 0.0, 10))
    text = "\n".join(strip_ansi(line) for line in frame.lines)
    assert "…" not in text
    words = text.split()
    for word in ["short", "alpha", "beta", "gamma", "delta", "epsilon", "zeta"]:
        assert word in words
    assert all(visible_width(line) <= 12 for line in frame.lines)


def test_info_wrap_preserves_ansi_colour_across_a_line_break():
    panel = _info(["\x1b[31mhello world again\x1b[0m"])
    frame = panel.render(Size(10, 6), RenderContext(0, 0.0, 10))
    filled = [line for line in frame.lines if strip_ansi(line).strip()]
    assert len(filled) >= 2
    assert "".join(strip_ansi(line).strip() for line in filled).replace(" ", "") == "helloworldagain"
    # every wrapped piece starts coloured again and resets at the end
    for line in filled:
        assert ("\x1b[31m" in line and line.rstrip().endswith("\x1b[0m")) or line.endswith("\x1b[0m")


def test_info_wrap_can_be_disabled():
    panel = _info(["alpha beta gamma delta"], wrap=False)
    frame = panel.render(Size(8, 4), RenderContext(0, 0.0, 10))
    text = "\n".join(strip_ansi(line) for line in frame.lines)
    assert "…" in text and "delta" not in text


def test_info_preferred_size_accounts_for_wrapping():
    panel = _info(["word " * 20])
    assert panel.preferred_size(Size(10, 40)).rows > 1
    assert panel.preferred_size(Size(200, 40)).rows == 1


def test_app_plan_leaves_room_for_all_wrapped_info_lines():
    provider = LinesProvider([" ".join(f"word{i:02d}" for i in range(24))])
    chain = ProviderChain([provider])
    panels = {
        "art": build_panel({"type": "scene", "scene": "mug", "eggs": False}, chain, "truecolor"),
        "info": InfoPanel(chain),
    }
    app = App(panels)
    plan = app.plan(Size(70, 32))
    for panel in panels.values():
        panel.start()
    out = "\n".join(strip_ansi(line) for line in app.compose(plan, RenderContext(0, 0.0, 10), 70))
    for i in range(24):
        assert f"word{i:02d}" in out
    assert plan.height <= 31


def test_wrap_text_handles_hard_breaks_and_wide_characters():
    from animated_fetch.frame import wrap_text

    assert wrap_text("abcdef", 3) == ["abc", "def"]
    assert wrap_text("a  b", 10) == ["a  b"]
    wrapped = wrap_text("世界世界", 4)
    assert wrapped == ["世界", "世界"]


# ---- per-panel CLI overrides ----

def test_cli_panel_overrides_reach_any_panel(monkeypatch):
    seen = []

    class FakeApp:
        def __init__(self, panels, *args, **kwargs):
            seen.append(panels)

        def run(self):
            return 0

    monkeypatch.setattr("animated_fetch.cli.App", FakeApp)
    assert main([
        "--once", "--info", "echo hi",
        "--panel", "info.valign=top",
        "--panel", "art.view=top",
    ]) == 0
    panels = seen[-1]
    assert panels["info"].valign == "top"
    assert panels["art"].opts["view"] == "top"


def test_cli_panel_override_errors_are_friendly(capsys):
    assert main(["--once", "--info", "echo hi", "--panel", "art.view"]) == 2
    err = capsys.readouterr().err
    assert "PANEL.KEY=VALUE" in err and "Traceback" not in err
    assert main(["--once", "--info", "echo hi", "--panel", "nope.x=1"]) == 2
    err = capsys.readouterr().err
    assert "unknown panel" in err and "nope" in err and "Traceback" not in err


# ---- resize without a full clear ----

def test_terminal_resize_redraws_in_place_without_clear_screen():
    from animated_fetch.session import TerminalSession

    output = io.StringIO()
    session = TerminalSession(io.StringIO(), output)
    session.interactive = True
    session.draw(["old one", "old two"], 2)
    output.seek(0)
    output.truncate(0)
    session.resize(3)
    first = output.getvalue()
    assert "\x1b[2J" not in first and "\x1b[H" not in first
    output.seek(0)
    output.truncate(0)
    session.draw(["new one", "new two", "new three"], 3)
    assert "new one" in output.getvalue()


def test_app_resize_uses_in_place_redraw_not_full_clear(monkeypatch):
    import animated_fetch.app as app_mod

    class StubPanel:
        def preferred_size(self, available):
            return Size(min(10, available.columns), min(2, available.rows))

        def start(self): pass
        def stop(self): pass

        def render(self, size, ctx):
            from animated_fetch.frame import Frame

            return Frame(size.columns, size.rows, ["." * size.columns for _ in range(size.rows)])

    class FakeTerminal:
        interactive = True

        def __init__(self):
            self.keys = iter([None, "q"])
            self.resized = []
            self.clears = 0

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def reserve(self, height): pass

        def clear(self, height):
            self.clears += 1

        def resize(self, height):
            self.resized.append(height)

        def draw(self, lines, height): pass

        def read_key(self, timeout):
            return next(self.keys, None)

    sizes = iter([Size(40, 10), Size(40, 10), Size(60, 15)])
    monkeypatch.setattr(App, "_size", staticmethod(lambda: next(sizes, Size(60, 15))))
    fake = FakeTerminal()
    monkeypatch.setattr(app_mod, "TerminalSession", lambda: fake)
    app = App({"art": StubPanel(), "info": StubPanel()}, once=False)
    assert app.run() == 0
    assert fake.resized and fake.clears == 0


# ---- shell completions, --new-config, man page ----

@pytest.mark.parametrize("shell, marker", [
    ("bash", "complete -F _animated_fetch animated-fetch"),
    ("zsh", "#compdef animated-fetch"),
    ("fish", "complete -c animated-fetch"),
])
def test_cli_completions_prints_a_script_for_common_shells(shell, marker, capsys):
    assert main(["--completions", shell]) == 0
    out = capsys.readouterr().out
    assert marker in out and "--art" in out and "--panel" in out


def test_new_config_writes_a_valid_starter_and_refuses_to_overwrite(tmp_path, monkeypatch, capsys):
    from animated_fetch.config import from_dict, load_file

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert main(["--new-config"]) == 0
    path = tmp_path / "animated-fetch" / "config.toml"
    assert path.exists()
    text = path.read_text()
    assert "[panels.art]" in text and 'scene = "mug"' in text
    assert from_dict(load_file(str(path))).panels["art"]["scene"] == "mug"
    assert main(["--new-config"]) == 2
    assert "exists" in capsys.readouterr().err

    custom = tmp_path / "custom.toml"
    assert main(["--new-config", str(custom)]) == 0
    assert custom.exists()


def test_man_page_is_shipped_and_printable(capsys):
    from importlib import resources

    page = resources.files("animated_fetch").joinpath("man/animated-fetch.1").read_text(encoding="utf-8")
    assert ".TH ANIMATED-FETCH" in page and "\\-\\-art" in page
    assert main(["--man"]) == 0
    out = capsys.readouterr().out
    assert ".TH ANIMATED-FETCH" in out and "\\-\\-panel" in out


def test_cli_panel_override_with_misplaced_dot_is_a_friendly_error(capsys):
    assert main(["--once", "--info", "echo hi", "--panel", "a=b.c"]) == 2
    err = capsys.readouterr().err
    assert "PANEL.KEY=VALUE" in err and "Traceback" not in err


def test_wrap_text_preserves_leading_indentation_on_the_first_line():
    from animated_fetch.frame import wrap_text

    wrapped = wrap_text("    alpha beta gamma", 10)
    assert wrapped[0].startswith("    ")
    assert all(visible_width(line) <= 10 for line in wrapped)
    assert "".join(wrapped).replace(" ", "") == "alphabetagamma"
