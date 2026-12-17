"""The frame loop. Only this module and TerminalSession ever write to the terminal."""

from __future__ import annotations

import shutil
import sys
import time
from dataclasses import dataclass

from .frame import Frame, Size, pad_text, strip_ansi
from .layout import LayoutNode, Leaf, Rect, Split, allocate_layout, parse_layout, preferred_layout_size
from .panels.base import Panel, RenderContext
from .session import TerminalSession

MIN_INFO = 36  # on a narrow window cut long info lines instead of hiding the art


@dataclass
class Plan:
    height: int
    rects: dict[str, Rect]


class App:
    def __init__(self, panels: dict[str, Panel], layout: dict | None = None, gap: int = 3, fps: int = 10,
                 once: bool = False, debug: bool = False, errors: list[str] | None = None,
                 no_color: bool = False) -> None:
        self.panels, self.gap, self.fps, self.once, self.debug = panels, gap, max(1, fps), once, debug
        self.no_color = no_color
        self.errors = errors if errors is not None else []
        self.tree: LayoutNode | None = parse_layout(layout) if layout else None
        if self.tree is None and not {"art", "info"} <= set(panels):
            raise ValueError("without a [layout], define panels named 'art' and 'info'")
        if self.tree is not None:
            missing = sorted(set(_layout_panels(self.tree)) - set(panels))
            if missing:
                raise ValueError(f"layout references unknown panel(s): {', '.join(missing)}")

    # ---- planning ----
    def plan(self, size: Size) -> Plan:
        cols, rows = max(1, size.columns - 1), max(1, size.rows - 1)  # leave room for the prompt
        if self.tree is not None:
            pref = preferred_layout_size(self.tree, Size(cols, rows), self.panels, self.gap)
            height = max(1, min(rows, pref.rows))
            return Plan(height, allocate_layout(self.tree, Rect(0, 0, cols, height), self.gap))
        art, info = self.panels["art"], self.panels["info"]
        info_pref = info.preferred_size(Size(cols, rows))
        art_size = Size(0, 0)
        for need in (info_pref.columns, min(MIN_INFO, info_pref.columns)):
            art_size = art.preferred_size(Size(max(0, cols - self.gap - need), rows))
            if art_size.columns > 0:
                break
        gap = self.gap if art_size.columns else 0
        height = max(1, min(rows, max(info_pref.rows, art_size.rows)))
        return Plan(height, {"art": Rect(0, 0, art_size.columns, height),
                             "info": Rect(art_size.columns + gap, 0, max(0, cols - art_size.columns - gap), height)})

    def compose(self, plan: Plan, ctx: RenderContext, width: int) -> list[str]:
        canvas = [[] for _ in range(plan.height)]  # per row: list of (x, text)
        frames: dict[str, Frame] = {}
        for name, rect in plan.rects.items():
            if rect.columns <= 0 or rect.rows <= 0:
                continue
            frames[name] = self.panels[name].render(Size(rect.columns, rect.rows), ctx)
        if self.tree is None and "art" in frames and "info" in frames:
            frames["info"] = self._align_info(plan, frames)
        for name, frame in frames.items():
            rect = plan.rects[name]
            for k, line in enumerate(frame.lines[: rect.rows]):
                if rect.y + k < plan.height:
                    canvas[rect.y + k].append((rect.x, line))
        lines = []
        for row in canvas:
            out, x = [], 0
            for rx, text in sorted(row, key=lambda p: p[0]):
                out.append(" " * max(0, rx - x) + text)
                x = max(x, rx) + (frames_width(text))
            lines.append("".join(out))
        if self.no_color:
            return [strip_ansi(line) for line in lines]
        return lines

    def _align_info(self, plan: Plan, frames: dict[str, Frame]) -> Frame:
        """Return the info frame centered on the art's visual middle (the mug body)."""
        art = self.panels["art"]
        focus = getattr(art, "focus_row", None)
        info = frames["info"]
        nonblank = [i for i, l in enumerate(info.lines) if l.strip()]
        if not focus or not nonblank:
            return info
        # keep the whole span from the first to the last text line: providers like
        # fastfetch use blank separator lines, so counting only nonblank lines and
        # slicing by that count silently dropped the bottom rows
        body = list(info.lines[nonblank[0]:nonblank[-1] + 1])
        top = max(0, min(info.height - len(body), focus - len(body) // 2))
        blank = " " * info.width
        lines = [blank] * top + body + [blank] * (info.height - top - len(body))
        return Frame(info.width, info.height, lines)

    # ---- main loop ----
    def run(self) -> int:
        with TerminalSession() as term:
            size = self._size()
            plan = self.plan(size)
            for p in self.panels.values():
                p.start()
            term.reserve(plan.height)
            start, tick = time.monotonic(), 0
            try:
                while True:
                    now = self._size()
                    if now != size:
                        size, plan = now, self.plan(now)
                        term.clear(plan.height)
                    t0 = time.monotonic()
                    ctx = RenderContext(tick, t0 - start, self.fps)
                    term.draw(self.compose(plan, ctx, size.columns), plan.height)
                    if not term.interactive or self.once:
                        break
                    if term.wait_key(max(0.0, 1 / self.fps - (time.monotonic() - t0))):
                        break
                    tick += 1
            except KeyboardInterrupt:
                pass
            finally:
                for p in self.panels.values():
                    p.stop()
        if self.debug and self.errors:
            print("\n".join(f"[animated-fetch] {e}" for e in self.errors), file=sys.stderr)
        return 0

    @staticmethod
    def _size() -> Size:
        s = shutil.get_terminal_size((80, 24))
        return Size(s.columns, s.lines)


def _layout_panels(node: LayoutNode) -> list[str]:
    if isinstance(node, Leaf):
        return [node.panel]
    if isinstance(node, Split):
        return [name for child in node.children for name in _layout_panels(child)]
    raise TypeError(f"unsupported layout node: {node!r}")


def frames_width(text: str) -> int:
    from .frame import visible_width
    return visible_width(text)
