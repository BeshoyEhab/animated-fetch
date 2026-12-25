"""The frame loop. Only this module and TerminalSession ever write to the terminal."""

from __future__ import annotations

import shutil
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .frame import Frame, Size, clip_text, pad_text, strip_ansi
from .graphics import MAX_DETAIL, MIN_DETAIL, Graphics, Image, to_blocks
from .layout import LayoutNode, Leaf, Rect, Split, allocate_layout, parse_layout, preferred_layout_size
from .panels.base import Panel, RenderContext
from .session import TerminalSession

MIN_INFO = 36  # on a narrow window cut long info lines instead of hiding the art
HELP_BAR = " space pause  n next scene  s screenshot  ? help  q quit "


@dataclass
class Plan:
    height: int
    rects: dict[str, Rect]


class App:
    def __init__(self, panels: dict[str, Panel], layout: dict | None = None, gap: int = 3, fps: int = 10,
                 once: bool = False, debug: bool = False, errors: list[str] | None = None,
                 no_color: bool = False, greet: float | None = None, images: bool = False) -> None:
        self.panels, self.gap, self.fps, self.once, self.debug = panels, gap, max(1, fps), once, debug
        self.no_color = no_color
        self.greet = greet      # seconds to play before leaving the terminal to the shell; None = until a key
        self.images = images and not no_color       # placeholders need their color to show the image
        self.detail = MAX_DETAIL
        self._costs: list[float] = []
        self._shown: tuple[Image, ...] = ()
        self.errors = errors if errors is not None else []
        self.paused = False
        self.help_visible = False
        self.status_message: str | None = None
        self._status_until = 0.0
        self._last_lines: list[str] = []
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
        info_cols = max(0, cols - art_size.columns - gap)
        info_rows = info_pref.rows
        if info_cols > 0:
            info_rows = max(info_rows, info.preferred_size(Size(info_cols, rows)).rows)
        height = max(1, min(rows, max(info_rows, art_size.rows)))
        return Plan(height, {"art": Rect(0, 0, art_size.columns, height),
                             "info": Rect(art_size.columns + gap, 0, info_cols, height)})

    def compose(self, plan: Plan, ctx: RenderContext, width: int) -> list[str]:
        canvas: list[list[tuple[int, str]]] = [[] for _ in range(plan.height)]  # per row: (x, text)
        frames: dict[str, Frame] = {}
        for name, rect in plan.rects.items():
            if rect.columns <= 0 or rect.rows <= 0:
                continue
            frames[name] = self.panels[name].render(Size(rect.columns, rect.rows), ctx)
        if self.tree is None and "art" in frames and "info" in frames:
            frames["info"] = self._align_info(plan, frames)
        self._shown = tuple(image for frame in frames.values() for image in frame.images)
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
        nonblank = [i for i, line in enumerate(info.lines) if line.strip()]
        if not focus or not nonblank or not getattr(self.panels["info"], "align_to_art", True):
            return info
        # keep the whole span from the first to the last text line: providers like
        # fastfetch use blank separator lines, so counting only nonblank lines and
        # slicing by that count silently dropped the bottom rows
        body = list(info.lines[nonblank[0]:nonblank[-1] + 1])
        top = max(0, min(info.height - len(body), focus - len(body) // 2))
        blank = " " * info.width
        lines = [blank] * top + body + [blank] * (info.height - top - len(body))
        return Frame(info.width, info.height, lines)

    # ---- image detail ----
    def _reset_detail(self) -> None:
        self.detail = MAX_DETAIL
        self._costs.clear()

    def note_cost(self, seconds: float) -> None:
        """Lower the image detail when frames take more than half their time, so animation stays smooth."""
        if any(getattr(panel, "fading", False) for panel in self.panels.values()):
            return
        self._costs.append(seconds)
        if len(self._costs) < 5:
            return
        if statistics.median(self._costs) > 0.5 / self.fps and self.detail > MIN_DETAIL:
            self.detail -= 1
            self._costs.clear()
        else:
            self._costs.pop(0)

    # ---- interactive keys ----
    def _scene_panel(self) -> Any | None:
        art = self.panels.get("art")
        if art is not None and hasattr(art, "next_scene"):
            return art
        return next((p for p in self.panels.values() if hasattr(p, "next_scene")), None)

    def _set_status(self, message: str) -> None:
        self.status_message = message
        self._status_until = time.monotonic() + 2.0

    def save_screenshot(self, lines: list[str] | None = None) -> str:
        """Write the current frame (with ANSI colours) to animated-fetch-*.ansi."""
        lines = to_blocks(self._last_lines if lines is None else lines, self._shown)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = f"animated-fetch-{stamp}"
        path = Path(f"{base}.ansi")
        counter = 1
        while path.exists():
            path = Path(f"{base}-{counter}.ansi")
            counter += 1
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def handle_key(self, key: str, lines: list[str] | None = None) -> bool:
        """Handle one keypress; return False when the app should quit.

        ``q``, Esc and any unbound key still quit (the old any-key behaviour).
        """
        k = key[:1] if key else ""
        if k in (" ", "p", "P"):
            self.paused = not self.paused
            return True
        if k in ("?", "h", "H"):
            self.help_visible = not self.help_visible
            return True
        if k in ("n", "N"):
            panel = self._scene_panel()
            if panel is not None:
                try:
                    name = panel.next_scene()
                except Exception as exc:
                    self._set_status(f"scene switch failed: {exc}")
                else:
                    self._set_status(f"scene: {name}")
                    self._reset_detail()
            return True
        if k in ("s", "S"):
            try:
                saved = self.save_screenshot(lines)
            except OSError as exc:
                self._set_status(f"screenshot failed: {exc}")
            else:
                self._set_status(f"saved {saved}")
            return True
        return False

    def decorate(self, lines: list[str], width: int, now: float | None = None) -> list[str]:
        """Overlay pause/help/status hints on the bottom row when active."""
        now = time.monotonic() if now is None else now
        parts: list[str] = []
        if self.paused:
            parts.append("PAUSED")
        if self.help_visible:
            parts.append(HELP_BAR.strip())
        if self.status_message and now < self._status_until:
            parts.append(self.status_message)
        if not parts or not lines:
            return lines
        bar = pad_text(clip_text(" " + "  |  ".join(parts) + " ", max(0, width)), max(0, width))
        out = list(lines)
        out[-1] = bar
        return out

    # ---- main loop ----
    def run(self) -> int:
        with (TerminalSession() if self.greet is None else TerminalSession(keep_input=True)) as term:
            size = self._size()
            plan = self.plan(size)
            for p in self.panels.values():
                p.start()
            term.reserve(plan.height)
            use_images = self.images and term.interactive
            cell = term.cell_size() if use_images else (0, 0)
            tick, elapsed = 0, 0.0
            started = last = time.monotonic()
            try:
                while True:
                    current_size = self._size()
                    if current_size != size:
                        size, plan = current_size, self.plan(current_size)
                        if use_images:
                            cell = term.cell_size()
                            self._reset_detail()
                        resize = getattr(term, "resize", None)
                        if resize is not None:
                            resize(plan.height)
                        else:
                            term.clear(plan.height)
                    t0 = time.monotonic()
                    graphics = Graphics(self.detail, *cell) if use_images else None
                    ctx = RenderContext(tick, elapsed, self.fps, self.paused, graphics)
                    lines = self.compose(plan, ctx, size.columns)
                    lines = self.decorate(lines, max(0, size.columns - 1), t0)
                    self._last_lines = lines
                    if use_images:
                        term.draw(lines, plan.height, self._shown)
                        if not self.paused:
                            self.note_cost(time.monotonic() - t0)
                    else:
                        term.draw(lines, plan.height)
                    if not term.interactive or self.once:
                        break
                    was_paused = self.paused
                    wait = max(0.0, 1 / self.fps - (time.monotonic() - t0))
                    key = None
                    if self.greet is not None:
                        left = started + self.greet - time.monotonic()
                        if term.input_waiting(min(wait, max(0.0, left))) or left <= wait:
                            break
                    else:
                        key = term.read_key(wait)
                    if key is not None:
                        if not self.handle_key(key, lines):
                            break
                        if was_paused and not self.paused:   # resuming: don't jump forward
                            last = time.monotonic()
                    now = time.monotonic()
                    if not self.paused:
                        elapsed += max(0.0, now - last)
                        tick += 1
                    last = now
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
