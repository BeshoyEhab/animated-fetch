"""Render a scene to PNG or animated GIF (needs Pillow). Handy for READMEs and debugging.

    python -m animated_fetch.preview mug -o mug.png --cols 40 --rows 22
    python -m animated_fetch.preview water-tank -o tank.gif --frames 60
    python -m animated_fetch.preview mug -o top.png -O view=top
    python -m animated_fetch.preview mug -o loop.gif --loop --bg transparent
    python -m animated_fetch.preview mug -o loop.webp --loop --bg transparent
"""

from __future__ import annotations

import argparse
import random
import sys
from collections.abc import Iterator
from typing import Any

from .canvas import Canvas
from .color import over
from .frame import Size
from .panels.scene import ScenePanel
from .scene import Scene, scene_sim_hz

BACKGROUND = (18, 16, 14)
DEFAULT_LOOP = 112               # frames; a bare --loop uses the clean length nearest to this
DEFAULT_SEEDS = (4817, 9203)
MAX_WARMUP = 40                  # cycles to wait for a scene to settle into its loop


def coerce(value: str):
    for conv in (int, float):
        try:
            return conv(value)
        except ValueError:
            pass
    return {"true": True, "false": False}.get(value.lower(), value)


def _image(cv: Canvas, zoom: int, bg: tuple[int, int, int] | None):
    """Turn a canvas into a picture; a *bg* of None makes empty pixels transparent."""
    from PIL import Image
    if bg is None:
        img = Image.new("RGBA", (cv.width, cv.height))
        img.putdata([c if c and len(c) == 4 else (*c, 255) if c else (0, 0, 0, 0) for row in cv.rows for c in row])
    else:
        img = Image.new("RGB", (cv.width, cv.height), bg)
        img.putdata([over(bg, c[:3], c[3]) if c and len(c) == 4 else c or bg for row in cv.rows for c in row])
    return img.resize((cv.width * zoom, cv.height * zoom), Image.Resampling.NEAREST)


def _panel(scene: str, opts: dict[str, Any]) -> ScenePanel:
    kw: dict[str, Any] = {"max_scale": None, **opts}
    return ScenePanel(scene, eggs=False, **kw)


def frames(scene: str, cols: int, rows: int, n: int, zoom: int, opts: dict[str, Any],
           bg: tuple[int, int, int] | None = BACKGROUND):
    panel = _panel(scene, opts)
    size = Size(cols, rows)
    for k in range(n):
        cv = panel.build_canvas(size, k / 10)
        assert cv is not None
        yield _image(cv, zoom, bg)


# ---- seamless loops ----
# Seed N1 drives the first half of the loop (A -> B) and seed N2 the second half (B -> A).
# Reseeding on every frame makes the randomness depend only on the position in the loop, so
# once old particles have died the scene repeats exactly, and the last frame leads into the first.

def _generators(obj: Any) -> Iterator[random.Random]:
    if isinstance(obj, random.Random):
        yield obj
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _generators(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _generators(v)
    elif hasattr(obj, "__dict__") and not isinstance(obj, type):
        yield from _generators(vars(obj))


def snapshot(obj: Any) -> Any:
    """Comparable copy of a scene's state, without its random generators."""
    if isinstance(obj, random.Random):
        return None
    if isinstance(obj, (list, tuple)):
        return [snapshot(v) for v in obj]
    if isinstance(obj, dict):
        return {k: snapshot(v) for k, v in obj.items()}
    if hasattr(obj, "__dict__") and not isinstance(obj, type) and not callable(obj):
        return snapshot(vars(obj))
    return obj


def loop_step(scene: Scene, t: int, length: int, seeds: tuple[int, int]) -> None:
    """Advance *scene* to frame *t* of a loop of *length* frames."""
    half = length // 2
    key = f"{seeds[0] if t < half else seeds[1]}:{t % half}"
    random.seed(key)             # for scenes that use the shared generator
    for rng in _generators(scene):
        rng.seed(key)
    scene.step(t)


def close_loop(scene: Scene, length: int, seeds: tuple[int, int]) -> None:
    """Run whole loops until one ends exactly where it started."""
    scene.reset()
    before = None
    for _ in range(MAX_WARMUP):
        for t in range(length):
            loop_step(scene, t, length, seeds)
        after = snapshot(scene)
        if after == before:
            return
        before = after
    raise ValueError(f"this scene never returns to its starting state, so it cannot loop in {length} frames")


def _paint(panel: ScenePanel, cols: int, rows: int, tick: int) -> Canvas:
    fit = panel._fit(Size(cols, rows))
    if fit is None:
        raise ValueError("the picture is too small for this scene; raise --cols and --rows")
    return panel._paint(panel.scene, panel._watermark, tick, fit[1], fit[2])


def _same(a: Canvas, b: Canvas) -> bool:
    """Equal up to colour differences too small to see."""
    for ra, rb in zip(a.rows, b.rows, strict=True):
        for p, q in zip(ra, rb, strict=True):
            if p != q and (p is None or q is None or len(p) != len(q)
                           or max(abs(x - y) for x, y in zip(p, q, strict=True)) > 4):
                return False
    return True


def is_clean(panel: ScenePanel, cols: int, rows: int, length: int) -> bool:
    """Whether effects tied to the clock (shine, ripples) look the same at both ends of the loop."""
    return _same(_paint(panel, cols, rows, 0), _paint(panel, cols, rows, length))


def nearest_clean(panel: ScenePanel, cols: int, rows: int, length: int) -> int | None:
    start = _paint(panel, cols, rows, 0)
    for d in range(0, 301, 2):
        for n in dict.fromkeys((length - d, length + d)):
            if n >= 20 and _same(start, _paint(panel, cols, rows, n)):
                return n
    return None


def loop_frames(panel: ScenePanel, cols: int, rows: int, length: int, seeds: tuple[int, int], zoom: int,
                bg: tuple[int, int, int] | None = BACKGROUND) -> list:
    close_loop(panel.scene, length, seeds)
    out = []
    for t in range(length):
        loop_step(panel.scene, t, length, seeds)
        out.append(_image(_paint(panel, cols, rows, t), zoom, bg))
    return out


def _background(value: str) -> tuple[int, int, int] | None:
    if value == "transparent":
        return None
    from PIL import ImageColor
    try:
        r, g, b = ImageColor.getrgb(value)[:3]
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a color; try '#0d1117', 'white' or 'transparent'") from None
    return r, g, b


ANIMATED = (".gif", ".webp", ".png", ".apng")
_BAYER = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)


def _stipple(img):
    """GIF pixels are either solid or empty, so draw see-through ones as a fine pattern of both."""
    from PIL import Image, ImageChops
    alpha = img.getchannel("A")
    if not any(alpha.histogram()[1:255]):
        return img
    tile = Image.new("L", (4, 4))
    tile.putdata([(2 * n + 1) * 8 for n in _BAYER])
    pattern = Image.new("L", img.size)
    for y in range(0, img.height, 4):
        for x in range(0, img.width, 4):
            pattern.paste(tile, (x, y))
    img.putalpha(ImageChops.subtract(alpha, pattern).point(lambda v: 255 if v else 0))
    return img


def _save_animation(path: str, imgs: list, duration: int, bg: tuple[int, int, int] | None) -> None:
    kind = path.lower().rpartition(".")[2]
    if kind == "webp":      # lossless keeps the pixels sharp; exact=False lets empty ones compress
        imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=duration, loop=0, lossless=True)
        return
    if kind in ("png", "apng"):
        imgs[0].save(path, format="PNG", save_all=True, append_images=imgs[1:], duration=duration, loop=0)
        return
    if bg is None:
        imgs = [_stipple(img) for img in imgs]
    extra = {"disposal": 2} if bg is None else {}     # clear each frame, or moving parts leave trails
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=duration, loop=0, **extra)


def _write_loop(ap: argparse.ArgumentParser, args: argparse.Namespace, opts: dict[str, Any],
                seeds: tuple[int, int]) -> None:
    panel = _panel(args.scene, opts)
    size = args.cols, args.rows
    length = args.loop
    try:
        panel.scene.reset()
        if length == -1:
            length = nearest_clean(panel, *size, DEFAULT_LOOP) or DEFAULT_LOOP
        if not is_clean(panel, *size, length):
            better = nearest_clean(panel, *size, length)
            hint = f"; try --loop {better}" if better else ""
            print(f"warning: shine or ripples may jump when a {length}-frame loop restarts{hint}", file=sys.stderr)
        imgs = loop_frames(panel, *size, length, seeds, args.zoom, args.bg)
    except ValueError as exc:
        ap.exit(1, f"error: {exc}\n")
    _save_animation(args.out, imgs, round(1000 / scene_sim_hz(panel.scene)), args.bg)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--cols", type=int, default=40)
    ap.add_argument("--rows", type=int, default=22)
    ap.add_argument("--frames", type=int, default=1)
    ap.add_argument("--zoom", type=int, default=8)
    ap.add_argument("--tick", type=int, default=0, help="skip this many frames before saving a PNG")
    ap.add_argument("-O", "--opt", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--loop", type=int, nargs="?", const=-1, metavar="FRAMES",
                    help=f"save an animation that restarts without a jump (even number, default: about {DEFAULT_LOOP})")
    ap.add_argument("--seeds", type=int, nargs=2, metavar=("N1", "N2"),
                    help="random seeds for the two halves of --loop (default: {} {})".format(*DEFAULT_SEEDS))
    ap.add_argument("--bg", type=_background, default=BACKGROUND, metavar="COLOR",
                    help="background: a color such as '#0d1117', or transparent")
    args = ap.parse_args(argv)
    opts = {k: coerce(v) for k, v in (o.split("=", 1) for o in args.opt)}
    if args.loop is not None:
        if not args.out.lower().endswith(ANIMATED):
            ap.error("--loop needs a .gif, .webp or .png output")
        if args.frames != 1:
            ap.error("use either --loop or --frames, not both")
        if args.loop != -1 and (args.loop < 2 or args.loop % 2):
            ap.error("--loop needs an even number of frames, 2 or more")
        first, second = args.seeds or DEFAULT_SEEDS
        if first == second:
            ap.error("--seeds needs two different numbers, or both halves look the same")
        _write_loop(ap, args, opts, (first, second))
        print(f"wrote {args.out}")
        return
    if args.seeds:
        ap.error("--seeds only works with --loop")
    if args.out.lower().endswith(".gif") or args.frames > 1:
        imgs = list(frames(args.scene, args.cols, args.rows, args.frames, args.zoom, opts, args.bg))
        _save_animation(args.out, imgs, 100, args.bg)
    else:
        imgs = list(frames(args.scene, args.cols, args.rows, args.tick + 1, args.zoom, opts, args.bg))
        imgs[-1].save(args.out)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
