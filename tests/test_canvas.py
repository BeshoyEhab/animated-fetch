from animated_fetch.canvas import ERASE, Bitmap, Canvas, render_halfblocks


def filled(cv):
    return sum(c is not None for row in cv.rows for c in row)


def test_rect_fills_expected_pixels_at_any_scale():
    for scale in (1, 3):
        cv = Canvas(10 * scale, 10 * scale, 10, 10)
        cv.rect(2, 2, 4, 4, (255, 0, 0))
        assert filled(cv) == (4 * scale) ** 2


def test_ellipse_area_is_close_to_pi_r_squared():
    cv = Canvas(100, 100, 100, 100)
    cv.ellipse(50, 50, 30, 30, (1, 2, 3))
    assert abs(filled(cv) - 3.14159 * 900) < 80


def test_erase_and_shader_and_clipping():
    cv = Canvas(20, 20, 20, 20)
    cv.rect(0, 0, 20, 20, (9, 9, 9))
    cv.ellipse(10, 10, 4, 4, ERASE)
    assert cv.rows[10][10] is None and cv.rows[0][0] == (9, 9, 9)
    cv.rect(-5, -5, 100, 100, lambda u, v: (int(u * 255), 0, 0))   # off-canvas must not crash
    assert cv.rows[5][19][0] > cv.rows[5][0][0]


def test_poly_triangle_and_sector():
    cv = Canvas(40, 40, 40, 40)
    cv.poly([(0, 0), (40, 0), (0, 40)], (5, 5, 5))
    assert 700 < filled(cv) < 900
    cv2 = Canvas(40, 40, 40, 40)
    cv2.sector(20, 20, 15, 0.5, 6.0, (5, 5, 5))      # pac-man style wedge missing
    assert cv2.rows[20][30] is None and cv2.rows[20][10] is not None


def test_bitmap_samples_and_transparency():
    bmp = Bitmap([[(1, 1, 1), None], [None, (2, 2, 2)]])
    assert bmp.sample(0.1, 0.1) == (1, 1, 1) and bmp.sample(0.9, 0.1) is None and bmp.sample(1.0, 0.5) is None
    cv = Canvas(4, 4, 4, 4)
    cv.bitmap(bmp, 0, 0, 4, 4)
    assert cv.rows[0][0] == (1, 1, 1) and cv.rows[0][3] is None


def test_bitmap_warp_callback_remaps_sampling():
    bmp = Bitmap([[(255, 0, 0), (0, 255, 0)], [(0, 0, 255), (255, 255, 0)]])
    cv = Canvas(2, 2, 2, 2)
    cv.bitmap(bmp, 0, 0, 2, 2, warp=lambda u, v: (1.0 - u, 1.0 - v))
    assert cv.rows == [[(255, 255, 0), (0, 0, 255)], [(0, 255, 0), (255, 0, 0)]]


def test_halfblock_render_modes_and_widths():
    rows = [[(255, 0, 0), None], [(255, 0, 0), (0, 255, 0)]]
    tc = render_halfblocks(rows, "truecolor")
    assert len(tc) == 1 and "38;2;255;0;0" in tc[0]
    assert "38;5;" in render_halfblocks(rows, "256")[0]
