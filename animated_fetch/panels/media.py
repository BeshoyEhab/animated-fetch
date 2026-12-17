"""Images, animated GIFs and video as half-block art. Needs Pillow; video also needs ffmpeg."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time

from ..canvas import blit, render_halfblocks
from ..color import detect_mode, lerp
from ..frame import Frame, Size, blank_frame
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
    def __init__(self, path: str, color: str = "auto", fps: int = 10, loop: bool = True,
                 logo: str | None = None) -> None:
        self.path, self.mode, self.fps, self.loop = path, detect_mode(color), fps, loop
        self.logo = resolve_logo(logo)
        self.is_video = path.lower().endswith(VIDEO_EXT)
        self.Image, self.ImageSequence = _pillow()
        self._video_src = (640, 360)
        self._frames: list[tuple[object, float]] = []   # (PIL image RGBA, seconds)
        self._cache: dict[tuple, list[str]] = {}
        self._video_lock = threading.Lock()
        self._video_frame: list[list] | None = None
        self._video_proc: subprocess.Popen | None = None
        self._video_size: tuple[int, int] | None = None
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
        if key not in self._cache:
            if len(self._cache) > 400:
                self._cache.clear()
            img = self._frames[index][0].resize((w, h), self.Image.LANCZOS)
            raw = img.tobytes()
            rows = [[(raw[k], raw[k + 1], raw[k + 2]) if raw[k + 3] >= 128 else None
                     for k in range((y * w) * 4, (y * w + w) * 4, 4)] for y in range(h)]
            self._cache[key] = render_halfblocks(self._overlay_logo(rows, w, h), self.mode)
        return self._cache[key]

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
        self._video_proc = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-stream_loop", "-1" if self.loop else "0", "-i", self.path,
             "-vf", f"fps={self.fps},scale={w}:{h}:flags=lanczos", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        proc = self._video_proc
        threading.Thread(target=self._pump, args=(proc, w, h), daemon=True).start()

    def _pump(self, proc: subprocess.Popen, w: int, h: int) -> None:
        size, nxt = w * h * 3, time.monotonic()
        while proc.poll() is None and proc is self._video_proc:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            rows = [[tuple(buf[(y * w + x) * 3:(y * w + x) * 3 + 3]) for x in range(w)] for y in range(h)]
            with self._video_lock:
                self._video_frame = rows
            nxt += 1 / self.fps
            time.sleep(max(0.0, nxt - time.monotonic()))

    def render(self, size: Size, ctx: RenderContext) -> Frame:
        left_w = size.columns
        if self.is_video:
            w, h = self._target(size, *self._src_size())
            if self._video_size != (w, h):
                self._start_video(w, h)
            with self._video_lock:
                rows = self._video_frame
            if rows:
                rows = self._overlay_logo(rows, w, h)
            lines = render_halfblocks(rows, self.mode) if rows else [" " * w for _ in range(h // 2)]
        else:
            w, h = self._target(size, *self._src_size())
            lines = self._rows_for(self._frame_index(ctx.elapsed), w, h)
        out = [" " * left_w for _ in range(size.rows)]
        left, top = max(0, (left_w - w) // 2), max(0, (size.rows - len(lines)) // 2)
        for k, line in enumerate(lines):
            if top + k < size.rows:
                out[top + k] = " " * left + line + " " * max(0, left_w - left - w)
        return Frame(size.columns, size.rows, out)
