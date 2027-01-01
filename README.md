# animated-fetch

[![CI](https://github.com/BeshoyEhab/animated-fetch/actions/workflows/ci.yml/badge.svg)](https://github.com/BeshoyEhab/animated-fetch/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/animated-fetch?color=blue&logo=pypi&logoColor=white)](https://pypi.org/project/animated-fetch/)

A framework for **animated terminal art** next to your `fastfetch` / `neofetch` output.
The art can be a vector **scene** (drawn at any size), an **image / GIF / video**, or the live output of a **command**.
The Python mug is just the built-in example scene.

| side | angled | top (latte art) | water tank (easter egg) |
|---|---|---|---|
| ![](https://raw.githubusercontent.com/BeshoyEhab/animated-fetch/main/previews/mug-side.gif) | ![](https://raw.githubusercontent.com/BeshoyEhab/animated-fetch/main/previews/mug-angled.gif) | ![](https://raw.githubusercontent.com/BeshoyEhab/animated-fetch/main/previews/mug-top.gif) | ![](https://raw.githubusercontent.com/BeshoyEhab/animated-fetch/main/previews/water-tank.gif) |

## Install

```bash
pipx install animated-fetch
pipx inject animated-fetch animated-fetch-gallery   # optional extra scenes

# or inside a virtualenv
pip install animated-fetch
pip install 'animated-fetch[media]'   # + Pillow for images/GIFs (video also needs the ffmpeg binary)
pip install 'animated-fetch[code]'    # + rich for syntax-highlighted source-code panels
animated-fetch                        # or: python neural.py   (old entry point still works)
```

From a checkout, use `pip install -e '.[dev,unicode]'` and run the tests with `pytest`.

### Run it in every new terminal

Add one line to your shell's startup file:

```bash
animated-fetch --greet        # ~/.bashrc or ~/.zshrc
```

```fish
status is-interactive; and animated-fetch --greet        # ~/.config/fish/config.fish
```

`--greet` plays for 4 seconds (`--greet 2.5` changes that). Any key ends it early, and everything you type goes to
your shell. It prints nothing when there is no terminal, so `scp` and scripts are not affected.

### Sharp images in Kitty

In [Kitty](https://sw.kovidgoyal.net/kitty/) 0.28 or newer, scenes, pictures, GIFs and video are drawn as real images
instead of colored text blocks, if you ask for it. Text is the default everywhere, and tmux and pipes always use it.

```bash
animated-fetch --images auto     # or images = "auto" in the config: real images in Kitty, text elsewhere
animated-fetch --images kitty    # try images in another terminal that supports Kitty's Unicode placeholders
```

For a pixel art look in any terminal, choose how many columns wide each pixel is:

```bash
animated-fetch --pixel-size 2    # or pixel_size = 2 in the config; 0 turns it off
```

Sharp scenes use more CPU. If frames take too long, the detail drops by itself to keep the animation smooth.

## Demo

`asciinema play demo/demo.cast` replays the 80x24 recording. Re-record with `scripts/record-demo.sh`.

## Use it

```bash
animated-fetch --list                                   # scenes with descriptions/options, and logos
animated-fetch --art mug -o view=top                    # camera above the cup
animated-fetch --panel info.wrap=false                  # override an option on any panel
animated-fetch --new-config                             # write a starter config (never overwrites)
animated-fetch --completions bash                       # completion script: bash | zsh | fish
animated-fetch --man                                    # print the man page (roff)
animated-fetch --art mug -o logo=none -o steam=false    # bare mug
animated-fetch --art mug -o steam=true                  # solid gray steam
animated-fetch --art mug -o logo=rust                   # any registered logo
animated-fetch --art ~/loop.gif                         # any GIF / PNG / JPG
animated-fetch --art ~/clip.mp4                         # video (ffmpeg)
animated-fetch --art 'cmd:cmatrix -b'                   # a command's live output (cmatrix!)
animated-fetch --config examples/cmatrix.toml           # cmatrix beside system info
animated-fetch --config examples/cmatrix-mug.toml       # mug + cmatrix + system info
animated-fetch --info 'echo hello'                      # custom info text
animated-fetch --egg water-tank --max-scale 0           # force the easter egg / unlimited zoom
animated-fetch --once                                   # draw one frame and exit
animated-fetch --greet                                  # short startup animation, for your shell rc
animated-fetch --doctor                                 # check config, providers and backends
animated-fetch --no-color                               # strip ANSI colors (or set NO_COLOR=1)
python -m animated_fetch --once                         # module entry point
```

Install **animated-fetch-gallery** to get more scenes (language-logo mugs, OS logos, Asteroids, Pac-Man).

## The steam, and why the mug has three views

The wavy lines above the mug are **steam** from the coffee (a small particle simulation, not a drawing).
A real camera sees only one of two things:

* **Side view**: you can't see into the cup, so there is *no coffee surface* and the rim is a flat line. Steam rises above it.
* **Top view**: you look straight down: round rim, round coffee that gently ripples, steam drifting toward you, and the logo becomes **latte art** that follows the liquid (the only place a logo is visible from above).
* **Angled**: the in-between: elliptical rim, coffee visible with soft rocking ripples and moving highlights, steam rising.

`-o view=side|angled|top` chooses. (The old hand-drawn sprite showed a dark band at the rim, which mixed both views; it is still available as `--art mug-classic`.)

### See-through steam

The steam is white with four levels of transparency, so your background shows through:

* **Text:** terminal cells cannot be see-through, so it uses the shade characters `░▒▓█`.
* **Images in Kitty:** real transparency.
* **Saved files:** `.webp` and `.png` keep real transparency. GIF has none, so it gets a fine dot pattern.

```bash
python -m animated_fetch.preview mug -o mug.webp --loop --bg transparent
```

White steam is hard to see on a white background. `-o steam=true` (or `steam = true` in the config) makes it solid gray.

## Logo or no logo

Every scene, image/GIF/video and `mug-classic` accepts `-o logo=<name>` or `-o logo=none` (`animated-fetch --list` shows all registered logos).
Scenes with a natural surface place the logo on the object itself (mug body or latte art, water-tank emblem, comet head, spinning OS logo); other scenes draw it as a dim backdrop behind the action. The gallery adds a big fiery `comet` scene sized around its logo.

## Dynamic size

Scenes are drawn in *world units* onto a canvas that matches the terminal, so the same code gives a 20-column mug or a 100-column one.
Scenes simulate at 10 Hz and frames rendered at a higher `fps` are interpolated between simulation ticks; a scene can set `sim_hz = 20` to override its rate, and resizing the terminal keeps the scene's state instead of restarting it. Scene and easter-egg changes crossfade over a short transition.
By default zoom stays modest on ordinary terminals and **grows with terminal height**, so big monitors get a huge mug (`--max-scale X` caps it, `0` removes the cap).
On huge terminals (art area >= 160 x 64 cells) there is a 15 % chance per session that the mug turns into the **water tank** easter egg. Eggs are art-specific: the water tank only replaces the mug (never Pac-Man, Comet, etc.); rules live in `panels/scene.py` (`DEFAULT_EGGS`, with an optional `art=` scope); `--no-eggs` turns them off.

## Write your own scene (about 15 lines)

```python
from animated_fetch.scene import Scene, register_scene

@register_scene("bouncer")
class Bouncer(Scene):
    width, height = 40.0, 20.0           # world units; any aspect ratio

    def reset(self):
        self.x, self.vx = 5.0, 0.6

    def step(self, tick):                 # called 10 times per second
        self.x += self.vx
        if not 3 < self.x < 37:
            self.vx = -self.vx

    def draw(self, cv, tick):             # cv: Canvas in world units
        cv.ellipse(self.x, 10, 3, 3, (255, 120, 60))
        cv.rect(0, 18, 40, 1, (90, 90, 90))
```

Canvas primitives: `rect`, `ellipse`, `poly`, `line`, `sector` (pac-man wedges), `glow` (soft alpha), `bitmap`, and `ERASE` to cut holes.
A fill is an `(r, g, b)` tuple or a shader `f(u, v) -> color` for gradients. Try it without a terminal:

```bash
python -m animated_fetch.preview bouncer -o bouncer.gif --frames 60
```

For a GIF that restarts without a visible jump, use `--loop`, with an even number of frames if you want a specific length:

```bash
python -m animated_fetch.preview mug -o mug.gif --loop                       # 112 frames, 11.2 seconds
python -m animated_fetch.preview mug -o mug.gif --loop 280 --bg transparent  # longer, no background box
python -m animated_fetch.preview mug -o mug.gif --loop --seeds 12 77         # different steam
```

It warns when a length makes the shine or ripples jump. Scenes that never return to an earlier state cannot loop.

### Share scenes and logos as a package

```toml
[project.entry-points."animated_fetch.scenes"]
bouncer = "mypkg.scenes:Bouncer"

[project.entry-points."animated_fetch.logos"]
mylogo = "mypkg.logos:make_logo"      # returns a canvas.Bitmap
```

A scene or logo plugin that crashes on import is skipped with a warning in `--list`; it never breaks your prompt.

## Keys

In an interactive terminal: `space` (or `p`) pauses/resumes, `n` switches to the next scene (crossfaded),
`s` saves the current frame to `animated-fetch-<timestamp>.ansi` in the working directory, and `?` (or `h`)
toggles the key hints. `q`, Esc, or any other key quits, as before. Non-interactive `--once` output is unaffected.
These keys are off with `--greet`.

## Config (`~/.config/animated-fetch/config.toml`)

Every setting, with troubleshooting and known limits, is in the
[configuration guide](https://github.com/BeshoyEhab/animated-fetch/blob/main/docs/configuration.md).

```toml
fps = 10
gap = 3

[info]
providers = ["fastfetch", "neofetch", "builtin"]    # first one that works wins
fastfetch_config = "~/.config/fastfetch/neo.jsonc"

[panels.art]
type = "scene"          # scene | media | command | code | mug-classic
scene = "mug"
view = "side"
logo = "python"

# A source-code panel (optional: `pip install 'animated-fetch[code]'` adds rich highlighting)
[panels.code]
type = "code"
path = "~/src/app.py"
language = "python"
start_line = 1
end_line = 40
refresh = 1.0           # reload when the file's mtime changes
```

A `neural.toml` in the current folder is not loaded automatically, because a config can run commands;
use `--config neural.toml`.

Ready-to-edit configs live in `examples/` (`image.toml`, `command.toml`, `cmatrix.toml`,
`cmatrix-mug.toml`, `dashboard.toml`). `animated-fetch --new-config` writes a commented starter file.
Any option on any configured panel can be overridden from the command line with
`--panel PANEL.KEY=VALUE` (repeatable), e.g. `--panel info.wrap=false` or `--panel code.end_line=20`.
Info lines soft-wrap to the available width instead of being clipped; set `wrap = false` on the
`[panels.info]` table to keep single-line clipping.
Streamed commands render into a small ANSI screen, so
full-screen tools like `cmatrix` keep their colors and cursor layout; use `timeout = 0` to let a
never-ending command run until you quit.
Dashboards: add more panels and a `[layout]` tree (`rows` / `columns` / `panel`, see `layout.py`).
The man page ships as `man/animated-fetch.1` (also printable with `--man`); shell completions are
built in via `--completions bash|zsh|fish`.

## Layout of the code

```
canvas.py   resolution-independent pixels + half-block renderer
graphics.py real images in Kitty
drawing.py  drawing files       gif.py     GIF export        draw/      drawing page and its server
scene.py    Scene base class, registry, entry-point loading
steam.py    steam physics        logos.py   logo registry
scenes/     mug, water-tank      panels/    scene, media, command, code, info, mug-classic
providers/  fastfetch, neofetch, builtin, command     app.py  frame loop     cli.py  CLI
```

`pytest` runs everything (needs Pillow; one test uses ffmpeg if present).
`animated-fetch --doctor` shows which providers, config file and optional backends are active;
`--no-color` (or `NO_COLOR=1`) strips ANSI output, and SIGTERM/SIGHUP restore the terminal.
Resizing the terminal redraws in place rather than clearing the screen.

## Make your own animation

### Draw it

No programming needed:

```bash
animated-fetch --draw my-cat     # opens a drawing page in your browser
animated-fetch --art my-cat      # play it
```

![The drawing page](https://raw.githubusercontent.com/BeshoyEhab/animated-fetch/main/previews/draw.png)

Draw a picture, copy it, change it a little, and repeat. Start from a blank grid or an example; the preview shows how it
will look in your terminal. It saves by itself, and `--draw my-cat` opens it again. The page runs only on your computer.

To share a drawing, send the file `~/.config/animated-fetch/scenes/my-cat.drawing.json`. The other person opens it from
the start screen of `--draw`. **Export GIF** makes a GIF for anywhere else.

### Program it

For movement a flipbook cannot do. No packaging needed:

```bash
animated-fetch --new-scene my-ball     # writes ~/.config/animated-fetch/scenes/my_ball.py
$EDITOR ~/.config/animated-fetch/scenes/my_ball.py
animated-fetch --art my-ball           # run it
```

A scene is one class with three methods: `reset()` (starting state), `step(tick)` (move things, 10x per second;
set `sim_hz` on the class to change the rate) and `draw(cv, tick)` (paint with `cv.rect`, `cv.ellipse`, `cv.poly`, `cv.line`, `cv.glow`, `cv.bitmap`).
Every `*.py` file in that folder is loaded at startup; a mistake in one is reported by `--list` and never breaks
your prompt. Set `$ANIMATED_FETCH_SCENES` to use another folder.
