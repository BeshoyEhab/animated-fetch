"""Real images in terminals with the Kitty graphics protocol, attached to ordinary text cells.

Nothing here talks to the terminal: panels build images, and TerminalSession sends the commands.
An image shows wherever the text contains its placeholder characters, colored with the image id.
https://sw.kovidgoyal.net/kitty/graphics-protocol/#unicode-placeholders
"""

from __future__ import annotations

import base64
import random
import re
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property

from .canvas import render_halfblocks_rgb, render_halfblocks_rgba
from .color import Pixel
from .frame import clip_text

MAX_DETAIL, MIN_DETAIL = 4, 2       # image pixels per terminal column
CHUNK = 4096
PLACEHOLDER = "\U0010EEEE"
# Kitty's rowcolumn-diacritics.txt: the n-th combining character stands for row or column n
_DIACRITIC_RUNS = (
    "305 30d-30e 310 312 33d-33f 346 34a-34c 350-352 357 35b 363-36f 483-487 592-595 597-599 59c-5a1 5a8-5a9 "
    "5ab-5ac 5af 5c4 610-617 657-65b 65d-65e 6d6-6dc 6df-6e2 6e4 6e7-6e8 6eb-6ec 730 732-733 735-736 73a 73d "
    "73f-741 743 745 747 749-74a 7eb-7f1 7f3 816-819 81b-823 825-827 829-82d 951 953-954 f82-f83 f86-f87 "
    "135d-135f 17dd 193a 1a17 1a75-1a7c 1b6b 1b6d-1b73 1cd0-1cd2 1cda-1cdb 1ce0 1dc0-1dc1 1dc3-1dc9 1dcb-1dcc "
    "1dd1-1de6 1dfe 20d0-20d1 20d4-20d7 20db-20dc 20e1 20e7 20e9 20f0 2cef-2cf1 2de0-2dff a66f a67c-a67d "
    "a6f0-a6f1 a8e0-a8f1 aab0 aab2-aab3 aab7-aab8 aabe-aabf aac1 fe20-fe26 10a0f 10a38 1d185-1d189 "
    "1d1aa-1d1ad 1d242-1d244 "
)


def _expand(runs: str) -> str:
    out = []
    for run in runs.split():
        first, _, last = run.partition("-")
        out += [chr(code) for code in range(int(first, 16), int(last or first, 16) + 1)]
    return "".join(out)


DIACRITICS = _expand(_DIACRITIC_RUNS)
_PLACED_RE = re.compile(
    rf"\x1b\[38;2;(\d+);(\d+);(\d+)m{PLACEHOLDER}([{DIACRITICS}])[{DIACRITICS}]({PLACEHOLDER}*)(?:\x1b\[39m)?")


@dataclass(frozen=True)
class Graphics:
    """What a panel needs to know to draw an image instead of blocks."""

    detail: int = MAX_DETAIL
    cell_width: int = 10
    cell_height: int = 20

    def pixels(self, columns: int, rows: int) -> tuple[int, int]:
        """Pixel size for a box of cells, in the box's own shape so the terminal adds no margins."""
        per_column = max(1, min(self.detail, self.cell_width))
        return columns * per_column, max(2, round(rows * per_column * self.cell_height / self.cell_width))


@dataclass(frozen=True)
class Image:
    id: int
    columns: int
    rows: int
    width: int
    height: int
    data: bytes             # packed RGBA, or RGB with channels=3
    channels: int = 4

    def lines(self) -> list[str]:
        """The text that shows this image: later cells of a row continue from the first one."""
        color = f"\x1b[38;2;{self.id >> 16};{self.id >> 8 & 255};{self.id & 255}m"
        rest = PLACEHOLDER * (self.columns - 1)
        return [f"{color}{PLACEHOLDER}{DIACRITICS[row]}{DIACRITICS[0]}{rest}\x1b[39m" for row in range(self.rows)]

    @cached_property
    def _block_pixels(self) -> bytes:
        n, columns, rows = self.channels, self.columns, self.rows * 2
        xs = [(2 * x + 1) * self.width // (2 * columns) * n for x in range(columns)]
        out = bytearray()
        for y in range(rows):
            start = (2 * y + 1) * self.height // (2 * rows) * self.width * n
            for x in xs:
                out += self.data[start + x:start + x + n]
        return bytes(out)

    def blocks(self, mode: str = "truecolor") -> list[str]:
        """The same picture as half-block text, for files that must open in any terminal."""
        if self.channels == 3:
            return render_halfblocks_rgb(self._block_pixels, self.columns, self.rows * 2, mode)
        return render_halfblocks_rgba(self._block_pixels, self.columns, self.rows * 2, mode, shades=True)


class ImageSlot:
    """One panel's place on screen: keeps its image id until the size changes."""

    def __init__(self) -> None:
        self._shape: tuple[int, ...] | None = None
        self._id = 0

    def image(self, columns: int, rows: int, width: int, height: int, data: bytes, channels: int = 4) -> Image:
        shape = (columns, rows, width, height, channels)
        if shape != self._shape:
            # random, so a new run cannot change a picture an earlier run left in the scrollback;
            # SystemRandom, so scenes that seed the shared generator cannot repeat an id
            self._shape, self._id = shape, random.SystemRandom().randrange(0x10000, 0x1000000)
        return Image(self._id, *shape[:4], data, channels)


def decide(setting: str, color: str, no_color: bool, env: Mapping[str, str]) -> tuple[bool, str]:
    """Should images be used, and why. Never asks the terminal: --greet must not read input."""
    if setting == "off":
        return False, "turned off; --images auto turns them on in Kitty"
    if no_color:
        return False, "colors are off"
    if color == "256":
        return False, "color is set to 256"
    if setting == "kitty":
        return True, "turned on"
    if env.get("TMUX") or env.get("STY"):
        return False, "inside tmux or screen"
    if env.get("TERM") == "xterm-kitty":
        return True, "Kitty detected"
    return False, "this terminal is not Kitty"


def _send(keys: str, image: Image, more_keys: str = "") -> str:
    payload = base64.b64encode(zlib.compress(image.data, 1)).decode("ascii")
    keys = f"{keys},i={image.id},f={image.channels * 8},o=z,s={image.width},v={image.height}"
    out = []
    for start in range(0, len(payload), CHUNK):
        more = int(start + CHUNK < len(payload))
        head = f"{keys}," if start == 0 else more_keys
        out.append(f"\x1b_G{head}q=2,m={more};{payload[start:start + CHUNK]}\x1b\\")
    return "".join(out)


def transmit(image: Image) -> str:
    """Send a new image. It appears where its placeholder text is."""
    return _send(f"a=T,U=1,c={image.columns},r={image.rows}", image)


def edit(image: Image) -> str:
    """Show the next frame. Unlike sending the image again, this does not flicker."""
    return _send("a=f,r=1,X=1", image, "a=f,")


def delete(image_id: int) -> str:
    return f"\x1b_Ga=d,d=I,i={image_id},q=2\x1b\\"


def pack_rgba(rows: Sequence[Sequence[Pixel | None]]) -> bytes:
    """Canvas rows -> RGBA bytes; None is transparent."""
    seen: dict[Pixel | None, bytes] = {None: b"\0\0\0\0"}
    out = []
    for row in rows:
        for color in row:
            packed = seen.get(color)
            if packed is None and color is not None:
                packed = seen[color] = bytes(color if len(color) == 4 else (*color, 255))
            out.append(packed or b"")
    return b"".join(out)


def to_blocks(lines: list[str], images: Sequence[Image], mode: str = "truecolor") -> list[str]:
    """Replace placeholders in finished lines with half blocks."""
    known = {image.id: image for image in images}
    rendered: dict[int, list[str]] = {}

    def replace(match: re.Match[str]) -> str:
        image_id = int(match[1]) << 16 | int(match[2]) << 8 | int(match[3])
        image = known.get(image_id)
        columns = 1 + len(match[5])
        if image is None:
            return " " * columns
        if image_id not in rendered:
            rendered[image_id] = image.blocks(mode)
        line = rendered[image_id][DIACRITICS.index(match[4])]
        return line if columns >= image.columns else clip_text(line, columns)

    return [_PLACED_RE.sub(replace, line) for line in lines] if images else lines
