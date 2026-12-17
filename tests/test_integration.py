import sys

import pytest

from animated_fetch.config import from_dict, load_file
from animated_fetch.frame import strip_ansi
from animated_fetch.cli import main


def test_example_configs_parse_and_use_expected_panels():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "examples"
    image = from_dict(load_file(str(root / "image.toml")))
    assert image.panels["art"]["type"] == "media"
    command = from_dict(load_file(str(root / "command.toml")))
    assert command.panels["art"]["type"] == "command"
    dashboard = from_dict(load_file(str(root / "dashboard.toml")))
    assert set(dashboard.panels) == {"art", "code", "info"}
    assert dashboard.layout and dashboard.layout["type"] == "columns"
    cmatrix = from_dict(load_file(str(root / "cmatrix.toml")))
    assert cmatrix.panels["art"]["argv"][0] == "cmatrix"
    combo = from_dict(load_file(str(root / "cmatrix-mug.toml")))
    assert set(combo.panels) == {"mug", "matrix", "info"}
    assert combo.layout and combo.layout["type"] == "columns"


def test_dashboard_config_renders_three_panels(capsys, tmp_path, monkeypatch):
    pytest.importorskip("PIL")
    src = tmp_path / "sample.py"
    src.write_text("def dashboard_token():\n    return 42\n")
    cfg = tmp_path / "dashboard.toml"
    cfg.write_text(
        "[panels.art]\ntype = 'scene'\nscene = 'mug'\nview = 'side'\neggs = false\n"
        "[panels.code]\ntype = 'code'\n"
        f"path = {str(src)!r}\nlanguage = 'python'\nvalign = 'top'\n"
        "[panels.info]\ntype = 'info'\n"
        "[layout]\ntype = 'columns'\nratios = [1.2, 1.0]\n"
        "children = [\n"
        "  { type = 'rows', ratios = [1.0, 0.8], children = [\n"
        "    { panel = 'art' },\n"
        "    { panel = 'code' },\n"
        "  ] },\n"
        "  { panel = 'info' },\n"
        "]\n"
    )
    monkeypatch.setenv("COLUMNS", "120")
    monkeypatch.setenv("LINES", "40")
    assert main(["--config", str(cfg), "--once", "--info", "echo info-token"]) == 0
    out = strip_ansi(capsys.readouterr().out)
    assert "dashboard_token" in out and "info-token" in out


def test_image_config_prints_block_art(capsys, tmp_path, monkeypatch):
    Image = pytest.importorskip("PIL.Image")
    img = tmp_path / "red.png"
    Image.new("RGB", (16, 16), (255, 0, 0)).save(img)
    cfg = tmp_path / "image.toml"
    cfg.write_text(
        "[panels.art]\ntype = 'media'\n"
        f"path = {str(img)!r}\nlogo = 'none'\n"
        "[panels.info]\ntype = 'info'\n"
    )
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setenv("LINES", "30")
    assert main(["--config", str(cfg), "--once", "--info", "echo hi"]) == 0
    out = capsys.readouterr().out
    assert "▀" in out or "▄" in out or "█" in out
