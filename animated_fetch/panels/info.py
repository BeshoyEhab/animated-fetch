from __future__ import annotations

from ..frame import Frame, Size, text_frame, visible_width, wrap_text
from ..providers.base import InfoProvider
from .base import RenderContext


class InfoPanel:
    """Text from an info provider, fetched once at start (it can take a while)."""

    def __init__(self, provider: InfoProvider, valign: str = "auto", wrap: bool = True) -> None:
        # "auto" lines the text up with the art beside it, and centers it when there is none
        self.align_to_art = valign == "auto"
        self.provider, self.valign, self.wrap = provider, "center" if self.align_to_art else valign, wrap
        self.lines: list[str] | None = None
        self._frames: dict[tuple[int, int], Frame] = {}
        self._wrapped: dict[int, list[str]] = {}

    def _load(self) -> list[str]:
        if self.lines is None:
            self.lines = self.provider.fetch()
        return self.lines

    def _wrap_for(self, width: int) -> list[str]:
        width = max(1, width)
        cached = self._wrapped.get(width)
        if cached is None:
            wrapped: list[str] = []
            for line in self._load():
                wrapped.extend(wrap_text(line, width))
            cached = wrapped
            self._wrapped[width] = cached
        return cached

    def preferred_size(self, available: Size) -> Size:
        lines = self._load()
        if self.wrap:
            width = max(1, available.columns)
            wrapped = self._wrap_for(width)
            cols = min(max((visible_width(line) for line in wrapped), default=0), width) if available.columns > 0 else 0
            return Size(cols, len(wrapped))
        return Size(max((visible_width(line) for line in lines), default=0), len(lines))

    def start(self) -> None:
        self._load()

    def stop(self) -> None:
        pass

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        key = (max(0, size.columns), max(0, size.rows))
        frame = self._frames.get(key)
        if frame is None:
            lines = self._wrap_for(size.columns) if self.wrap else self._load()
            frame = text_frame(lines, size.columns, size.rows, self.valign)
            self._frames[key] = frame
        return frame
