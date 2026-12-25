"""Panel and render-context protocols."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..frame import Frame, Size
from ..graphics import Graphics


@dataclass(frozen=True)
class RenderContext:
    tick: int
    elapsed: float
    fps: int
    paused: bool = False
    graphics: Graphics | None = None    # set when panels may draw real images


class Panel(Protocol):
    def preferred_size(self, available: Size) -> Size: ...

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def render(self, size: Size, ctx: RenderContext) -> Frame: ...
