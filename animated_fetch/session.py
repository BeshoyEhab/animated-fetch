"""Terminal lifecycle and in-place drawing."""

from __future__ import annotations

import contextlib
import os
import select
import signal
import sys
from collections.abc import Sequence
from typing import Any, TextIO

from .frame import strip_ansi
from .graphics import Image, delete, edit, transmit

HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
CLEAR_SCREEN = "\x1b[2J\x1b[H"


def _frame_buffer(lines: list[str], height: int) -> str:
    """Build one redraw buffer that returns to the top of the reserved block."""
    if height <= 0:
        return ""
    rows = [lines[index] if index < len(lines) else "" for index in range(height)]
    body = "".join(f"{line}\x1b[K\n" for line in rows)
    return f"\x1b[{height}A\r{body}"


class TerminalSession:
    """Own cursor visibility, cbreak mode, drawing, and restoration."""

    def __init__(
        self,
        input_stream: TextIO | None = None,
        output_stream: TextIO | None = None,
        keep_input: bool = False,
    ) -> None:
        self.keep_input = keep_input    # leave everything typed in the queue for the shell
        self.input = input_stream or sys.stdin
        self.output = output_stream or sys.stdout
        self.interactive = bool(
            getattr(self.input, "isatty", lambda: False)()
            and getattr(self.output, "isatty", lambda: False)()
        )
        self.fd = self.input.fileno() if self.interactive else None
        self._old_term: list[Any] | None = None
        self._active = False
        self._old_handlers: dict[int, Any] = {}
        self._last_lines: list[str] | None = None
        self._last_height = 0
        self._images: dict[int, Image] = {}     # what the terminal holds now, by id
        self._sending = False       # True while an image may be only partly written

    def __enter__(self) -> TerminalSession:
        if self.interactive and self.fd is not None:
            import termios
            import tty

            self._old_term = termios.tcgetattr(self.fd)
            # the default (TCSAFLUSH) would throw away keys typed before we started
            tty.setcbreak(self.fd, termios.TCSADRAIN if self.keep_input else termios.TCSAFLUSH)
            self._active = True
            self.output.write(HIDE_CURSOR)
            self.output.flush()
            self._install_signal_handlers()
        return self

    def _install_signal_handlers(self) -> None:
        """Restore the terminal when killed with SIGTERM/SIGHUP (e.g. closed shell)."""
        def handle(signum, frame):
            self._restore_terminal()
            raise SystemExit(128 + signum)

        for name in ("SIGTERM", "SIGHUP"):
            signum = getattr(signal, name, None)
            if signum is None:
                continue
            try:
                self._old_handlers[signum] = signal.getsignal(signum)
                signal.signal(signum, handle)
            except (ValueError, OSError):  # not on the main thread
                pass

    def _restore_terminal(self) -> None:
        if not self._active:
            return
        self._active = False
        if self.interactive:
            if self._old_term is not None and self.fd is not None:
                import termios

                termios.tcsetattr(self.fd, termios.TCSADRAIN, self._old_term)
                # discard leftover escape/type-ahead bytes so they never hit the shell
                if not self.keep_input:
                    with contextlib.suppress(termios.error):
                        termios.tcflush(self.fd, termios.TCIFLUSH)
            # if we were stopped halfway through an image, ESC \ ends it so the terminal shows text again
            self.output.write(("\x1b\\" if self._sending else "") + SHOW_CURSOR)
            self.output.flush()

    def __exit__(self, exc_type, exc, tb) -> None:
        self._restore_terminal()
        for signum, old in self._old_handlers.items():
            with contextlib.suppress(ValueError, OSError):
                signal.signal(signum, old)
        self._old_handlers.clear()

    def reserve(self, height: int) -> None:
        self._last_lines = None
        self._last_height = 0
        if not self.interactive:
            return
        self.output.write("\n" * max(0, height))
        self.output.flush()

    def cell_size(self) -> tuple[int, int]:
        """Width and height of one text cell in pixels. Asks the system, so no input is read."""
        if self.fd is not None:
            import fcntl
            import struct
            import termios

            with contextlib.suppress(OSError):
                data = fcntl.ioctl(self.fd, termios.TIOCGWINSZ, bytes(8))
                rows, columns, width, height = struct.unpack("HHHH", data)
                if rows and columns and width >= columns and height >= rows:
                    return width // columns, height // rows
        return 10, 20

    def _image_updates(self, images: Sequence[Image]) -> tuple[str, str]:
        """Commands to send before the text (new pixels) and after it (images no longer shown)."""
        before = []
        for image in images:
            old = self._images.get(image.id)
            if old is None:
                before.append(transmit(image))
            elif old.data != image.data:
                before.append(edit(image))
        current = {image.id: image for image in images}
        after = [delete(image_id) for image_id in self._images if image_id not in current]
        self._images = current
        return "".join(before), "".join(after)

    def _write(self, text: str) -> None:
        if not text:
            return
        self._sending = "\x1b_G" in text
        self.output.write(text)
        self.output.flush()
        self._sending = False

    def _drop_images(self) -> str:
        return self._image_updates(())[1]

    def draw(self, lines: list[str], height: int, images: Sequence[Image] = ()) -> None:
        if not self.interactive:
            clean = [strip_ansi(line) for line in lines[: max(0, height)]]
            if clean:
                self.output.write("\n".join(clean) + "\n")
                self.output.flush()
            return
        before, after = self._image_updates(images)
        rows = [lines[i] if i < len(lines) else "" for i in range(height)]
        prev = self._last_lines
        if prev is None or self._last_height != height:
            buf = _frame_buffer(lines, height)
        else:
            changed = [i for i in range(height) if rows[i] != prev[i]]
            if not changed:
                self._write(before + after)
                return
            if len(changed) * 2 > height:
                buf = _frame_buffer(lines, height)
            else:
                parts = [f"\x1b[{height}A"]
                cur = 0
                for i in changed:
                    if i != cur:
                        parts.append(f"\x1b[{i - cur}B")
                    parts.append("\r")
                    parts.append(rows[i])
                    parts.append("\x1b[K")
                    cur = i
                if height - cur:
                    parts.append(f"\x1b[{height - cur}B")
                parts.append("\r")
                buf = "".join(parts)
        self._last_lines, self._last_height = rows, height
        self._write(before + buf + after)

    def clear(self, height: int) -> None:
        self._last_lines = None
        self._last_height = 0
        if not self.interactive:
            return
        self.output.write(self._drop_images() + CLEAR_SCREEN + "\n" * max(0, height))
        self.output.flush()

    def resize(self, height: int) -> None:
        """Redraw after a terminal resize without clearing the whole screen."""
        old = self._last_height
        self._last_lines = None
        self._last_height = 0
        if not self.interactive:
            return
        self.output.write(self._drop_images())
        if old > 0:
            # step back to the top of the old block and clear only from there down
            self.output.write(f"\x1b[{old}A\r\x1b[J")
        self.output.write("\n" * max(0, height))
        self.output.flush()

    def input_waiting(self, timeout: float) -> bool:
        """Wait up to *timeout* for input without reading it, so the shell still gets it."""
        if not self.interactive or self.fd is None:
            return False
        return bool(select.select([self.fd], [], [], max(0.0, timeout))[0])

    def read_key(self, timeout: float) -> str | None:
        """Wait up to *timeout* for one keypress; return it, or None on timeout."""
        if not self.interactive or self.fd is None:
            return None
        ready, _, _ = select.select([self.fd], [], [], max(0.0, timeout))
        if not ready:
            return None
        data = os.read(self.fd, 1)       # one byte; EOF -> "" (the app treats it as quit)
        if not data:
            return ""
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return ""

    def wait_key(self, timeout: float) -> bool:
        """Return True if a key is available (or when not interactive)."""
        if not self.interactive or self.fd is None:
            return True
        return self.read_key(timeout) is not None
