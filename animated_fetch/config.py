"""Config: defaults <- ~/.config/animated-fetch/config.toml (or --config) <- command line."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field

DEFAULT_PATH = "~/.config/animated-fetch/config.toml"


@dataclass
class AppConfig:
    fps: int = 10
    gap: int = 3
    color: str = "auto"
    debug: bool = False
    once: bool = False
    providers: list[str] = field(default_factory=lambda: ["fastfetch", "neofetch", "builtin"])
    fastfetch_config: str | None = None
    panels: dict[str, dict] = field(default_factory=lambda: {
        "art": {"type": "scene", "scene": "mug"},
        "info": {"type": "info"},
    })
    layout: dict | None = None  # None -> "art beside info" auto layout


def load_file(path: str | None) -> dict:
    explicit = path is not None
    path = os.path.expanduser(path or DEFAULT_PATH)
    if not os.path.exists(path):
        if explicit:
            raise FileNotFoundError(f"config file not found: {path}")
        return {}
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def from_dict(data: dict) -> AppConfig:
    cfg = AppConfig()
    for key in ("fps", "gap", "color", "debug"):
        if key in data:
            setattr(cfg, key, data[key])
    info = data.get("info", {})
    cfg.providers = info.get("providers", cfg.providers)
    cfg.fastfetch_config = info.get("fastfetch_config", cfg.fastfetch_config)
    if "panels" in data:
        cfg.panels = {name: dict(spec) for name, spec in data["panels"].items()}
    cfg.layout = data.get("layout")
    return cfg
