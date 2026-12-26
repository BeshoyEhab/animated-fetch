"""Plays a drawing made with ``--draw``."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence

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


def count_uses(frames: Iterable[bytes]) -> list[int]:
    """How many cells use each palette number."""
    counts = Counter(b"".join(frames))
    return [counts[c] for c in range(256)]


def reduce_frame(frame: bytes, w: int, h: int, pw: int, ph: int, uses: Sequence[int] | None = None) -> bytes:
    """Resize palette numbers. Shrinking keeps the rarest color, so thin lines stay visible.

    *uses* says how common each color is; pass the counts of the whole drawing, or colors flicker between frames.
    ``draw/web/model.js`` has the same rule for the preview; ``tests/reduce_cases.json`` checks both.
    """
    if (w, h) == (pw, ph):
        return frame
    columns, rows = _cells(w, pw), _cells(h, ph)
    if pw >= w and ph >= h:             # enlarging: every pixel shows one cell
        firsts = [xs[0] for xs in columns]
        wide = [bytes([frame[y * w + x] for x in firsts]) for y in range(h)]
        return b"".join(wide[ys[0]] for ys in rows)
    counts = count_uses([frame]) if uses is None else uses
    order = bytes([*sorted(range(1, len(counts)), key=lambda c: (counts[c], c)), 0])      # rarest first, 0 last
    rank = bytearray(256)
    for position, c in enumerate(order):
        rank[c] = position
    ranked, out = frame.translate(rank), bytearray()
    for ys in rows:
        lines = [ranked[y * w:(y + 1) * w] for y in ys]
        best = lines[0] if len(lines) == 1 else bytes(map(min, *lines))
        out += bytes(order[min(best[xs.start:xs.stop])] for xs in columns)
    return bytes(out)


class DrawingScene(Scene):
    blend = False
    whole_zoom = True
    min_scale = 0.2

    def __init__(self, drawing: Drawing) -> None:
        self.drawing = drawing
        self.width, self.height = float(drawing.width), float(drawing.height)
        self.sim_hz = float(drawing.fps)
        self._colors: tuple[RGB | None, ...] = (None, *drawing.palette)
        self._uses = count_uses(drawing.frames)

    def draw(self, cv: Canvas, tick: int) -> None:
        d = self.drawing
        cells = reduce_frame(d.frames[tick % len(d.frames)], d.width, d.height, cv.width, cv.height, self._uses)
        for y, row in enumerate(cv.rows):
            for x, c in enumerate(cells[y * cv.width:(y + 1) * cv.width]):
                if c:
                    row[x] = self._colors[c]
