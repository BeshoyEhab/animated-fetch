"""Plays a drawing made with ``--draw``."""

from __future__ import annotations

from collections import Counter

from ..canvas import Canvas
from ..color import RGB
from ..drawing import Drawing
from ..scene import Scene


def _cells(cells: int, pixels: int) -> list[range]:
    """Which cells each output pixel covers along one axis."""
    if pixels >= cells:
        firsts = ((2 * i + 1) * cells // (2 * pixels) for i in range(pixels))
        return [range(c, c + 1) for c in firsts]
    owner = [(2 * c + 1) * pixels // (2 * cells) for c in range(cells)]
    return [range(owner.index(i), owner.index(i) + owner.count(i)) for i in range(pixels)]


def _most_common(cells: list[int]) -> int:
    counts = Counter(c for c in cells if c)
    return min(counts, key=lambda c: (-counts[c], c)) if counts else 0


def reduce_frame(frame: bytes, w: int, h: int, pw: int, ph: int) -> bytes:
    """Resize palette numbers. Shrinking keeps the most common color, so thin lines stay visible.

    ``draw/web/model.js`` has the same rule for the preview; ``tests/reduce_cases.json`` checks both.
    """
    if (w, h) == (pw, ph):
        return frame
    columns, out = _cells(w, pw), bytearray()
    if pw >= w and ph >= h:             # enlarging: every pixel shows one cell
        firsts = [xs[0] for xs in columns]
        wide = [bytes([frame[y * w + x] for x in firsts]) for y in range(h)]
        return b"".join(wide[ys[0]] for ys in _cells(h, ph))
    for rows in _cells(h, ph):
        lines = [frame[y * w:(y + 1) * w] for y in rows]
        out += bytes(_most_common([line[x] for line in lines for x in xs]) for xs in columns)
    return bytes(out)


class DrawingScene(Scene):
    blend = False
    min_scale = 0.2

    def __init__(self, drawing: Drawing) -> None:
        self.drawing = drawing
        self.width, self.height = float(drawing.width), float(drawing.height)
        self.sim_hz = float(drawing.fps)
        self._colors: tuple[RGB | None, ...] = (None, *drawing.palette)

    def draw(self, cv: Canvas, tick: int) -> None:
        d = self.drawing
        cells = reduce_frame(d.frames[tick % len(d.frames)], d.width, d.height, cv.width, cv.height)
        for y, row in enumerate(cv.rows):
            for x, c in enumerate(cells[y * cv.width:(y + 1) * cv.width]):
                if c:
                    row[x] = self._colors[c]
