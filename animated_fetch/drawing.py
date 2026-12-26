"""Drawing files: frame-by-frame pixel art made with ``--draw``. Data only, never code.

One JSON file per drawing. A row of a frame holds two hex digits per pixel: ``00`` is
transparent, ``01`` is the first palette color, up to ``ff`` for the 255th.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard

from .color import RGB

FORMAT = "animated-fetch-drawing"
SUFFIX = ".drawing.json"
SIZES = (24, 48, 96)
MAX_FRAMES = 200
MAX_FPS = 10            # the app draws 10 frames per second by default; faster drawings would skip some
MAX_COLORS = 255
MAX_BYTES = 8_000_000
NAME = re.compile(r"[a-z][a-z0-9-]*")


class DrawingError(ValueError):
    """The drawing cannot be used; the message says why."""


@dataclass(frozen=True)
class Drawing:
    width: int
    height: int
    fps: int
    palette: tuple[RGB, ...]
    frames: tuple[bytes, ...]       # width * height palette numbers each, row by row; 0 is transparent


def _is_int(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _color(value: Any) -> RGB:
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise DrawingError(f"{value!r} is not a color like #ffa028")
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _frame(rows: Any, number: int, width: int, height: int, colors: int) -> bytes:
    if not isinstance(rows, list) or len(rows) != height:
        raise DrawingError(f"frame {number} needs {height} rows")
    for row in rows:
        if not isinstance(row, str) or len(row) != width * 2 or not re.fullmatch(r"[0-9a-f]+", row):
            raise DrawingError(f"frame {number} has a damaged row")
    cells = bytes.fromhex("".join(rows))
    if max(cells) > colors:
        raise DrawingError(f"frame {number} uses a color that is not in the palette")
    return cells


def parse(data: bytes) -> Drawing:
    """Read and check a drawing; raises :class:`DrawingError` for anything unexpected."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        raise DrawingError("not a drawing file (it is not valid JSON)") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise DrawingError("not a drawing file")
    if not _is_int(doc.get("version")) or doc["version"] != 1:
        raise DrawingError("made by a newer version of animated-fetch")
    width, height, fps = doc.get("width"), doc.get("height"), doc.get("fps")
    if not _is_int(width) or width not in SIZES or not _is_int(height) or height != width:
        raise DrawingError("the grid must be 24x24, 48x48 or 96x96")
    if not _is_int(fps) or not 1 <= fps <= MAX_FPS:
        raise DrawingError(f"the speed must be a whole number from 1 to {MAX_FPS}")
    palette, frames = doc.get("palette"), doc.get("frames")
    if not isinstance(palette, list) or len(palette) > MAX_COLORS:
        raise DrawingError(f"a drawing can have at most {MAX_COLORS} colors")
    if not isinstance(frames, list) or not 1 <= len(frames) <= MAX_FRAMES:
        raise DrawingError(f"a drawing needs 1 to {MAX_FRAMES} frames")
    return Drawing(width, height, fps, tuple(_color(c) for c in palette),
                   tuple(_frame(rows, k + 1, width, height, len(palette)) for k, rows in enumerate(frames)))


def dump(d: Drawing) -> bytes:
    step = d.width * 2
    doc = {
        "format": FORMAT, "version": 1, "width": d.width, "height": d.height, "fps": d.fps,
        "palette": ["#{:02x}{:02x}{:02x}".format(*c) for c in d.palette],
        "frames": [[text[k:k + step] for k in range(0, len(text), step)] for text in (f.hex() for f in d.frames)],
    }
    return json.dumps(doc, separators=(",", ":")).encode()


def load(path: Path) -> Drawing:
    """Read a drawing file. Error messages start with its name."""
    try:
        with path.open("rb") as file:
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise DrawingError("too large to be a drawing")
        return parse(data)
    except OSError as exc:
        raise DrawingError(f"{path.name}: {exc.strerror or exc}") from None
    except DrawingError as exc:
        raise DrawingError(f"{path.name}: {exc}") from None


def save(path: Path, data: bytes) -> None:
    """Check *data* and store it in one move, so a failure never damages the old file."""
    parse(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = path.resolve()           # keep a symlinked drawing a symlink
    fd, temporary = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def drawing_path(name: str) -> Path:
    from .scene import user_scenes_dir
    if not NAME.fullmatch(name):
        raise DrawingError("drawing names use lowercase letters, digits and dashes, e.g. my-cat")
    return user_scenes_dir() / f"{name}{SUFFIX}"


def find_drawings() -> dict[str, Path]:
    """Names and files in the personal scenes folder, without reading the files."""
    from .scene import user_scenes_dir
    names = {path.name.removesuffix(SUFFIX): path for path in sorted(user_scenes_dir().glob(f"*{SUFFIX}"))}
    return {name: path for name, path in names.items() if NAME.fullmatch(name)}
