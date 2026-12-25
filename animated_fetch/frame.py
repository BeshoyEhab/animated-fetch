"""ANSI-aware text frames used by all panels."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .graphics import Image

_wcwidth: Callable[[str], int] | None
try:  # optional dependency; the fallback below is intentionally small
    from wcwidth import wcwidth as _wcwidth_impl

    _wcwidth = _wcwidth_impl
except ImportError:  # pragma: no cover - depends on the environment
    _wcwidth = None


@dataclass(frozen=True)
class Size:
    columns: int
    rows: int


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    lines: list[str]
    images: tuple[Image, ...] = ()     # pictures whose placeholders are in the lines


_CSI = r"\x1b\[[0-?]*[ -/]*[@-~]"
_OSC = r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
_DCS = r"\x1b[PX^_].*?\x1b\\"
_ESC2 = r"\x1b[@-Z\\-_]"
ANSI_RE = re.compile(rf"(?:{_CSI}|{_OSC}|{_DCS}|{_ESC2})", re.DOTALL)
SGR_RE = re.compile(r"\x1b\[[0-9;:]*m")
RESET = "\x1b[0m"


@lru_cache(maxsize=4096)
def _char_width(char: str) -> int:
    if _wcwidth is not None:
        width = _wcwidth(char)
        return max(0, width)
    if not char or unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def strip_ansi(text: str) -> str:
    """Remove all ANSI/OSC escape sequences."""
    return ANSI_RE.sub("", text)


def strip_sgr(text: str) -> str:
    """Remove all terminal escape sequences from already-rendered output."""
    return strip_ansi(text)


@lru_cache(maxsize=4096)
def visible_width(text: str) -> int:
    """Return the number of terminal cells occupied by *text*."""
    plain = strip_ansi(text)
    return sum(_char_width(char) for char in plain)


def sanitize_text(text: str) -> str:
    """Keep SGR colors, remove cursor/clearing/OSC sequences and CR."""
    out: list[str] = []
    pos = 0
    for match in ANSI_RE.finditer(text):
        out.append(text[pos : match.start()])
        sequence = match.group(0)
        if SGR_RE.fullmatch(sequence):
            out.append(sequence)
        pos = match.end()
    out.append(text[pos:])
    return "".join(out).replace("\r", "").replace("\t", "    ")


def clip_text(text: str, width: int) -> str:
    """Clip *text* to *width* visible cells, preserving SGR colors."""
    if width <= 0:
        return ""
    if visible_width(text) <= width:
        return text

    out: list[str] = []
    used = 0
    limit = width - 1
    pos = 0
    while pos < len(text):
        match = ANSI_RE.match(text, pos)
        if match:
            out.append(match.group(0))
            pos = match.end()
            continue

        char = text[pos]
        char_width = _char_width(char)
        if used + char_width > limit:
            break
        out.append(char)
        used += char_width
        pos += 1

    result = "".join(out) + "…"
    if SGR_RE.search(text):
        result += RESET
    return result


def pad_text(text: str, width: int) -> str:
    """Pad *text* with spaces to *width* visible cells."""
    missing = width - visible_width(text)
    return text + (" " * missing if missing > 0 else "")


def _apply_sgr(state: str, sequence: str) -> str:
    if not SGR_RE.fullmatch(sequence):
        return state
    if sequence in ("\x1b[0m", "\x1b[m"):
        return ""
    return state + sequence


def _wrap_line(line: str, width: int) -> list[str]:
    """Wrap one physical line to *width* cells, reopening SGR styles per line."""
    chars: list[str] = []
    widths: list[int] = []
    events: dict[int, list[str]] = {}
    pos = 0
    while pos < len(line):
        match = ANSI_RE.match(line, pos)
        if match:
            events.setdefault(len(chars), []).append(match.group(0))
            pos = match.end()
            continue
        char = line[pos]
        chars.append(char)
        widths.append(_char_width(char))
        pos += 1

    n = len(chars)
    spans: list[tuple[int, int]] = []
    start = 0
    first_span = True
    while start < n:
        if not first_span:
            while start < n and chars[start] == " ":
                start += 1
        if start >= n:
            break
        w, end, last_space = 0, start, -1
        seen_nonspace = False
        while end < n:
            if end > start and w + widths[end] > width:
                break
            w += widths[end]
            if chars[end] == " ":
                if seen_nonspace:
                    last_space = end
            else:
                seen_nonspace = True
            end += 1
        if end >= n:
            line_end = n
            while line_end > start and chars[line_end - 1] == " ":
                line_end -= 1
            spans.append((start, line_end))
            break
        if last_space > start:
            spans.append((start, last_space))
            start = last_space + 1
        else:
            if end == start:
                end = start + 1
            spans.append((start, end))
            start = end
        first_span = False

    def style_before(upto: int) -> str:
        state = ""
        for index in range(upto):
            for sequence in events.get(index, ()):
                state = _apply_sgr(state, sequence)
        return state

    out: list[str] = []
    for start, end in spans:
        state = style_before(start)
        buf = [state] if state else []
        for index in range(start, end):
            for sequence in events.get(index, ()):
                buf.append(sequence)
                state = _apply_sgr(state, sequence)
            buf.append(chars[index])
        if end == n:
            for sequence in events.get(n, ()):
                buf.append(sequence)
                state = _apply_sgr(state, sequence)
        if state:
            buf.append(RESET)
        out.append("".join(buf))
    return out or [""]


def wrap_text(text: str, width: int) -> list[str]:
    """Soft-wrap *text* to *width* terminal cells, keeping SGR colors intact."""
    width = max(1, width)
    out: list[str] = []
    for line in text.split("\n"):
        if visible_width(line) <= width:
            out.append(line)
        else:
            out.extend(_wrap_line(line, width))
    return out


def blank_frame(width: int, height: int) -> Frame:
    width = max(0, width)
    height = max(0, height)
    return Frame(width, height, [" " * width for _ in range(height)])


def text_frame(
    lines: list[str],
    width: int,
    height: int,
    valign: str = "center",
) -> Frame:
    """Fit *lines* into a rectangular frame, clipping and centering vertically."""
    width = max(0, width)
    height = max(0, height)
    source = list(lines[:height])
    if valign == "top":
        top = 0
    elif valign == "bottom":
        top = max(0, height - len(source))
    elif valign == "center":
        top = max(0, (height - len(source)) // 2)
    else:
        raise ValueError(f"unknown vertical alignment: {valign}")

    rendered = [" " * width for _ in range(height)]
    for index, line in enumerate(source):
        rendered[top + index] = pad_text(clip_text(line, width), width)
    return Frame(width, height, rendered)
