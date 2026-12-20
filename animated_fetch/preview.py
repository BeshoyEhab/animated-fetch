"""Render a scene to PNG or animated GIF (needs Pillow). Handy for READMEs and debugging.

    python -m animated_fetch.preview mug -o mug.png --cols 40 --rows 22
    python -m animated_fetch.preview water-tank -o tank.gif --frames 60
    python -m animated_fetch.preview mug -o top.png -O view=top
"""

from __future__ import annotations

import argparse
from typing import Any

from .frame import Size
from .panels.scene import ScenePanel


def coerce(value: str):
    for conv in (int, float):
        try:
            return conv(value)
        except ValueError:
            pass
    return {"true": True, "false": False}.get(value.lower(), value)


def frames(scene: str, cols: int, rows: int, n: int, zoom: int, opts: dict[str, Any]):
    from PIL import Image
    kw: dict[str, Any] = {"max_scale": None, **opts}
    panel = ScenePanel(scene, eggs=False, **kw)
    size = Size(cols, rows)
    resample = Image.Resampling.NEAREST
    for k in range(n):
        cv = panel.build_canvas(size, k / 10)
        assert cv is not None
        img = Image.new("RGB", (cv.width, cv.height), (18, 16, 14))
        img.putdata([c or (18, 16, 14) for row in cv.rows for c in row])
        yield img.resize((cv.width * zoom, cv.height * zoom), resample)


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
    args = ap.parse_args(argv)
    opts = {k: coerce(v) for k, v in (o.split("=", 1) for o in args.opt)}
    if args.out.lower().endswith(".gif") or args.frames > 1:
        imgs = list(frames(args.scene, args.cols, args.rows, args.frames, args.zoom, opts))
        imgs[0].save(args.out, save_all=True, append_images=imgs[1:], duration=100, loop=0)
    else:
        imgs = list(frames(args.scene, args.cols, args.rows, args.tick + 1, args.zoom, opts))
        imgs[-1].save(args.out)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
