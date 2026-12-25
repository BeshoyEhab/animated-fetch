"""Live output of a command as a panel.

Commands stream into a tiny in-memory ANSI screen, so both line-oriented tools
(`tail -f`, `fortune` in a loop) and full-screen cursor-addressed programs such as
`cmatrix` render as a stable snapshot of their current screen.
"""

from __future__ import annotations

import codecs
import contextlib
import os
import re
import select
import shlex
import subprocess
import threading
import time

from ..frame import Frame, Size, strip_ansi, text_frame, visible_width
from .base import RenderContext

_CSI_RE = re.compile(r"\x1b\[([0-?]*)([ -/]*)([@-~])")
# what follows ESC to open a control string (window title, clipboard, image data...), and what ends one
_STRING_START = "]Pk_^X"
_STRING_END_RE = re.compile(r"[\x07\x18\x1a\x1b]")
# SGR attributes kept in command output (bold, dim, italic, underline, reverse) and what each reset code clears
_ATTRS = (1, 2, 3, 4, 7)
_ATTR_RESETS = {22: (1, 2), 23: (3,), 24: (4,), 27: (7,)}
_Style = tuple[tuple[int, ...], str | None, str | None]     # (attributes, foreground, background)
_DEFAULT_STYLE: _Style = ((), None, None)


def _sgr_number(param: str) -> int:
    """One SGR parameter as a number; -1 for unsupported colon forms (4:3 is a fancy underline)."""
    head, colon, sub = param.partition(":")
    if colon:
        return (24 if sub == "0" else 4) if head == "4" else -1
    return int(param) if param.isdigit() else 0


class _Screen:
    """Minimal ANSI screen: printable text, cursor positioning and basic SGR colors."""

    def __init__(self, rows: int, cols: int) -> None:
        self.rows, self.cols = max(1, rows), max(1, cols)
        self.grid = [self._blank_row() for _ in range(self.rows)]
        self.row = self.col = 0
        self.style: _Style = _DEFAULT_STYLE
        self.fullscreen = False
        self._pending = ""
        self._in_string = False

    def reset(self) -> None:
        """Start a new command: clear, and forget any color or unfinished sequence the last one left behind."""
        self.clear()
        self.style = _DEFAULT_STYLE
        self._pending, self._in_string = "", False

    def _blank_row(self) -> list[tuple[str, tuple]]:
        return [(" ", _DEFAULT_STYLE)] * self.cols

    def clear(self) -> None:
        self.grid = [self._blank_row() for _ in range(self.rows)]
        self.row = self.col = 0

    def has_content(self) -> bool:
        return any(char != " " for row in self.grid for char, _ in row)

    def _scroll(self) -> None:
        self.grid.pop(0)
        self.grid.append(self._blank_row())

    def _newline(self) -> None:
        self.row += 1
        self.col = 0
        if self.row >= self.rows:
            self.row = self.rows - 1
            self._scroll()

    def _sgr(self, params: str) -> None:
        attrs, fg, bg = self.style
        nums = [_sgr_number(p) for p in params.split(";")] if params else [0]
        k = 0
        while k < len(nums):
            p = nums[k]
            if p == 0:
                attrs, fg, bg = _DEFAULT_STYLE
            elif p in _ATTRS:
                attrs = tuple(sorted({*attrs, p}))
            elif p in _ATTR_RESETS:
                attrs = tuple(a for a in attrs if a not in _ATTR_RESETS[p])
            elif 30 <= p <= 37 or 90 <= p <= 97:
                fg = str(p)
            elif p == 39:
                fg = None
            elif 40 <= p <= 47 or 100 <= p <= 107:
                bg = str(p)
            elif p == 49:
                bg = None
            elif p in (38, 48) and k + 1 < len(nums):
                target_fg = p == 38
                if nums[k + 1] == 5 and k + 2 < len(nums):
                    code = f"{p};5;{nums[k + 2]}"
                    if target_fg:
                        fg = code
                    else:
                        bg = code
                    k += 2
                elif nums[k + 1] == 2 and k + 4 < len(nums):
                    code = f"{p};2;{nums[k + 2]};{nums[k + 3]};{nums[k + 4]}"
                    if target_fg:
                        fg = code
                    else:
                        bg = code
                    k += 4
            k += 1
        self.style = (attrs, fg, bg)

    def _csi(self, params: str, final: str) -> None:
        private = params[:1] in ("<", "=", ">", "?")
        nums = [int(p) if p.isdigit() else 0 for p in params.lstrip("?").split(";")] if params.lstrip("?") else []
        first = nums[0] if nums and nums[0] else 1
        second = nums[1] if len(nums) > 1 and nums[1] else 1
        if final in ("h", "l") and params.lstrip("?") == "1049":
            self.fullscreen = True
        if final in ("H", "f"):
            self.row = max(0, min(self.rows - 1, first - 1))
            self.col = max(0, min(self.cols - 1, second - 1))
        elif final == "d":
            self.row = max(0, min(self.rows - 1, first - 1))
            if self.col >= self.cols:      # a cursor move cancels pending wrap
                self.col = self.cols - 1
        elif final == "G":
            self.col = max(0, min(self.cols - 1, first - 1))
        elif final == "A":
            self.row = max(0, self.row - first)
        elif final == "B":
            self.row = min(self.rows - 1, self.row + first)
        elif final == "C":
            self.col = min(self.cols - 1, self.col + first)
        elif final == "D":
            self.col = max(0, self.col - first)
        elif final == "J":
            mode = nums[0] if nums else 0
            if mode == 2 or mode == 3:
                self.clear()
                self.fullscreen = True
            elif mode == 0:
                for x in range(max(0, self.col), self.cols):
                    if 0 <= self.row < self.rows:
                        self.grid[self.row][x] = (" ", _DEFAULT_STYLE)
                for y in range(self.row + 1, self.rows):
                    self.grid[y] = self._blank_row()
        elif final == "K":
            mode = nums[0] if nums else 0
            if 0 <= self.row < self.rows:
                if mode == 0:
                    span = range(max(0, self.col), self.cols)
                elif mode == 1:
                    span = range(0, min(self.cols, self.col + 1))
                else:
                    span = range(self.cols)
                for x in span:
                    self.grid[self.row][x] = (" ", _DEFAULT_STYLE)
        elif final == "m" and not private:
            self._sgr(params)
        self.row = max(0, min(self.rows - 1, self.row))
        # col == cols is a valid terminal pending-wrap position after writing the last cell
        self.col = max(0, min(self.cols, self.col))

    def feed(self, text: str) -> None:
        data = self._pending + text
        self._pending = ""
        i, n = 0, len(data)
        while i < n:
            if self._in_string:
                end = _STRING_END_RE.search(data, i)
                if end is None:
                    return
                self._in_string = False
                # ESC is left in place: it starts either the closing ESC \\ or the next sequence
                i = end.start() if end.group() == "\x1b" else end.end()
                continue
            ch = data[i]
            if ch == "\x1b":
                if i + 1 >= n:
                    self._pending = data[i:]
                    return
                if data[i + 1] == "[":
                    m = _CSI_RE.match(data, i)
                    if m is None:
                        self._pending = data[i:]
                        return
                    if not m.group(2):     # sequences with intermediate bytes (cursor shape...) are ignored
                        self._csi(m.group(1), m.group(3))
                    i = m.end()
                    continue
                if data[i + 1] in "()":
                    if i + 2 >= n:
                        self._pending = data[i:]
                        return
                    i += 3
                    continue
                self._in_string = data[i + 1] in _STRING_START
                i += 2
                continue
            if ch == "\n":
                self._newline()
            elif ch == "\r":
                self.col = 0
            elif ch == "\b":
                self.col = max(0, self.col - 1)
            elif ch == "\t":
                self.col = min(self.cols - 1, (self.col // 8 + 1) * 8)
            elif ch >= " ":
                if self.col >= self.cols:      # terminal pending-wrap: wrap only on the next char
                    self._newline()
                if 0 <= self.row < self.rows and 0 <= self.col < self.cols:
                    self.grid[self.row][self.col] = (ch, self.style)
                self.col += 1
            i += 1

    @staticmethod
    def _prefix(style: tuple) -> str:
        attrs, fg, bg = style
        parts = ["0", *map(str, attrs)]
        if fg:
            parts.append(fg)
        if bg:
            parts.append(bg)
        return "\x1b[" + ";".join(parts) + "m"

    def lines(self) -> list[str]:
        out: list[str] = []
        for row in self.grid:
            cells = list(row)
            while cells and cells[-1] == (" ", _DEFAULT_STYLE):
                cells.pop()
            parts: list[str] = []
            current = _DEFAULT_STYLE
            for char, style in cells:
                if style != current:
                    parts.append(self._prefix(style))
                    current = style
                parts.append(char)
            if current != _DEFAULT_STYLE:
                parts.append("\x1b[0m")
            out.append("".join(parts))
        return out


class CommandPanel:
    """Live output of a command, streamed in a background thread (never blocks drawing)."""

    def __init__(self, argv: list[str] | str, interval: float = 2.0, timeout: float = 5.0,
                 valign: str = "top") -> None:
        try:
            self.argv = shlex.split(argv) if isinstance(argv, str) else list(argv)
        except ValueError as exc:       # unbalanced quotes
            raise ValueError(f"command {argv!r}: {exc}") from None
        self.interval, self.timeout, self.valign = interval, timeout, valign
        # cmatrix (and its clones) leaves the terminal's last column unused for
        # wrap safety; ask it for one extra column so our screen is filled edge to edge
        self._cols_bias = 1 if self.argv and os.path.basename(self.argv[0]) == "cmatrix" else 0
        self._lock = threading.Lock()
        self._screen = _Screen(24, 80)
        self._stop = threading.Event()
        self._restart = threading.Event()
        self._painted = threading.Event()
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen | None = None

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < end and not self._stop.is_set() and not self._restart.is_set():
            self._stop.wait(min(0.05, max(0.0, end - time.monotonic())))

    def _run(self) -> None:
        while not self._stop.is_set():
            if self._restart.is_set():
                self._restart.clear()
            with self._lock:
                screen = self._screen
                rows, cols = screen.rows, screen.cols
                screen.reset()
            env = dict(os.environ)
            env.setdefault("TERM", "xterm")
            env["COLUMNS"], env["LINES"] = str(cols + self._cols_bias), str(rows)
            try:
                proc = subprocess.Popen(
                    self.argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    env=env, bufsize=0,
                )
            except Exception as exc:
                with self._lock:
                    screen.feed(f"(command failed: {type(exc).__name__})\n")
                self._painted.set()
                self._sleep(self.interval)
                continue
            self._proc = proc
            if proc.stdout is None:
                raise RuntimeError("command stdout was not captured")
            fd = proc.stdout.fileno()
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            started = time.monotonic()
            while not self._stop.is_set() and not self._restart.is_set():
                if self.timeout and time.monotonic() - started > self.timeout:
                    proc.kill()
                    break
                try:
                    ready, _, _ = select.select([fd], [], [], 0.05)
                except (OSError, ValueError):
                    break
                if not ready:
                    continue
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                text = decoder.decode(chunk)
                if not text:
                    continue
                with self._lock:
                    screen.feed(text)
                    if screen.has_content():
                        self._painted.set()
            if proc.poll() is None:
                proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=1)
            if proc.stdout is not None:
                with contextlib.suppress(Exception):
                    proc.stdout.close()
            self._proc = None
            if self._stop.is_set():
                break
            if self._restart.is_set():
                continue
            self._sleep(self.interval)

    def _wait_for_content(self, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self._stop.is_set():
            with self._lock:
                screen = self._screen
                fullscreen = screen.fullscreen
                rows = screen.rows
                lines = screen.lines() if fullscreen else []
            if fullscreen:
                painted = sum(1 for line in lines if strip_ansi(line).strip())
                if painted >= max(2, rows // 2):
                    return
            elif self._painted.is_set():
                return
            self._stop.wait(0.02)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            self._wait_for_content(0.4)  # wait for a fast command's first snapshot

    def stop(self) -> None:
        self._stop.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _set_size(self, rows: int, cols: int) -> bool:
        rows, cols = max(1, rows), max(1, cols)
        with self._lock:
            if (self._screen.rows, self._screen.cols) == (rows, cols):
                return False
            self._screen = _Screen(rows, cols)
        self._painted.clear()
        self._restart.set()
        proc = self._proc
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()
        return True

    def preferred_size(self, available: Size) -> Size:
        self.start()
        with self._lock:
            screen = self._screen
            fullscreen = screen.fullscreen
            screen_rows, screen_cols = screen.rows, screen.cols
            lines = screen.lines()
        if fullscreen:
            return Size(min(available.columns, screen_cols), min(available.rows, screen_rows))
        plain = [strip_ansi(line) for line in lines]
        content_rows = [i for i, line in enumerate(plain) if line.strip()]
        if not content_rows:
            return Size(min(available.columns, 80), min(available.rows, 24))
        height = content_rows[-1] + 1
        width = max(visible_width(lines[i]) for i in content_rows)
        return Size(min(available.columns, max(1, width)), min(available.rows, height))

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        self.start()
        if self._set_size(size.rows, size.columns):
            self._wait_for_content(0.5)
        with self._lock:
            lines = self._screen.lines()
        return text_frame(lines, size.columns, size.rows, self.valign)
