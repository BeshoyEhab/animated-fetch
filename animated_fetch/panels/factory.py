"""Build a panel from a config table: {type = "scene", scene = "mug", view = "top"}."""

from __future__ import annotations

from ..config import check_pixel_size
from ..providers.base import ProviderChain
from .base import Panel


def build_panel(spec: dict, info: ProviderChain, color: str = "auto", pixel_size: int = 0) -> Panel:
    spec = dict(spec)
    kind = spec.pop("type", "scene")
    if kind in ("scene", "media"):
        spec["pixel_size"] = check_pixel_size(spec.get("pixel_size", pixel_size))
    try:
        if kind == "scene":
            from .scene import ScenePanel
            return ScenePanel(color=color, **spec)
        if kind == "info":
            from .info import InfoPanel
            return InfoPanel(info, **spec)
        if kind == "command":
            from .command import CommandPanel
            return CommandPanel(**spec)
        if kind == "media":
            from .media import MediaPanel
            return MediaPanel(color=color, **spec)
        if kind == "mug-classic":
            from .mug import MugPanel
            return MugPanel(**spec)
        if kind == "code":
            from .code import CodePanel
            return CodePanel(**spec)
    except TypeError as exc:
        raise ValueError(f"panel {kind!r}: {exc}") from None
    raise ValueError(f"unknown panel type {kind!r} (scene, info, command, media, mug-classic, code)")
