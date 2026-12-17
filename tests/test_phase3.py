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

    calls = []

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
