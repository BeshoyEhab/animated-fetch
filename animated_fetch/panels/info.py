from __future__ import annotations

from ..frame import Frame, Size, clip_text, pad_text, text_frame, visible_width
from ..providers.base import InfoProvider
from .base import RenderContext


class InfoPanel:
    """Text from an info provider, fetched once at start (it can take a while)."""

    def __init__(self, provider: InfoProvider, valign: str = "center") -> None:
        self.provider, self.valign = provider, valign
        self.lines: list[str] | None = None
        self._frames: dict[tuple[int, int], Frame] = {}

    def _load(self) -> list[str]:
        if self.lines is None:
            self.lines = self.provider.fetch()
        return self.lines

    def preferred_size(self, available: Size) -> Size:
        lines = self._load()
        return Size(max((visible_width(l) for l in lines), default=0), len(lines))

    def start(self) -> None:
        self._load()

    def stop(self) -> None:
        pass

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        key = (max(0, size.columns), max(0, size.rows))
        frame = self._frames.get(key)
        if frame is None:
            frame = text_frame(self._load(), size.columns, size.rows, self.valign)
            self._frames[key] = frame
        return frame
