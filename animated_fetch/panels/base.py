"""Panel and render-context protocols."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..frame import Frame, Size


@dataclass(frozen=True)
class RenderContext:
    tick: int
    elapsed: float
    fps: int
    paused: bool = False


class Panel(Protocol):
    def preferred_size(self, available: Size) -> Size: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def render(self, size: Size, ctx: RenderContext) -> Frame: ...
