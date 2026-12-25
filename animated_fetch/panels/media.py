"""Images, animated GIFs and video as half-block art. Needs Pillow; video also needs ffmpeg."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections import OrderedDict
from typing import Any

from ..canvas import blit, render_halfblocks, render_halfblocks_rgb, render_halfblocks_rgba
from ..color import detect_mode, lerp
from ..frame import Frame, Size
from ..logos import logo_plate, resolve_logo
from .base import RenderContext

VIDEO_EXT = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")


def _pillow():
    try:
        from PIL import Image, ImageSequence
    except ImportError as exc:
        raise RuntimeError("media panels need Pillow: pip install 'animated-fetch[media]'") from exc
    return Image, ImageSequence


def _probe_video(path: str) -> tuple[int, int] | None:
    """Read the first video stream's pixel size with ffprobe; None if unavailable."""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", path],
            capture_output=True, text=True, timeout=5)
        if proc.returncode == 0:
            w, h = proc.stdout.strip().splitlines()[0].split("x")[:2]
            if int(w) > 0 and int(h) > 0:
                return int(w), int(h)
    except Exception:
        pass
    return None


class MediaPanel:
    CACHE_SIZE = 120
    RESIZE_DEBOUNCE = 0.2

    def __init__(self, path: str, color: str = "auto", fps: int = 10, loop: bool = True,
                 logo: str | None = None) -> None:
        path = os.path.expanduser(path)
        self.path, self.mode, self.fps, self.loop = path, detect_mode(color), fps, loop
        self.logo = resolve_logo(logo)
        self.is_video = path.lower().endswith(VIDEO_EXT)
        self.Image: Any
        self.ImageSequence: Any
        self.Image, self.ImageSequence = _pillow()
        self._video_src = (640, 360)
        self._frames: list[tuple[Any, float]] = []   # (PIL image RGBA, seconds)
        self._cache: OrderedDict[tuple, list[str]] = OrderedDict()
        self._video_lock = threading.Lock()
        self._playing = threading.Event()
        self._playing.set()
        self._video_frame: bytes | None = None
        self._video_proc: subprocess.Popen | None = None
        self._video_size: tuple[int, int] | None = None
        self._pending_size: tuple[int, int] | None = None
        self._pending_since = 0.0
        if not self.is_video:
            self._load_image()
        else:
            if not shutil.which("ffmpeg"):
                raise RuntimeError("video panels need the ffmpeg binary")
            self._video_src = _probe_video(path) or self._video_src

    def _load_image(self) -> None:
        im = self.Image.open(self.path)
        for fr in self.ImageSequence.Iterator(im):
            self._frames.append((fr.convert("RGBA"), max(0.02, fr.info.get("duration", 100) / 1000)))
        self._total = sum(d for _, d in self._frames)

    # ---- geometry ----
    def _target(self, avail: Size, src_w: int, src_h: int) -> tuple[int, int]:
        s = min(avail.columns / src_w, avail.rows * 2 / src_h)
        return max(1, int(src_w * s)), max(2, int(src_h * s) // 2 * 2)

    def _src_size(self) -> tuple[int, int]:
        if self._frames:
            return self._frames[0][0].size
        return self._video_src

    def preferred_size(self, available: Size) -> Size:
        w, h = self._target(available, *self._src_size())
        return Size(w, h // 2)

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self._pending_size = None
        if self._video_proc:
            self._video_proc.kill()
            self._video_proc = None

    # ---- images ----
    def _overlay_logo(self, rows: list[list], w: int, h: int) -> list[list]:
        if self.logo is None:
            return rows
        rows = [list(r) for r in rows]
        size = max(2, int(min(w, h) * 0.28))
        x, y = w - size - 1, 1
        plate = logo_plate(self.logo, dark=(32, 28, 36), light=(238, 222, 194))
        px0, py0, pw, ph = max(0, x - 1), max(0, y - 1), size + 2, size + 2
        for j in range(py0, min(h, py0 + ph)):
            for i in range(px0, min(w, px0 + pw)):
                if rows[j][i] is None:
                    rows[j][i] = plate
                else:
                    rows[j][i] = lerp(rows[j][i], plate, 0.86)
        blit(rows, self.logo, x, y, size, size, alpha=0.96)
        return rows

    def _rows_for(self, index: int, w: int, h: int) -> list[str]:
        key = (index, w, h)
        cached = self._cache.get(key)
        if cached is not None:
            if hasattr(self._cache, "move_to_end"):
                self._cache.move_to_end(key)
            return cached
        img = self._frames[index][0].resize((w, h), self.Image.LANCZOS)
        raw = img.tobytes()
        if self.logo is None:
            lines = render_halfblocks_rgba(raw, w, h, self.mode)
        else:
            rows = [[(raw[k], raw[k + 1], raw[k + 2]) if raw[k + 3] >= 128 else None
                     for k in range((y * w) * 4, (y * w + w) * 4, 4)] for y in range(h)]
            lines = render_halfblocks(self._overlay_logo(rows, w, h), self.mode)
        self._cache[key] = lines
        if hasattr(self._cache, "popitem"):
            while len(self._cache) > self.CACHE_SIZE:
                self._cache.popitem(last=False)
        return lines

    def _frame_index(self, elapsed: float) -> int:
        t = elapsed % self._total if self.loop else min(elapsed, self._total - 1e-6)
        for i, (_, d) in enumerate(self._frames):
            if t < d:
                return i
            t -= d
        return len(self._frames) - 1

    # ---- video ----
    def _start_video(self, w: int, h: int) -> None:
        self.stop()
        self._video_size, self._video_frame = (w, h), None
        self._pending_size = None
        self._video_proc = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-stream_loop", "-1" if self.loop else "0", "-i", self.path,
             "-vf", f"fps={self.fps},scale={w}:{h}:flags=lanczos", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        proc = self._video_proc
        threading.Thread(target=self._pump, args=(proc, w, h), daemon=True).start()

    def _pump(self, proc: subprocess.Popen, w: int, h: int) -> None:
        size, nxt = w * h * 3, time.monotonic()
        if proc.stdout is None:
            return
        while proc.poll() is None and proc is self._video_proc:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            while not self._store_frame(proc, buf):
                self._playing.wait(0.05)
                nxt = time.monotonic()      # resume at normal speed instead of catching up
            nxt += 1 / self.fps
            time.sleep(max(0.0, nxt - time.monotonic()))

    def _store_frame(self, proc: subprocess.Popen, buf: bytes) -> bool:
        """Show *buf* next; False while paused, when it has to wait (ffmpeg then waits for us)."""
        with self._video_lock:
            if proc is not self._video_proc:
                return True     # stopped or restarted: drop it
            if not self._playing.is_set() and self._video_frame is not None:
                return False
            self._video_frame = buf
            return True

    def _video_lines(self, raw: bytes, w: int, h: int) -> list[str]:
        if self.logo is None:
            return render_halfblocks_rgb(raw, w, h, self.mode)
        rows = [[(raw[(y * w + x) * 3], raw[(y * w + x) * 3 + 1], raw[(y * w + x) * 3 + 2])
                 for x in range(w)] for y in range(h)]
        return render_halfblocks(self._overlay_logo(rows, w, h), self.mode)

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        left_w = size.columns
        if self.is_video:
            w, h = self._target(size, *self._src_size())
            target = (w, h)
            if self._video_size != target:
                if self._video_size is None:
                    self._start_video(w, h)
                else:
                    now = time.monotonic()
                    if self._pending_size != target:
                        self._pending_size, self._pending_since = target, now
                    elif now - self._pending_since >= self.RESIZE_DEBOUNCE:
                        self._start_video(w, h)
            with self._video_lock:
                if ctx.paused:
                    self._playing.clear()
                else:
                    self._playing.set()
                raw = self._video_frame
            cur = self._video_size or target
            if raw and len(raw) == cur[0] * cur[1] * 3:
                lines = self._video_lines(raw, *cur)
            else:
                lines = [" " * cur[0] for _ in range(cur[1] // 2)]
        else:
            w, h = self._target(size, *self._src_size())
            lines = self._rows_for(self._frame_index(ctx.elapsed), w, h)
        out = [" " * left_w for _ in range(size.rows)]
        left, top = max(0, (left_w - w) // 2), max(0, (size.rows - len(lines)) // 2)
        for k, line in enumerate(lines):
            if top + k < size.rows:
                out[top + k] = " " * left + line + " " * max(0, left_w - left - w)
        return Frame(size.columns, size.rows, out)
