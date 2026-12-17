from __future__ import annotations

import subprocess
import threading

from ..frame import Frame, Size, sanitize_text, text_frame, visible_width
from .base import RenderContext


class CommandPanel:
    """Live output of a command, refreshed in a background thread (never blocks drawing)."""

    def __init__(self, argv: list[str] | str, interval: float = 2.0, timeout: float = 5.0,
                 valign: str = "top") -> None:
        self.argv = argv.split() if isinstance(argv, str) else list(argv)
        self.interval, self.timeout, self.valign = interval, timeout, valign
        self.lines: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                out = subprocess.run(self.argv, capture_output=True, text=True, timeout=self.timeout).stdout
                self.lines = [sanitize_text(l).rstrip() for l in out.splitlines()]
            except Exception as exc:
                self.lines = [f"(command failed: {type(exc).__name__})"]
            self._stop.wait(self.interval)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            self._thread.join(0.3)  # usually enough for fast commands, so frame 1 is not empty

    def stop(self) -> None:
        self._stop.set()

    def preferred_size(self, available: Size) -> Size:
        self.start()
        return Size(min(available.columns, max((visible_width(l) for l in self.lines), default=0)),
                    min(available.rows, len(self.lines)))

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        self.start()
        return text_frame(self.lines, size.columns, size.rows, self.valign)
