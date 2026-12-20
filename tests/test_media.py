import pytest

pytest.importorskip("PIL")
from PIL import Image

from animated_fetch.frame import Size
from animated_fetch.panels.base import RenderContext
from animated_fetch.panels.media import MediaPanel


def make_gif(path):
    frames = [Image.new("RGBA", (16, 8), c) for c in ((255, 0, 0, 255), (0, 255, 0, 255))]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)


def test_gif_plays_and_fits(tmp_path):
    path = tmp_path / "a.gif"
    make_gif(path)
    panel = MediaPanel(str(path), color="truecolor")
    pref = panel.preferred_size(Size(32, 10))
    assert pref.columns == 32 and pref.rows == 8
    f0 = panel.render(Size(32, 10), RenderContext(0, 0.01, 10))
    f1 = panel.render(Size(32, 10), RenderContext(0, 0.15, 10))
    assert f0.lines != f1.lines and len(f0.lines) == 10


def test_png_transparency(tmp_path):
    path = tmp_path / "a.png"
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(path)
    frame = MediaPanel(str(path)).render(Size(8, 4), RenderContext(0, 0, 10))
    assert all(line.strip() == "" or "\x1b" in line for line in frame.lines)


def test_preview_exports_png_and_gif(tmp_path):
    from animated_fetch.preview import main
    main(["mug", "-o", str(tmp_path / "m.png"), "--cols", "30", "--rows", "16"])
    main(["water-tank", "-o", str(tmp_path / "t.gif"), "--cols", "40", "--rows", "20", "--frames", "4"])
    assert (tmp_path / "m.png").stat().st_size > 0 and (tmp_path / "t.gif").stat().st_size > 0


def test_video_plays_when_ffmpeg_exists(tmp_path):
    import shutil
    import subprocess
    import time
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=64x36:rate=10:duration=2",
                    str(video)], check=True)
    panel = MediaPanel(str(video), color="truecolor")
    try:
        seen = set()
        for k in range(8):
            seen.add(tuple(panel.render(Size(32, 10), RenderContext(k, k / 10, 10)).lines))
            time.sleep(0.12)
        assert len(seen) > 2
    finally:
        panel.stop()


def test_media_panel_logo_badge_can_be_added_and_removed(tmp_path):
    path = tmp_path / "plain.png"
    Image.new("RGBA", (32, 32), (30, 30, 30, 255)).save(path)

    def lines(logo):
        panel = MediaPanel(str(path), color="truecolor", logo=logo)
        return panel.render(Size(32, 16), RenderContext(0, 0, 10)).lines

    plain, python = lines("none"), lines("python")
    assert plain != python
    with pytest.raises(ValueError, match="available"):
        MediaPanel(str(path), logo="nope")


def test_media_light_logo_badge_gets_a_readable_backing(tmp_path):
    from animated_fetch.canvas import Bitmap

    path = tmp_path / "light.png"
    Image.new("RGBA", (32, 32), (240, 240, 240, 255)).save(path)
    light = Bitmap([[(215, 215, 215)] * 8 for _ in range(8)])
    panel = MediaPanel(str(path), color="truecolor", logo=light)
    rows = [[(240, 240, 240)] * 16 for _ in range(16)]
    out = panel._overlay_logo([list(r) for r in rows], 16, 16)
    assert sum(1 for row in out for c in row if c is not None and sum(c) < 240) > 10


def test_video_respects_portrait_aspect_when_ffmpeg_exists(tmp_path):
    import shutil
    import subprocess

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    video = tmp_path / "portrait.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=60x120:rate=10:duration=1", str(video)], check=True)
    panel = MediaPanel(str(video), color="truecolor")
    try:
        pref = panel.preferred_size(Size(80, 30))
        pixel_aspect = pref.columns / (pref.rows * 2)
        assert pixel_aspect == pytest.approx(0.5, rel=0.12)
    finally:
        panel.stop()
