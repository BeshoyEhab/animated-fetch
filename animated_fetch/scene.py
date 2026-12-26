"""Scenes: animated drawings that know nothing about terminals.

A scene declares a world size and draws itself onto a Canvas. It advances on a
fixed 10 Hz simulation clock (`step`, overridable per scene with ``sim_hz``),
no matter how fast frames are drawn.
Third-party packages register scenes through the ``animated_fetch.scenes``
entry-point group (see the animated-fetch-gallery repo).
"""

from __future__ import annotations

import importlib.util
import inspect
import math
import os
import re
from collections.abc import Callable, Mapping
from importlib import metadata
from pathlib import Path
from typing import ClassVar

from .canvas import Canvas

SIM_HZ = 10
USER_SCENES_DIR = "~/.config/animated-fetch/scenes"   # override with $ANIMATED_FETCH_SCENES

TEMPLATE = '''"""{name}: my first animated-fetch scene."""

import math

from animated_fetch.canvas import Canvas
from animated_fetch.scene import Scene, register_scene


class {cls}(Scene):
    # Your drawing space. Think of it as a small canvas of width x height units;
    # animated-fetch scales it to fit the terminal for you.
    width, height = 40.0, 24.0

    def reset(self) -> None:
        # Called once before the first frame: set up your starting state here.
        self.x = 6.0
        self.vx = 0.7

    def step(self, tick: int) -> None:
        # Called 10 times per second: move things here (no drawing).
        self.x += self.vx
        if not 4.0 < self.x < self.width - 4.0:
            self.vx = -self.vx

    def draw(self, cv: Canvas, tick: int) -> None:
        # Called every frame: draw the current state. Colours are (r, g, b).
        bob = math.sin(tick / 3) * 1.5
        cv.rect(0, self.height - 3, self.width, 3, (60, 90, 60))                    # ground
        cv.ellipse(self.x, self.height / 2 + bob, 4, 4, (255, 160, 40))            # ball


register_scene("{name}", lambda **opts: {cls}())
'''


def user_scenes_dir() -> Path:
    return Path(os.environ.get("ANIMATED_FETCH_SCENES") or USER_SCENES_DIR).expanduser()


def create_scene_file(name: str) -> Path:
    """Write a starter scene into the user scenes folder and return its path."""
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        raise ValueError("scene names use lowercase letters, digits and dashes, e.g. my-scene")
    path = user_scenes_dir() / f"{name.replace('-', '_')}.py"
    if path.exists():
        raise ValueError(f"{path} already exists")
    path.parent.mkdir(parents=True, exist_ok=True)
    cls = "".join(part.capitalize() for part in name.split("-")) + "Scene"
    path.write_text(TEMPLATE.format(name=name, cls=cls))
    return path


def _load_user_scenes() -> None:
    folder = user_scenes_dir()
    if not folder.is_dir():
        return
    for path in sorted(folder.glob("*.py")):
        if path.name.startswith("_"):
            continue
        before = set(_SCENES)
        try:
            spec = importlib.util.spec_from_file_location(f"animated_fetch_user_{path.stem}", path)
            if spec is None or spec.loader is None:
                raise ImportError(f"cannot load {path}")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except Exception as exc:  # a typo in your scene must not break the prompt
            PLUGIN_ERRORS.append(f"{path.name}: {type(exc).__name__}: {exc}")
            continue
        for name in set(_SCENES) - before:
            _PLUGIN_SCENES.add(name)


def _drawing_factory(name: str, path: Path) -> SceneFactory:
    def factory(**_opts) -> Scene:       # like the starter scene, a drawing has no options of its own
        from . import drawing
        from .scenes.drawing import DrawingScene
        return DrawingScene(drawing.load(path))
    factory.description = f"A drawing (edit it with --draw {name})"  # type: ignore[attr-defined]
    factory.is_drawing = True  # type: ignore[attr-defined]
    return factory


def name_is_taken(name: str) -> bool:
    """Whether a scene that is not a drawing uses this name."""
    load_plugins()
    return name == "mug-classic" or (name in _SCENES and not hasattr(_SCENES[name], "is_drawing"))


def _register_drawings() -> None:
    """Add drawings by file name; each file is only read when its scene is used."""
    from .drawing import find_drawings
    for name, path in find_drawings().items():
        if name in _SCENES:
            PLUGIN_ERRORS.append(f"{path.name}: another scene is already called {name!r}")
            continue
        _SCENES[name] = _drawing_factory(name, path)
        _PLUGIN_SCENES.add(name)


class Scene:
    """Base class. Subclass it, set width/height, implement draw()."""

    width: float = 32.0
    height: float = 32.0
    focus_y: float | None = None  # world y where info text should line up (default: middle)
    min_scale: float = 0.5        # smaller than this -> panel hides the scene
    sim_hz: float | None = None   # optional simulation rate override (default: SIM_HZ)
    blend: bool = True            # fade between simulation steps; off for pixel art
    whole_zoom: bool = False      # only enlarge 2x, 3x...; keeps pixel art even
    description: str = ""         # shown by --list
    options: ClassVar[dict[str, str]] = {}  # option name -> short value hint, shown by --list

    def reset(self) -> None:
        """Called before the first frame and whenever the scene is re-created."""

    def step(self, tick: int) -> None:
        """Advance the simulation by one tick (10 Hz unless ``sim_hz`` overrides it)."""

    def draw(self, cv: Canvas, tick: int) -> None:
        raise NotImplementedError


SceneFactory = Callable[..., Scene]
_SCENES: dict[str, SceneFactory] = {}
_PLUGIN_SCENES: set[str] = set()
PLUGIN_ERRORS: list[str] = []
_loaded = False


def register_scene(name: str, factory: SceneFactory | None = None):
    """Register a scene factory. Works as ``@register_scene("x")`` or a plain call."""
    def deco(fn: SceneFactory) -> SceneFactory:
        _SCENES[name] = fn
        return fn
    return deco(factory) if factory is not None else deco


def load_plugins() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from . import scenes  # noqa: F401  (registers the built-in scenes)
    from .scenes.mug import MugScene
    from .scenes.tank import WaterTankScene
    # modules stay cached if a test replaces the registry; keep built-ins present
    _SCENES.setdefault("mug", MugScene)
    _SCENES.setdefault("water-tank", WaterTankScene)
    for ep in metadata.entry_points(group="animated_fetch.scenes"):
        try:
            factory = ep.load()
        except Exception as exc:  # a broken plugin must not break the prompt
            PLUGIN_ERRORS.append(f"scene plugin {ep.name}: {exc}")
            continue
        if ep.name not in _SCENES:
            _SCENES[ep.name] = factory
            _PLUGIN_SCENES.add(ep.name)
    _load_user_scenes()
    _register_drawings()


def reset_plugins() -> None:
    """Forget entry-point/user scenes and errors so discovery can be retried (used by tests)."""
    global _loaded
    for name in _PLUGIN_SCENES:
        _SCENES.pop(name, None)
    _PLUGIN_SCENES.clear()
    PLUGIN_ERRORS.clear()
    _loaded = False


def available_scenes() -> list[str]:
    load_plugins()
    return sorted(_SCENES)


def _factory_scene_class(factory) -> type[Scene] | None:
    """Find the Scene subclass behind a factory (class, wrapper or plain function)."""
    if isinstance(factory, type) and issubclass(factory, Scene):
        return factory
    for cell in getattr(factory, "__closure__", None) or ():
        try:
            value = cell.cell_contents
        except ValueError:
            continue
        if isinstance(value, type) and issubclass(value, Scene):
            return value
    code = getattr(factory, "__code__", None)
    if code is not None:
        globs = getattr(factory, "__globals__", {})
        for name in code.co_names:
            value = globs.get(name)
            if isinstance(value, type) and issubclass(value, Scene):
                return value
    return None


def _option_hint(param: inspect.Parameter) -> str:
    if param.default is inspect.Parameter.empty:
        return "value" if param.annotation is inspect.Parameter.empty else str(param.annotation)
    default = param.default
    if isinstance(default, bool):
        return "true | false"
    if default is None:
        return "value"
    return f"default: {default}"


def scene_info(name: str) -> dict:
    """Describe a registered scene: ``{name, description, options}`` for ``--list``."""
    load_plugins()
    if name not in _SCENES:
        raise ValueError(f"unknown scene {name!r}; available: {', '.join(sorted(_SCENES))}")
    factory = _SCENES[name]
    cls = _factory_scene_class(factory)
    description = getattr(factory, "description", "") or ""
    options: dict[str, str] = {}
    if cls is not None:
        if not description:
            description = cls.__dict__.get("description", "") or (cls.__dict__.get("__doc__") or "")
        options = dict(cls.__dict__.get("options", {}) or {})
    if not description:
        doc = inspect.getdoc(factory) or ""
        description = doc.splitlines()[0] if doc else ""
    params: Mapping[str, inspect.Parameter]
    if cls is not None:
        try:
            params = inspect.signature(cls.__init__).parameters
        except (TypeError, ValueError):
            params = {}
        for pname, param in params.items():
            if pname == "self" or param.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            if pname not in options:
                hint = _option_hint(param)
                if pname == "seed":
                    hint = "integer"
                options[pname] = hint
    if cls is None:
        try:
            params = inspect.signature(factory).parameters
        except (TypeError, ValueError):
            params = {}
        for pname, param in params.items():
            if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                continue
            options.setdefault(pname, _option_hint(param))
    # every scene can take -o logo=... through the scene panel (surface or backdrop)
    options.setdefault("logo", "logo name or none")
    return {"name": name, "description": description.strip(), "options": options}


def scene_sim_hz(scene: Scene) -> float:
    """Return the simulation rate for *scene* (its own ``sim_hz`` or the default)."""
    value = getattr(scene, "sim_hz", None)
    if value is None:
        return float(SIM_HZ)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError("scene sim_hz must be a positive number")
    return float(value)


def make_scene(name: str, **opts) -> Scene:
    load_plugins()
    try:
        factory = _SCENES[name]
    except KeyError:
        raise ValueError(f"unknown scene {name!r}; available: {', '.join(sorted(_SCENES))}") from None
    try:
        scene = factory(**opts)
    except TypeError as exc:
        raise ValueError(f"scene {name!r}: {exc}") from None
    try:
        scene_sim_hz(scene)
    except ValueError as exc:
        raise ValueError(f"scene {name!r}: {exc}") from None
    scene.reset()
    return scene
