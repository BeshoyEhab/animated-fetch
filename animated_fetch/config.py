"""Config: defaults <- user config (XDG) or --config <- command line."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field

DEFAULT_PATH = "~/.config/animated-fetch/config.toml"
LOCAL_PATH = "neural.toml"  # old auto-loaded name; now only read through --config
ALLOWED_TOP = {"fps", "gap", "color", "images", "pixel_size", "debug", "info", "panels", "layout"}
ALLOWED_INFO = {"providers", "fastfetch_config"}
COLOR_MODES = ("auto", "truecolor", "256")
IMAGE_MODES = ("auto", "kitty", "off")


@dataclass
class AppConfig:
    fps: int = 10
    gap: int = 3
    color: str = "auto"
    images: str = "auto"
    pixel_size: int = 0     # 0: as sharp as the terminal allows
    debug: bool = False
    once: bool = False
    providers: list[str] = field(default_factory=lambda: ["fastfetch", "neofetch", "builtin"])
    fastfetch_config: str | None = None
    panels: dict[str, dict] = field(default_factory=lambda: {
        "art": {"type": "scene", "scene": "mug"},
        "info": {"type": "info"},
    })
    layout: dict | None = None  # None -> "art beside info" auto layout


def config_path() -> str:
    """Path of the user config file (honours XDG_CONFIG_HOME)."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return os.path.join(os.path.expanduser(xdg), "animated-fetch", "config.toml")
    return os.path.expanduser(DEFAULT_PATH)


def find_config(path: str | None = None) -> str | None:
    """Search order: --config, XDG config. None when no file exists.

    The current folder is never searched: a config can run commands, so opening a
    terminal in an untrusted folder must not load one.
    """
    if path is not None:
        path = os.path.expanduser(path)
        if not os.path.exists(path):
            raise FileNotFoundError(f"config file not found: {path}")
        return path
    user = config_path()
    if os.path.exists(user):
        return user
    return None


def load_file(path: str | None) -> dict:
    found = find_config(path)
    if found is None:
        return {}
    try:
        with open(found, "rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{found}: invalid TOML ({exc})") from None
    if not isinstance(data, dict):
        raise ValueError(f"{found}: config must be a TOML table")
    return data


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def check_pixel_size(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("pixel_size must be an integer >= 0")
    return value


def from_dict(data: dict) -> AppConfig:
    if not isinstance(data, dict):
        raise ValueError("config must be a TOML table")
    unknown = sorted(set(data) - ALLOWED_TOP)
    if unknown:
        raise ValueError(f"unknown config key(s): {', '.join(unknown)}")
    cfg = AppConfig()
    if "fps" in data:
        value = data["fps"]
        if not _is_int(value) or value < 1:
            raise ValueError("fps must be an integer >= 1")
        cfg.fps = value
    if "gap" in data:
        value = data["gap"]
        if not _is_int(value) or value < 0:
            raise ValueError("gap must be an integer >= 0")
        cfg.gap = value
    if "color" in data:
        value = data["color"]
        if value not in COLOR_MODES:
            raise ValueError(f"color must be one of: {', '.join(COLOR_MODES)}")
        cfg.color = value
    if "images" in data:
        value = data["images"]
        if value not in IMAGE_MODES:
            raise ValueError(f"images must be one of: {', '.join(IMAGE_MODES)}")
        cfg.images = value
    if "pixel_size" in data:
        cfg.pixel_size = check_pixel_size(data["pixel_size"])
    if "debug" in data:
        value = data["debug"]
        if not isinstance(value, bool):
            raise ValueError("debug must be true or false")
        cfg.debug = value

    info = data.get("info", {})
    if not isinstance(info, dict):
        raise ValueError("info must be a table")
    unknown_info = sorted(set(info) - ALLOWED_INFO)
    if unknown_info:
        raise ValueError(f"unknown [info] key(s): {', '.join(unknown_info)}")
    if "providers" in info:
        providers = info["providers"]
        if not isinstance(providers, list) or not all(isinstance(p, str) and p for p in providers):
            raise ValueError("info.providers must be a list of provider names")
        cfg.providers = list(providers)
    if "fastfetch_config" in info:
        value = info["fastfetch_config"]
        if value is not None and not isinstance(value, str):
            raise ValueError("info.fastfetch_config must be a path string")
        cfg.fastfetch_config = value

    if "panels" in data:
        panels = data["panels"]
        if not isinstance(panels, dict):
            raise ValueError("panels must be a table of panel specs")
        cfg.panels = {}
        for name, spec in panels.items():
            if not isinstance(name, str) or not name:
                raise ValueError("panel names must be non-empty strings")
            if not isinstance(spec, dict):
                raise ValueError(f"panel {name!r} must be a table")
            kind = spec.get("type", "scene")
            if not isinstance(kind, str):
                raise ValueError(f"panel {name!r}: type must be a string")
            cfg.panels[name] = dict(spec)
    if "layout" in data:
        layout = data["layout"]
        if not isinstance(layout, dict):
            raise ValueError("layout must be a table")
        cfg.layout = layout
    return cfg
