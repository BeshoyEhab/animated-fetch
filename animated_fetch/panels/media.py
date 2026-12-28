"""Images, animated GIFs and video as half-block art. Needs Pillow; video also needs ffmpeg."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from typing import Any

from ..canvas import blit, enlarge, fit_pixel_size, render_halfblocks, render_halfblocks_rgb, render_halfblocks_rgba
from ..color import detect_mode, lerp
from ..frame import Frame, Size
from ..graphics import DIACRITICS, MAX_DETAIL, Graphics, Image, ImageSlot, pack_rgba
from ..logos import logo_plate, resolve_logo
from .base import RenderContext

VIDEO_EXT = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")


def _pillow():
    try:
        from PIL import Image, ImageSequence
    except ImportError as exc:
        raise RuntimeError("media panels need Pillow: pip install 'animated-fetch[media]'") from exc
    return Image, ImageSequence


def _unpack(raw: bytes, w: int, h: int, channels: int) -> list[list]:
    """Packed RGB(A) -> pixel rows; mostly transparent pixels become None."""
    n = channels
    return [[(raw[k], raw[k + 1], raw[k + 2]) if n == 3 or raw[k + 3] >= 128 else None
             for k in range(y * w * n, (y + 1) * w * n, n)] for y in range(h)]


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
    CACHE_BYTES = 64_000_000        # GIF frames kept as images
    VIDEO_PIXELS = 400_000          # larger video frames cost more to send than they show

    def __init__(self, path: str, color: str = "auto", fps: int = 10, loop: bool = True,
                 logo: str | None = None, pixel_size: int = 0) -> None:
        path = os.path.expanduser(path)
        self.path, self.mode, self.fps, self.loop = path, detect_mode(color), fps, loop
        self.logo = resolve_logo(logo)
        self.pixel_size = pixel_size        # 0: images where possible, otherwise blocks of this size
        self.is_video = path.lower().endswith(VIDEO_EXT)
        self.Image: Any
        self.ImageSequence: Any
        self.Image, self.ImageSequence = _pillow()
        self._video_src = (640, 360)
        self._frames: list[tuple[Any, float]] = []   # (PIL image RGBA, seconds)
        self._cache: OrderedDict[tuple, list[str]] = OrderedDict()
        self._image_cache: OrderedDict[tuple, bytes] = OrderedDict()
        self._slot = ImageSlot()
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
    def _target(self, avail: Size, src_w: int, src_h: int) -> tuple[int, int, int]:
        """Columns per art pixel, and the art's size in art pixels."""
        s = min(avail.columns / src_w, avail.rows * 2 / src_h)
        n = fit_pixel_size(self.pixel_size, avail.columns, avail.rows)
        if n > 1:       # 1e-9: fitting the size this returned must return it again
            return n, max(1, int(src_w * s / n + 1e-9)), max(1, int(src_h * s / n + 1e-9))
        return n, max(1, int(src_w * s)), max(2, int(src_h * s) // 2 * 2)

    def _src_size(self) -> tuple[int, int]:
        if self._frames:
            return self._frames[0][0].size
        return self._video_src

    def preferred_size(self, available: Size) -> Size:
        n, w, h = self._target(available, *self._src_size())
        return Size(w * n, (h * n + 1) // 2)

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

    def _pixels_for(self, index: int, w: int, h: int) -> bytes:
        """One frame as RGBA bytes for an image of w x h pixels."""
        key = (index, w, h)
        raw = self._image_cache.get(key)
        if raw is None:
            raw = self._frames[index][0].resize((w, h), self.Image.LANCZOS).tobytes()
            if self.logo is not None:
                raw = pack_rgba(self._overlay_logo(_unpack(raw, w, h, 4), w, h))
            self._image_cache[key] = raw
            while len(self._image_cache) > max(1, min(self.CACHE_SIZE, self.CACHE_BYTES // len(raw))):
                self._image_cache.popitem(last=False)
        else:
            self._image_cache.move_to_end(key)
        return raw

    def _rows_for(self, index: int, w: int, h: int, n: int = 1) -> list[str]:
        key = (index, w, h, n)
        cached = self._cache.get(key)
        if cached is not None:
            if hasattr(self._cache, "move_to_end"):
                self._cache.move_to_end(key)
            return cached
        img = self._frames[index][0].resize((w, h), self.Image.LANCZOS)
        raw = img.tobytes()
        if self.logo is None and n == 1:
            lines = render_halfblocks_rgba(raw, w, h, self.mode)
        else:
            lines = render_halfblocks(enlarge(self._overlay_logo(_unpack(raw, w, h, 4), w, h), n), self.mode)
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

    def _video_lines(self, raw: bytes, w: int, h: int, n: int = 1) -> list[str]:
        if self.logo is None and n == 1:
            return render_halfblocks_rgb(raw, w, h, self.mode)
        return render_halfblocks(enlarge(self._overlay_logo(_unpack(raw, w, h, 3), w, h), n), self.mode)

    def _video_image(self, raw: bytes, w: int, h: int, columns: int, rows: int) -> Image:
        if self.logo is None:
            return self._slot.image(columns, rows, w, h, raw, channels=3)
        return self._slot.image(columns, rows, w, h, pack_rgba(self._overlay_logo(_unpack(raw, w, h, 3), w, h)))

    def _video_graphics(self, graphics: Graphics, columns: int, rows: int) -> Graphics:
        """Video keeps one detail for its size, because changing it restarts ffmpeg."""
        detail = MAX_DETAIL
        while detail > 1:
            w, h = replace(graphics, detail=detail).pixels(columns, rows)
            if w * h <= self.VIDEO_PIXELS:
                break
            detail -= 1
        return replace(graphics, detail=detail)

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        n, w, h = self._target(size, *self._src_size())     # n = 1: columns and half rows on screen
        graphics = ctx.graphics if size.rows <= len(DIACRITICS) and not self.pixel_size else None
        image: Image | None = None
        if self.is_video:
            target = (w, h)
            if graphics is not None:
                target = self._video_graphics(graphics, w, h // 2).pixels(w, h // 2)
            raw, cur = self._video_frame_for(target, ctx.paused)
            if raw is None:
                lines = [" " * w * n for _ in range((h * n + 1) // 2)]
                w *= n
            elif graphics is not None:
                image = self._video_image(raw, *cur, w, h // 2)
            else:
                lines = self._video_lines(raw, *cur, n)
                w = cur[0] * n
        else:
            index = self._frame_index(ctx.elapsed)
            if graphics is None:
                lines = self._rows_for(index, w, h, n)
                w *= n
            else:
                if len(self._frames) == 1:      # drawn once, so it can use every pixel of its cells
                    graphics = replace(graphics, detail=graphics.cell_width)
                pixels = graphics.pixels(w, h // 2)
                image = self._slot.image(w, h // 2, *pixels, self._pixels_for(index, *pixels))
        if image is not None:
            lines = image.lines()
        out = [" " * size.columns for _ in range(size.rows)]
        left, top = max(0, (size.columns - w) // 2), max(0, (size.rows - len(lines)) // 2)
        for k, line in enumerate(lines):
            if top + k < size.rows:
                out[top + k] = " " * left + line + " " * max(0, size.columns - left - w)
        return Frame(size.columns, size.rows, out, (image,) if image is not None else ())

    def _video_frame_for(self, target: tuple[int, int], paused: bool) -> tuple[bytes | None, tuple[int, int]]:
        """The newest frame and its pixel size, (re)starting ffmpeg when the wanted size changes."""
        if self._video_size != target:
            if self._video_size is None:
                self._start_video(*target)
            else:
                now = time.monotonic()
                if self._pending_size != target:
                    self._pending_size, self._pending_since = target, now
                elif now - self._pending_since >= self.RESIZE_DEBOUNCE:
                    self._start_video(*target)
        with self._video_lock:
            if paused:
                self._playing.clear()
            else:
                self._playing.set()
            raw = self._video_frame
        cur = self._video_size or target
        return (raw if raw and len(raw) == cur[0] * cur[1] * 3 else None), cur
