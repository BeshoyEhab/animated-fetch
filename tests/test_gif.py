"""GIF export of drawings, checked by reading the files back with Pillow."""

import io
import random

import pytest

from animated_fetch import gif
from animated_fetch.drawing import Drawing

Image = pytest.importorskip("PIL.Image")
RED, BLACK = (255, 0, 0), (0, 0, 0)


def read(data):
    """Every frame as RGBA pixels, plus its duration."""
    im = Image.open(io.BytesIO(data))
    out = []
    for k in range(im.n_frames):
        im.seek(k)
        raw = im.convert("RGBA").tobytes()
        out.append(([tuple(raw[i:i + 4]) for i in range(0, len(raw), 4)], im.info["duration"]))
    return im, out


def pixels(d, k):
    return [(*d.palette[c - 1], 255) if c else None for c in d.frames[k]]


def assert_same(d, frames):
    assert len(frames) == len(d.frames)
    for k, (got, _) in enumerate(frames):
        assert [p if p[3] else None for p in got] == pixels(d, k)


def test_gif_matches_drawing():
    frames = tuple(bytes((x + y + k) % 3 for y in range(24) for x in range(24)) for k in range(3))
    d = Drawing(24, 24, 8, (RED, BLACK), frames)
    im, got = read(gif.encode(d, zoom=1))
    assert im.size == (24, 24)
    assert_same(d, got)


@pytest.mark.parametrize("size", [24, 48, 96])
def test_gif_is_enlarged_to_384(size):
    cells = bytearray(size * size)
    cells[size + 1] = 1
    im, got = read(gif.encode(Drawing(size, size, 8, (RED,), (bytes(cells),))))
    assert im.size == (384, 384)
    zoom = 384 // size
    red = {(i % 384 // zoom, i // 384 // zoom) for i, p in enumerate(got[0][0]) if p[3]}
    assert red == {(1, 1)}
    assert sum(1 for p in got[0][0] if p[3]) == zoom * zoom


def test_gif_with_255_colors_and_noise():
    rng = random.Random(1)
    palette = tuple((k, 255 - k, k * 7 % 256) for k in range(255))
    d = Drawing(96, 96, 8, palette, tuple(bytes(rng.randrange(256) for _ in range(9216)) for _ in range(2)))
    assert_same(d, read(gif.encode(d, zoom=1))[1])


def test_moving_dot_leaves_no_trail():
    frames = tuple(bytes(1 if i == k else 0 for i in range(576)) for k in range(4))
    d = Drawing(24, 24, 8, (RED,), frames)
    assert_same(d, read(gif.encode(d, zoom=1))[1])


def test_empty_drawing():
    d = Drawing(24, 24, 8, (), (bytes(576),))
    assert_same(d, read(gif.encode(d, zoom=1))[1])


def test_gif_timing():
    frames = tuple(bytes([k]) * 576 for k in (1, 2))
    im, got = read(gif.encode(Drawing(24, 24, 8, (RED, BLACK), frames), zoom=1))
    assert [t for _, t in got] == [120, 120]
    assert im.info["loop"] == 0


def test_every_code_width_boundary():
    """Files that end right where codes get wider are easy to get wrong."""
    rng = random.Random(2)
    noise = bytes(rng.randrange(1, 256) for _ in range(5000))
    for length in [*range(250, 262), *range(505, 520), *range(760, 775), *range(1780, 1800), *range(3830, 3850)]:
        d = Drawing(length, 1, 8, tuple((k, k, k) for k in range(255)), (noise[:length],))
        assert_same(d, read(gif.encode(d, zoom=1))[1])
