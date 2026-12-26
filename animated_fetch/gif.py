"""Writes a drawing as an animated GIF without needing Pillow."""

from __future__ import annotations

import struct

from .drawing import Drawing

TARGET_SIZE = 384       # pixels; every grid size divides it
CLEAR, END = 256, 257


def _lzw(cells: bytes) -> bytes:
    """GIF's compression, for 8-bit pixels."""
    out = bytearray()
    table: dict[int, int] = {}      # (code of the start << 8 | next pixel) -> code
    width, free = 9, END + 1
    buffer, bits = CLEAR, width
    prefix = cells[0]
    for c in cells[1:]:
        key = prefix << 8 | c
        code = table.get(key)
        if code is not None:
            prefix = code
            continue
        buffer |= prefix << bits
        bits += width
        if free < 4096:
            table[key] = free
            if free == 1 << width:
                width += 1
            free += 1
        else:
            buffer |= CLEAR << bits
            bits += width
            table.clear()
            width, free = 9, END + 1
        prefix = c
        if bits >= 32:
            whole = bits // 8
            out += (buffer & ((1 << whole * 8) - 1)).to_bytes(whole, "little")
            buffer >>= whole * 8
            bits -= whole * 8
    buffer |= prefix << bits
    bits += width
    if free == 1 << width and width < 12:       # the reader widens its codes after the last pixel too
        width += 1
    buffer |= END << bits
    bits += width
    return bytes(out + buffer.to_bytes((bits + 7) // 8, "little"))


def _enlarge(cells: bytes, width: int, zoom: int) -> bytes:
    if zoom == 1:
        return cells
    wide = b"".join(bytes((c,)) * zoom for c in cells)
    step = width * zoom
    return b"".join(wide[k:k + step] * zoom for k in range(0, len(wide), step))


def encode(d: Drawing, zoom: int | None = None) -> bytes:
    """The drawing as a looping GIF with a transparent background, about 384 pixels wide."""
    zoom = zoom or TARGET_SIZE // d.width
    width, height = d.width * zoom, d.height * zoom
    colors = b"\0\0\0" + b"".join(bytes(c) for c in d.palette)      # number 0 is transparent
    parts = [b"GIF89a", struct.pack("<HHBBB", width, height, 0xF7, 0, 0), colors.ljust(768, b"\0"),
             b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"]          # repeat forever
    # clear each frame before the next (disposal 2), or moving parts leave trails
    before = b"\x21\xf9\x04\x09" + struct.pack("<H", round(100 / d.fps)) + b"\0\0"
    before += b"\x2c" + struct.pack("<HHHHB", 0, 0, width, height, 0) + b"\x08"
    done: dict[bytes, bytes] = {}
    for frame in d.frames:
        if frame not in done:
            data = _lzw(_enlarge(frame, d.width, zoom))
            blocks = (data[k:k + 255] for k in range(0, len(data), 255))
            done[frame] = b"".join(bytes((len(b),)) + b for b in blocks) + b"\0"
        parts += [before, done[frame]]
    return b"".join([*parts, b"\x3b"])
