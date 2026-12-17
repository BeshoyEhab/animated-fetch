from animated_fetch.frame import Size, visible_width
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.mug import PROFILES, MugPanel, build


def test_mug_frame_fits_the_requested_rectangle():
    panel = MugPanel("big")
    panel.start()
    frame = panel.render(Size(80, 24), RenderContext(0, 0.0, 10))
    assert frame.width == 80
    assert frame.height == 24
    assert len(frame.lines) == 24
    assert all(visible_width(line) == 80 for line in frame.lines)


def test_preferred_size_fits_and_tiny_available_returns_zero():
    panel = MugPanel("small")
    preferred = panel.preferred_size(Size(80, 24))
    assert 0 < preferred.columns <= 80
    assert 0 < preferred.rows <= 24

    tiny = MugPanel("auto").preferred_size(Size(10, 5))
    assert tiny == Size(0, 0)


def test_internal_simulation_clock_is_fixed_at_ten_hertz():
    panel = MugPanel("big")
    panel.start()
    panel.render(Size(80, 24), RenderContext(0, 0.0, 30))
    tick = panel.internal_tick
    panel.render(Size(80, 24), RenderContext(1, 0.05, 30))
    assert panel.internal_tick == tick
    panel.render(Size(80, 24), RenderContext(2, 0.1, 30))
    assert panel.internal_tick == tick + 1


def test_classic_mug_handle_bars_have_equal_thickness():
    for P in PROFILES.values():
        hd = P["handle"]
        h0, h1 = P["BODY0"] + hd["top"], P["BODY0"] + hd["bot"]
        x = P["BX1"] + 1  # handle column, inside the horizontal bars but left of the vertical grip
        frame = build(0, P, [])
        for y in range(h0, h0 + hd["bar"]):
            assert frame[y][x] is not None, (P["W"], "top", y)
        for y in range(h1 - hd["bar"] + 1, h1 + 1):
            assert frame[y][x] is not None, (P["W"], "bottom", y)


def test_classic_mug_gives_light_logo_a_contrast_plate():
    from animated_fetch.canvas import Bitmap

    light = Bitmap([[(215, 215, 215)] * 8 for _ in range(8)])
    P = PROFILES["big"]
    grid = build(0, P, [], logo_mode="custom", logo_bmp=light)
    dark = sum(1 for y in range(P["BODY0"], P["BODY1"] + 1)
               for x in range(P["BX0"], P["BX1"] + 1)
               if isinstance(grid[y][x], tuple) and sum(grid[y][x]) < 240)
    assert dark > 20
