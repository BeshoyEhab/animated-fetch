from animated_fetch.frame import (
    blank_frame,
    clip_text,
    pad_text,
    sanitize_text,
    text_frame,
    visible_width,
)


def test_visible_width_ignores_csi_and_osc():
    assert visible_width("\x1b[31mred\x1b[0m") == 3
    assert visible_width("\x1b]8;;https://example.com\x07link\x1b]8;;\x07") == 4


def test_visible_width_counts_wide_characters():
    assert visible_width("界") == 2


def test_sanitize_text_keeps_sgr_and_drops_cursor_control():
    assert sanitize_text("\x1b[32mhello\x1b[0m\r\x1b[2J") == "\x1b[32mhello\x1b[0m"


def test_clip_text_respects_visible_width_and_adds_ellipsis():
    clipped = clip_text("\x1b[31mabcdef\x1b[0m", 4)
    assert visible_width(clipped) == 4
    assert clipped.endswith("\x1b[0m")
    assert "…" in clipped


def test_pad_text_and_blank_frame():
    assert pad_text("ab", 4) == "ab  "
    frame = blank_frame(3, 2)
    assert frame.width == 3
    assert frame.height == 2
    assert frame.lines == ["   ", "   "]


def test_text_frame_centers_content_vertically():
    frame = text_frame(["x"], 3, 3)
    assert frame.lines == ["   ", "x  ", "   "]
