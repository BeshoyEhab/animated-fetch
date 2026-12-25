"""Phase 3 performance tests: lazy imports, caches, fast paths, cheaper rendering."""
from __future__ import annotations

import io
import subprocess
import sys

import pytest


def test_importing_cli_is_lazy():
    code = (
        "import sys, animated_fetch.cli; "
        "heavy = ['animated_fetch.app', 'animated_fetch.panels', 'animated_fetch.providers', "
        "'animated_fetch.scene', 'animated_fetch.config']; "
        "print([m for m in heavy if m in sys.modules])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_info_panel_caches_its_frame_per_size():
    from animated_fetch.frame import Size
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.info import InfoPanel
    from animated_fetch.providers.base import ProviderChain

    class Provider:
        calls = 0

        def fetch(self):
            Provider.calls += 1
            return ["hello", "world"]

    panel = InfoPanel(ProviderChain([Provider()]))
    ctx = RenderContext(0, 0.0, 10)
    a = panel.render(Size(20, 6), ctx)
    b = panel.render(Size(20, 6), ctx)
    c = panel.render(Size(10, 6), ctx)
    assert a is b and c is not a
    assert Provider.calls == 1


def test_code_panel_caches_transformed_frames_and_invalidates_on_reload(tmp_path):
    from animated_fetch.frame import Size
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.code import CodePanel

    path = tmp_path / "x.py"
    path.write_text("first\nsecond\n")
    panel = CodePanel(str(path), refresh=0.1, valign="top")
    ctx = RenderContext(0, 0.0, 10)
    a = panel.render(Size(20, 5), ctx)
    b = panel.render(Size(20, 5), ctx)
    assert a is b
    path.write_text("changed\n")
    panel._load(force=True)
    c = panel.render(Size(20, 5), ctx)
    assert c is not a and "changed" in c.lines[0]


def test_classic_mug_caches_static_body_layers_between_sweeps():
    from animated_fetch.frame import Size
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.mug import MugPanel

    panel = MugPanel("big")
    panel.start()
    # ticks 30 and 31 are outside the gloss sweep, so the body/logo layer is static
    first = panel.render(Size(80, 24), RenderContext(30, 3.0, 10)).lines
    second = panel.render(Size(80, 24), RenderContext(31, 3.1, 10)).lines
    assert first != second                       # steam still animates
    assert len(panel._layer_cache) == 1
    assert panel._layer_misses == 1


def test_logo_contrast_is_cached():
    from animated_fetch import logos

    logos.logo_contrast.cache_clear()
    bmp = logos.get_logo("python")
    for _ in range(3):
        logos.logo_contrast(bmp, (208, 208, 208))
    info = logos.logo_contrast.cache_info()
    assert info.hits >= 2 and info.misses == 1


def test_info_panel_does_not_recompute_cached_frame_on_followup_ticks():
    from animated_fetch.frame import Size
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.info import InfoPanel
    from animated_fetch.providers.base import ProviderChain

    class CountingChain(ProviderChain):
        pass

    panel = InfoPanel(ProviderChain([type("P", (), {"fetch": lambda self: ["x"]})()]))
    import animated_fetch.panels.info as info_mod
    real = info_mod.text_frame
    count = 0

    def spy(*args, **kwargs):
        nonlocal count
        count += 1
        return real(*args, **kwargs)

    info_mod.text_frame = spy
    try:
        for tick in range(4):
            panel.render(Size(12, 5), RenderContext(tick, tick / 10, 10))
    finally:
        info_mod.text_frame = real
    assert count == 1


def test_steam_kernel_is_cached():
    from animated_fetch import steam

    steam._kernel.cache_clear()
    k1 = steam._kernel(1.9)
    k2 = steam._kernel(1.9)
    assert k1 == k2
    info = steam._kernel.cache_info()
    assert info.misses == 1 and info.hits == 1


def test_steam_splat_reuses_cached_kernel_between_frames():
    from animated_fetch import steam
    from animated_fetch.canvas import Canvas
    from animated_fetch.steam import SteamSim

    steam._kernel.cache_clear()
    sim = SteamSim(0.0, -5.0, 5.0, 12.0, rng=__import__("random").Random(1))
    sim.preroll(30)
    cv = Canvas(60, 30, 10.0, 15.0)
    sim.splat(cv, 12.0)
    sim.splat(cv, 12.0)
    info = steam._kernel.cache_info()
    assert info.misses <= 1


def test_render_halfblocks_from_raw_rgb_matches_rows():
    from animated_fetch.canvas import render_halfblocks, render_halfblocks_rgb

    w, h = 4, 3
    buf = bytes([(x * 40 + y * 90 + c * 30) % 256 for y in range(h) for x in range(w) for c in range(3)])
    rows = [[tuple(buf[(y * w + x) * 3:(y * w + x) * 3 + 3]) for x in range(w)] for y in range(h)]
    for mode in ("truecolor", "256"):
        assert render_halfblocks_rgb(buf, w, h, mode) == render_halfblocks(rows, mode)


def test_render_halfblocks_from_raw_rgba_handles_transparency():
    from animated_fetch.canvas import render_halfblocks, render_halfblocks_rgba

    w, h = 2, 2
    buf = bytes([255, 0, 0, 255, 0, 255, 0, 0, 0, 0, 255, 128, 10, 20, 30, 10])
    rows = [[(buf[k], buf[k + 1], buf[k + 2]) if buf[k + 3] >= 128 else None
             for k in range(y * w * 4, (y + 1) * w * 4, 4)] for y in range(h)]
    assert render_halfblocks_rgba(buf, w, h, "truecolor") == render_halfblocks(rows, "truecolor")


def test_media_frame_cache_is_bounded_lru(tmp_path):
    from PIL import Image

    from animated_fetch.frame import Size
    from animated_fetch.panels.base import RenderContext
    from animated_fetch.panels.media import MediaPanel

    path = tmp_path / "a.png"
    Image.new("RGBA", (16, 16), (10, 120, 200, 255)).save(path)
    panel = MediaPanel(str(path), color="truecolor")
    panel.CACHE_SIZE = 3
    for cols in range(4, 12):
        panel.render(Size(cols, 6), RenderContext(0, 0.0, 10))
    assert len(panel._cache) <= 3
    # recently used entries survive, stale ones are evicted
    panel.render(Size(11, 6), RenderContext(0, 0.0, 10))
    assert len(panel._cache) == 3


def test_video_pump_stores_raw_bytes_not_tuple_grid(tmp_path):
    import io
    import threading

    from animated_fetch.panels.media import MediaPanel

    class FakeProc:
        def __init__(self, data):
            self.stdout = io.BytesIO(data)
            self._done = False

        def poll(self):
            return 0 if self._done else None

    panel = object.__new__(MediaPanel)
    panel.fps = 100
    panel._video_lock = threading.Lock()
    panel._playing = threading.Event()
    panel._playing.set()
    panel._video_proc = None
    panel._video_frame = None
    w, h = 2, 2
    raw = bytes(range(12))
    proc = FakeProc(raw)

    def fake_sleep(_):
        proc._done = True

    import animated_fetch.panels.media as media_mod
    real_sleep = media_mod.time.sleep
    media_mod.time.sleep = fake_sleep
    try:
        panel._video_proc = proc
        panel._pump(proc, w, h)
    finally:
        media_mod.time.sleep = real_sleep
    assert isinstance(panel._video_frame, bytes)
    assert len(panel._video_frame) == w * h * 3


def test_video_resize_is_debounced(tmp_path, monkeypatch):
    import animated_fetch.panels.media as media_mod
    from animated_fetch.frame import Size
    from animated_fetch.panels.base import RenderContext

    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00")
    if not __import__("shutil").which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    panel = media_mod.MediaPanel(str(video), color="truecolor")
    starts = []
    monkeypatch.setattr(panel, "_start_video", lambda w, h: starts.append((w, h)))
    now = [100.0]
    monkeypatch.setattr(media_mod.time, "monotonic", lambda: now[0])
    # No video running yet: first render starts immediately.
    panel.render(Size(16, 8), RenderContext(0, 0.0, 10))
    assert starts == [(16, 8)]
    # Simulate a running stream at the started size.
    panel._video_size = (16, 8)
    panel._video_frame = bytes(16 * 8 * 3)
    starts.clear()
    # Resizing once only records the pending size (no restart yet).
    panel.render(Size(20, 8), RenderContext(0, 0.0, 10))
    assert starts == []
    now[0] += 0.05
    panel.render(Size(20, 8), RenderContext(0, 0.0, 10))
    assert starts == []
    # Switching to another size before the debounce window resets it.
    now[0] += 0.05
    panel.render(Size(24, 8), RenderContext(0, 0.0, 10))
    now[0] += 0.25
    panel.render(Size(24, 8), RenderContext(0, 0.0, 10))
    assert starts == [(24, 12)]


def test_visible_width_is_cached():
    from animated_fetch import frame

    frame.visible_width.cache_clear()
    text = "\x1b[31mhello 世界\x1b[0m"
    a = frame.visible_width(text)
    b = frame.visible_width(text)
    assert a == b == 10
    info = frame.visible_width.cache_info()
    assert info.hits >= 1 and info.misses == 1


def test_interactive_draw_diffs_changed_lines_only():
    from animated_fetch.session import TerminalSession

    output = io.StringIO()
    session = TerminalSession(io.StringIO(), output)
    session.interactive = True
    session.draw(["same", "old", "tail"], 3)
    output.seek(0)
    output.truncate(0)
    session.draw(["same", "new", "tail"], 3)
    diff = output.getvalue()
    assert "new" in diff
    assert "same" not in diff and "tail" not in diff
    # no changes at all -> nothing written
    output.seek(0)
    output.truncate(0)
    session.draw(["same", "new", "tail"], 3)
    assert output.getvalue() == ""


def test_interactive_draw_resets_after_clear_and_resize():
    from animated_fetch.session import TerminalSession

    output = io.StringIO()
    session = TerminalSession(io.StringIO(), output)
    session.interactive = True
    session.draw(["a", "b"], 2)
    session.clear(2)
    output.seek(0)
    output.truncate(0)
    session.draw(["a", "b"], 2)
    assert "a" in output.getvalue() and "b" in output.getvalue()


def test_halfblock_sgr_only_emits_changed_attributes():
    from animated_fetch.canvas import render_halfblocks
    from animated_fetch.frame import strip_ansi

    rows = [[(255, 0, 0)] * 3, [(0, 255, 0), (0, 0, 255), (0, 0, 255)]]
    line = render_halfblocks(rows, "truecolor")[0]
    # foreground red is set once for all three cells, only background changes
    assert line.count("38;2;255;0;0") == 1
    assert "\x1b[0m" not in line[:-4]
    assert strip_ansi(line) == "▀▀▀"
    assert line.count("\x1b[") <= 4
