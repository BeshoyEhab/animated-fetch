"""Source-code panel: a file slice rendered as text, optionally syntax-highlighted with rich."""

from __future__ import annotations

import io
import os

from ..frame import Frame, Size, strip_ansi, text_frame, visible_width
from .base import RenderContext


class CodePanel:
    """Show a slice of a source file. Uses `rich` when installed, plain text otherwise."""

    def __init__(self, path: str, language: str | None = None, start_line: int = 1,
                 end_line: int | None = None, refresh: float = 0.0, valign: str = "top") -> None:
        if start_line < 1:
            raise ValueError("start_line must be >= 1")
        if end_line is not None and end_line < start_line:
            raise ValueError("end_line must be >= start_line")
        self.path = os.path.expanduser(path)
        self.language = language
        self.start_line, self.end_line = start_line, end_line
        self.refresh, self.valign = max(0.0, float(refresh)), valign
        self._mtime: int | None = None
        self._exists = False
        self._source: list[str] = []
        self._error: str | None = None
        self._cache: dict[int, list[str]] = {}
        self._frame_cache: dict[tuple[int, int], Frame] = {}
        self._load(force=True)

    def _stat_mtime(self) -> int | None:
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return None

    def _load(self, force: bool = False) -> None:
        mtime = self._stat_mtime()
        exists = mtime is not None
        if not force and exists == self._exists and mtime == self._mtime:
            return
        self._mtime, self._exists = mtime, exists
        self._cache.clear()
        self._frame_cache.clear()
        if not exists:
            self._source = []
            self._error = f"(code file not found: {self.path})"
            return
        try:
            with open(self.path, encoding="utf-8", errors="replace") as fh:
                full = fh.read().splitlines()
        except OSError as exc:
            self._source = []
            self._error = f"(could not read {self.path}: {exc})"
            return
        self._error = None
        start = self.start_line - 1
        end = self.end_line if self.end_line is not None else len(full)
        self._source = full[start:end]

    def _lines(self) -> list[str]:
        return [self._error] if self._error is not None else self._source

    def _maybe_reload(self) -> None:
        if self.refresh <= 0:
            return
        exists = os.path.exists(self.path)
        mtime = self._stat_mtime()
        if exists != self._exists or mtime != self._mtime:
            self._load(force=True)

    def preferred_size(self, available: Size) -> Size:
        lines = self._lines()
        width = max((visible_width(line) for line in lines), default=0)
        return Size(min(available.columns, width), min(available.rows, len(lines)))

    def start(self) -> None:
        self._maybe_reload()

    def stop(self) -> None:
        pass

    def _render_rich(self, lines: list[str], width: int) -> list[str] | None:
        if self._error is not None or width <= 0:
            return None
        try:
            from rich.console import Console
            from rich.syntax import Syntax
        except ImportError:
            return None
        try:
            console = Console(record=True, force_terminal=True, color_system="256",
                              width=width, file=io.StringIO())
            syntax = Syntax("\n".join(lines), self.language or "text", theme="monokai",
                            line_numbers=False, word_wrap=False)
            console.print(syntax, end="")
            return console.export_text(styles=True).splitlines()
        except Exception:
            return None

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        self._maybe_reload()
        key = (max(0, size.columns), max(0, size.rows))
        frame = self._frame_cache.get(key)
        if frame is not None:
            return frame
        lines = self._lines()
        if size.columns not in self._cache:
            highlighted = self._render_rich(lines, size.columns)
            self._cache[size.columns] = highlighted if highlighted is not None else lines
        visible = self._cache[size.columns]
        # missing-file / read errors always stay plain and are never syntax highlighted
        if self._error is not None:
            visible = [self._error]
        frame = text_frame(visible, size.columns, size.rows, self.valign)
        self._frame_cache[key] = frame
        return frame
