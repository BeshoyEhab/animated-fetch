"""Golden frame snapshots for built-in scenes.

Run ``UPDATE_SNAPSHOTS=1 python -m pytest tests/test_snapshots.py`` after an
intentional visual change, then review the snapshot diff before committing it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from animated_fetch.frame import Size
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.scene import ScenePanel

SNAPSHOTS = Path(__file__).resolve().parent / "snapshots"

CASES = [
    ("mug-side", "mug", {"view": "side", "logo": "python", "seed": 7}, 40, 20, 30),
    ("mug-top", "mug", {"view": "top", "logo": "python", "seed": 7}, 40, 20, 30),
    ("water-tank", "water-tank", {"logo": "python", "seed": 7}, 40, 20, 30),
]


def _frame(name: str, scene: str, options: dict, cols: int, rows: int, tick: int) -> dict:
    panel = ScenePanel(scene, eggs=False, max_scale=None, color="truecolor", **options)
    frame = panel.render(Size(cols, rows), RenderContext(tick, tick / 10, 10))
    return {"scene": scene, "options": options, "cols": cols, "rows": rows,
            "tick": tick, "lines": frame.lines}


@pytest.mark.parametrize("name,scene,options,cols,rows,tick", CASES, ids=[c[0] for c in CASES])
def test_builtin_scene_matches_golden_frame(name, scene, options, cols, rows, tick):
    actual = _frame(name, scene, options, cols, rows, tick)
    path = SNAPSHOTS / f"{name}.json"
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
    assert path.exists(), f"missing golden snapshot {path}; run UPDATE_SNAPSHOTS=1 pytest"
    expected = json.loads(path.read_text(encoding="utf-8"))
    assert actual == expected
