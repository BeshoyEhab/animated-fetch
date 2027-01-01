"""Command line entry point: `animated-fetch` (and the legacy `python neural.py [auto|big|small]`)."""

from __future__ import annotations

import argparse
import importlib.util
import math
import os
import shlex
import shutil
import sys
from typing import TYPE_CHECKING, Any

from . import __version__

if TYPE_CHECKING:
    from .providers.base import ProviderChain

MEDIA_EXT = (".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")

CONFIG_TEMPLATE = """# animated-fetch configuration
fps = 10
gap = 3
color = "auto"
images = "off"       # text only; "auto" for sharp images in Kitty
pixel_size = 0       # 1, 2, 3...: draw the art in blocks of this size, never as an image

[info]
providers = ["fastfetch", "neofetch", "builtin"]
# fastfetch_config = "~/.config/fastfetch/neo.jsonc"

[panels.art]
type = "scene"
scene = "mug"
view = "side"
logo = "python"

[panels.info]
type = "info"

# Add more panels and a [layout] tree for dashboards, for example:
# [panels.code]
# type = "code"
# path = "~/src/app.py"
"""


def __getattr__(name: str):
    """Lazily expose heavy symbols for backwards compatibility (and test monkeypatching).

    Importing :mod:`animated_fetch.cli` must stay cheap for shell-prompt startup;
    the app, config, panels and providers are only loaded when a normal run needs them.
    """
    if name == "App":
        from .app import App
        globals()[name] = App
        return App
    if name in ("AppConfig", "find_config", "from_dict", "load_file"):
        from . import config
        value = getattr(config, name)
        globals()[name] = value
        return value
    raise AttributeError(name)


def greet_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = 0.0
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError(f"expected a number of seconds above 0, got {value!r}")
    return seconds


def pixel_size(value: str) -> int:
    if not value.isdecimal():
        raise argparse.ArgumentTypeError(f"expected a whole number, 0 or more, got {value!r}")
    return int(value)


def on_terminal() -> bool:
    return all(stream is not None and stream.isatty() for stream in (sys.stdin, sys.stdout))


def coerce(value: str):
    for conv in (int, float):
        try:
            return conv(value)
        except ValueError:
            pass
    return {"true": True, "false": False}.get(value.lower(), value)


def art_spec(spec: str, opts: dict) -> dict:
    """--art accepts a scene name, a media path, or 'cmd:<command>'."""
    from .scene import available_scenes
    if spec.startswith("cmd:"):
        return {"type": "command", "argv": spec[4:], **opts}
    if spec in available_scenes():
        return {"type": "scene", "scene": spec, **opts}
    if spec == "mug-classic":
        return {"type": "mug-classic", **opts}
    if os.path.exists(os.path.expanduser(spec)) or spec.lower().endswith(MEDIA_EXT):
        return {"type": "media", "path": os.path.expanduser(spec), **opts}
    raise ValueError(f"--art {spec!r}: not a scene name, media file or cmd:...  (try --list)")


def build_chain(cfg, info_cmd: str | None) -> ProviderChain:
    from .providers.base import ProviderChain
    from .providers.builtin import BuiltinProvider
    from .providers.command import CommandProvider
    from .providers.fastfetch import FastfetchProvider
    from .providers.neofetch import NeofetchProvider

    if info_cmd:
        return ProviderChain([CommandProvider("custom", shlex.split(info_cmd)), BuiltinProvider()])
    table: dict[str, Any] = {"fastfetch": lambda: FastfetchProvider(cfg.fastfetch_config),
                             "neofetch": NeofetchProvider, "builtin": BuiltinProvider}
    return ProviderChain([table[name]() for name in cfg.providers if name in table])


def parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="animated-fetch", description="Animated art next to your system info.")
    ap.add_argument("legacy_size", nargs="?", choices=["auto", "big", "small"], help="old neural.py argument")
    ap.add_argument("--art", help="scene name, image/GIF/video path, or cmd:<command>  (default: mug)")
    ap.add_argument("-o", "--opt", action="append", default=[], metavar="KEY=VALUE",
                    help="option for the art, e.g. -o view=top -o logo=rust")
    ap.add_argument("--info", metavar="CMD", help="use this command's output instead of fastfetch/neofetch")
    ap.add_argument("--fastfetch-config", metavar="PATH")
    ap.add_argument("--config", metavar="PATH", help=f"TOML config (default: {'~/.config/animated-fetch/config.toml'})")
    ap.add_argument("--fps", type=int)
    ap.add_argument("--gap", type=int)
    ap.add_argument("--color", choices=["auto", "truecolor", "256"])
    ap.add_argument("--images", choices=["auto", "kitty", "off"],
                    help="off: text only (default), auto: real images in Kitty, kitty: always real images")
    ap.add_argument("--pixel-size", type=pixel_size, metavar="N",
                    help="draw the art in blocks N columns wide, never as an image (0 = off)")
    ap.add_argument("--no-color", action="store_true", help="strip all colors from the output")
    ap.add_argument("--max-scale", type=float, metavar="X", help="cap the art zoom (0 = unlimited)")
    ap.add_argument("--no-eggs", action="store_true", help="never swap in easter-egg scenes on huge terminals")
    ap.add_argument("--egg", metavar="SCENE", help="force this scene as the easter egg (for testing)")
    ap.add_argument("--panel", action="append", default=[], metavar="PANEL.KEY=VALUE",
                    help="override an option on any panel, e.g. --panel info.valign=top")
    ap.add_argument("--once", action="store_true", help="draw one frame and exit")
    ap.add_argument("--greet", nargs="?", type=greet_seconds, const=4.0, metavar="SECONDS",
                    help="for shell startup files: play briefly (default 4 seconds); what you type goes to the shell")
    ap.add_argument("--draw", metavar="NAME", help="draw your own animation in the browser, or change one you made")
    ap.add_argument("--new-scene", metavar="NAME", help="create a starter scene you can edit (in ~/.config/animated-fetch/scenes)")
    ap.add_argument("--new-config", nargs="?", const="", metavar="PATH",
                    help="write a starter config (default: ~/.config/animated-fetch/config.toml)")
    ap.add_argument("--list", action="store_true", help="list available scenes and logos")
    ap.add_argument("--doctor", action="store_true", help="report available providers, media backends and config")
    ap.add_argument("--completions", choices=["bash", "zsh", "fish"], metavar="SHELL",
                    help="print a shell completion script (bash, zsh, fish)")
    ap.add_argument("--man", action="store_true", help="print the man page (roff)")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--version", action="version", version=f"animated-fetch {__version__}")
    return ap.parse_args(argv)


def broken_drawings() -> list[str]:
    from .drawing import DrawingError, find_drawings, load
    errors = []
    for path in find_drawings().values():
        try:
            load(path)
        except DrawingError as exc:
            errors.append(str(exc))
    return errors


def doctor(args: argparse.Namespace) -> int:
    """Print a short diagnostic report without starting the animation."""
    from .config import LOCAL_PATH, find_config, from_dict, load_file
    from .graphics import decide
    try:
        path = find_config(args.config)
        cfg = from_dict(load_file(path) if path is not None else {})    # validate what would be loaded
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"animated-fetch: {exc}", file=sys.stderr)
        return 2
    print(f"animated-fetch {__version__}")
    print(f"config: {path if path else '(none - using defaults)'}")
    if args.config is None and os.path.isfile(LOCAL_PATH):
        print(f"./{LOCAL_PATH}: ignored (load it with --config {LOCAL_PATH})")
    used, reason = decide(args.images or cfg.images, args.color or cfg.color,
                          bool(args.no_color or os.environ.get("NO_COLOR")), os.environ)
    size = cfg.pixel_size if args.pixel_size is None else args.pixel_size
    if used and size:
        used, reason = False, f"pixel size is {size}"
    print(f"images: {'on' if used else 'off'} ({reason})")
    for tool in ("fastfetch", "neofetch", "ffmpeg", "ffprobe"):
        found = shutil.which(tool)
        print(f"{tool}: {found if found else 'not found'}")
    for module, extra in (("PIL", "media"), ("rich", "code")):
        present = importlib.util.find_spec(module) is not None
        print(f"{module}: {'available' if present else f'missing (pip install animated-fetch[{extra}])'}")
    from .logos import available_logos
    from .scene import available_scenes
    print(f"scenes: {len(available_scenes())}   logos: {len(available_logos())}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    if args.new_config is not None:
        from pathlib import Path

        from .config import config_path
        target = args.new_config or args.config or config_path()
        path = Path(target).expanduser()
        if path.exists():
            print(f"animated-fetch: {path} already exists", file=sys.stderr)
            return 2
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(CONFIG_TEMPLATE, encoding="utf-8")
        except OSError as exc:
            print(f"animated-fetch: {exc}", file=sys.stderr)
            return 2
        print(f"created {path}\ntry it:  animated-fetch --config {path}")
        return 0
    if args.completions:
        from .completions import completion_script
        print(completion_script(args.completions), end="")
        return 0
    if args.man:
        from pathlib import Path
        page = Path(__file__).with_name("man") / "animated-fetch.1"
        try:
            sys.stdout.write(page.read_text(encoding="utf-8"))
        except OSError as exc:
            print(f"animated-fetch: {exc}", file=sys.stderr)
            return 2
        return 0
    if args.draw is not None:
        from .draw.server import run
        try:
            return run(args.draw)
        except (ValueError, OSError) as exc:
            print(f"animated-fetch: {exc}", file=sys.stderr)
            return 2
    if args.new_scene:
        from .scene import create_scene_file
        try:
            path = create_scene_file(args.new_scene)
        except ValueError as exc:
            print(f"animated-fetch: {exc}", file=sys.stderr)
            return 2
        print(f"created {path}\ntry it:  animated-fetch --art {args.new_scene}")
        return 0
    if args.list:
        from .logos import PLUGIN_ERRORS as LOGO_ERRORS
        from .logos import available_logos
        from .scene import PLUGIN_ERRORS as SCENE_ERRORS
        from .scene import available_scenes, scene_info
        print("scenes:")
        names = available_scenes()
        width = max((len(n) for n in names), default=0)
        for name in names:
            meta = scene_info(name)
            line = f"  {name:<{width}}  {meta['description']}".rstrip()
            print(line)
            if meta["options"]:
                option_text = ", ".join(
                    f"{key} ({hint})" if hint else key for key, hint in meta["options"].items()
                )
                print(f"  {' ' * width}  options: {option_text}")
        print("logos:", ", ".join(available_logos()))
        for err in [*SCENE_ERRORS, *LOGO_ERRORS, *broken_drawings()]:
            print("warning:", err, file=sys.stderr)
        return 0

    if args.doctor:
        return doctor(args)

    greet = None if args.once else args.greet
    if greet is not None and not on_terminal():
        return 0        # a shell file sourced by scp or a script: stay silent

    opts: dict[str, Any] = {}
    for item in args.opt:
        if "=" not in item:
            print(f"animated-fetch: -o expects KEY=VALUE, got {item!r}", file=sys.stderr)
            return 2
        key, value = item.split("=", 1)
        opts[key] = coerce(value)
    panel_overrides: dict[str, dict[str, Any]] = {}
    for item in args.panel:
        panel_name, dot, assignment = item.partition(".")
        if not dot or "=" not in assignment:
            print(f"animated-fetch: --panel expects PANEL.KEY=VALUE, got {item!r}", file=sys.stderr)
            return 2
        key, value = assignment.split("=", 1)
        if not panel_name or not key:
            print(f"animated-fetch: --panel expects PANEL.KEY=VALUE, got {item!r}", file=sys.stderr)
            return 2
        panel_overrides.setdefault(panel_name, {})[key] = coerce(value)
    try:
        from .config import from_dict, load_file
        from .graphics import decide
        from .panels.factory import build_panel
        cfg = from_dict(load_file(args.config))
        for key in ("fps", "gap", "color", "images", "pixel_size"):
            if getattr(args, key) is not None:
                setattr(cfg, key, getattr(args, key))
        cfg.debug, cfg.once = args.debug, args.once
        if args.fastfetch_config:
            cfg.fastfetch_config = args.fastfetch_config
        if args.art:
            cfg.panels["art"] = art_spec(args.art, opts)
        elif opts:
            cfg.panels["art"].update(opts)
        art = cfg.panels.get("art", {})
        if args.legacy_size and args.legacy_size != "auto" and not args.art:
            cfg.panels["art"] = {"type": "mug-classic", "profile": args.legacy_size}
        if art.get("type", "scene") == "scene":
            if args.no_eggs:
                cfg.panels["art"]["eggs"] = False
            if args.max_scale is not None:
                cfg.panels["art"]["max_scale"] = args.max_scale or None
            if args.egg:
                cfg.panels["art"]["force_egg"] = args.egg
        for panel_name, overrides in panel_overrides.items():
            if panel_name not in cfg.panels:
                configured = ", ".join(sorted(cfg.panels)) or "(none)"
                raise ValueError(f"unknown panel {panel_name!r}; configured: {configured}")
            cfg.panels[panel_name].update(overrides)
        chain = build_chain(cfg, args.info)
        panels = {name: build_panel(spec, chain, cfg.color, cfg.pixel_size) for name, spec in cfg.panels.items()}
        no_color = bool(args.no_color or os.environ.get("NO_COLOR"))
        app_cls: Any = globals().get("App")
        if app_cls is None:
            from .app import App
            app_cls = App
        app = app_cls(panels, cfg.layout, cfg.gap, cfg.fps, cfg.once, cfg.debug, chain.errors,
                      no_color=no_color, greet=greet,
                      images=decide(cfg.images, cfg.color, no_color, os.environ)[0])
    except (ValueError, RuntimeError, FileNotFoundError, OSError) as exc:
        print(f"animated-fetch: {exc}", file=sys.stderr)
        return 2
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
