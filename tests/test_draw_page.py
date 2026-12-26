"""The drawing page: its logic runs under Node, and it must stay self-contained."""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from animated_fetch import drawing
from animated_fetch.drawing import Drawing
from animated_fetch.scenes.drawing import reduce_frame

WEB = Path(drawing.__file__).parent / "draw" / "web"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")


@needs_node
def test_page_logic():
    done = subprocess.run(["node", "--test", str(Path(__file__).with_name("model.test.mjs"))],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr


@needs_node
def test_page_and_player_agree():
    """What the page writes is a valid file, and its preview matches the terminal."""
    rng = random.Random(4)
    frame = bytes(rng.choice((0, 0, 0, 1, 2, 3)) for _ in range(48 * 48))
    d = Drawing(48, 48, 8, ((1, 2, 3), (40, 50, 60), (255, 255, 255)), (frame,))
    script = f"""
        import {{ fromJSON, toJSON, reduceFrame }} from {json.dumps((WEB / 'model.js').as_uri())};
        const d = fromJSON({drawing.dump(d).decode()});
        const sizes = [10, 23, 46, 48, 100];
        console.log(JSON.stringify([toJSON(d), sizes.map((n) => [...reduceFrame(d.frames[0], 48, 48, n, n)])]));
    """
    done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    doc, small = json.loads(done.stdout)
    assert drawing.parse(json.dumps(doc).encode()) == d
    assert small == [list(reduce_frame(frame, 48, 48, n, n)) for n in (10, 23, 46, 48, 100)]


def test_page_is_self_contained():
    assert sorted(p.name for p in WEB.iterdir()) == ["editor.css", "editor.js", "index.html", "model.js"]
    for path in WEB.iterdir():
        assert not re.search(r"https?://", path.read_text(encoding="utf-8")), path.name
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<style|\sstyle=|\son\w+=|<script(?![^>]*\ssrc=)", html)     # the page blocks inline code
