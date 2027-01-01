# Configuration guide

Every setting for `animated-fetch` 0.5. For a quick start, see the [README](../README.md).

## Where settings come from

1. Built-in defaults.
2. A config file: the one given with `--config PATH`, otherwise `~/.config/animated-fetch/config.toml`
   (or `$XDG_CONFIG_HOME/animated-fetch/config.toml`).
3. Command-line options, which win over the file.

`animated-fetch --new-config` writes a starter file. `animated-fetch --doctor` shows which file is in use.

A `neural.toml` in the current folder is **not** loaded by itself, because a config can run commands. Use
`--config neural.toml` if you trust it.

## Top-level settings

| Key | Default | Meaning |
|---|---|---|
| `fps` | `10` | Frames per second. Higher is smoother and uses more CPU. |
| `gap` | `3` | Empty columns (or rows) between panels. |
| `color` | `"auto"` | `"auto"`, `"truecolor"` or `"256"`. Auto uses truecolor when `$COLORTERM` says so. |
| `images` | `"off"` | `"off"` draws everything as text, `"auto"` uses real images in Kitty, `"kitty"` always. `--images` does the same. |
| `pixel_size` | `0` | `1` or more draws scenes, pictures, GIFs and video in blocks this many columns wide, never as images. `--pixel-size` does the same; a scene or media panel can have its own `pixel_size`. |
| `debug` | `false` | Accepted in the file; use the `--debug` option to print provider warnings. |

## `[info]`: where the text comes from

| Key | Default | Meaning |
|---|---|---|
| `providers` | `["fastfetch", "neofetch", "builtin"]` | Tried in order; the first one that returns text wins. Unknown names are skipped. |
| `fastfetch_config` | none | A fastfetch config to use. Without it, `~/.config/fastfetch/neo.jsonc` is tried, then `config.jsonc`. |

`--info 'some command'` replaces the providers for one run. If that command fails, the built-in info is shown.
The text is read once at start; it does not refresh while the animation runs.

## `[panels.NAME]`: what is drawn

Each panel is a table with a `type`. Without a `[layout]`, you need exactly the two names `art` and `info`.
If you write any `[panels.*]` table, the default panels are replaced, so define both.

### `type = "scene"`

| Key | Default | Meaning |
|---|---|---|
| `scene` | `"mug"` | A name from `animated-fetch --list`. |
| `logo` | the scene's own | A logo name, or `"none"`. |
| `max_scale` | `"auto"` | Largest zoom. A number caps it; `0` removes the cap. |
| `eggs` | `true` | Allow easter-egg scenes on huge terminals. |
| `force_egg` | none | Always show this scene instead. |
| `seed` | none | A number that makes the random parts repeatable. |
| `pixel_size` | the top-level one | Block size for this panel only; `0` allows images again. |

Scenes add their own options, such as `view` and `steam` (`"alpha"` for see-through, the default; `true` for solid gray; `false` for none) for the mug or `rocks` for Asteroids. `--list` shows them.

### `type = "media"`

Images and GIFs need Pillow (`animated-fetch[media]`). Video also needs `ffmpeg`.

| Key | Default | Meaning |
|---|---|---|
| `path` | required | An image, GIF or video. `~` works. |
| `fps` | `10` | Video frame rate. GIFs use their own timing. |
| `loop` | `true` | Repeat at the end. |
| `logo` | none | Adds a small logo badge in the corner. |
| `pixel_size` | the top-level one | Block size for this panel only; `0` allows images again. |

### `type = "command"`

| Key | Default | Meaning |
|---|---|---|
| `argv` | required | A list, or a string with shell-style quotes. For pipes, use `sh -c '...'`. |
| `interval` | `2.0` | Seconds to wait before running it again after it ends. |
| `timeout` | `5.0` | Stop it after this many seconds. `0` lets it run until you quit. |
| `valign` | `"top"` | `"top"`, `"center"` or `"bottom"`. |

### `type = "code"`

Install `animated-fetch[code]` for syntax colors.

| Key | Default | Meaning |
|---|---|---|
| `path` | required | The file to show. |
| `language` | plain text | Language for syntax colors, such as `"python"`. |
| `start_line` | `1` | First line to show. |
| `end_line` | end of file | Last line to show. |
| `refresh` | `0` | Any value above 0 reloads the file when it changes. |
| `valign` | `"top"` | As above. |

### `type = "info"`

| Key | Default | Meaning |
|---|---|---|
| `wrap` | `true` | Wrap long lines. `false` cuts them. |
| `valign` | `"auto"` | `"auto"` lines the text up with the art beside it, or centers it inside a `[layout]`. Also `"top"`, `"center"` or `"bottom"`. |

### `type = "mug-classic"`

The original hand-drawn mug.

| Key | Default | Meaning |
|---|---|---|
| `profile` | `"auto"` | `"auto"`, `"big"` or `"small"`. |
| `logo` | the original | A logo name, or `"none"`. |

## `[layout]`: arranging panels

A layout is a tree. Each node is either `{ panel = "NAME" }` or a split with a `type`, `children` and optional
`ratios` (one number per child, equal by default).

```toml
[panels.art]
type = "scene"
scene = "mug"

[panels.log]
type = "command"
argv = ["journalctl", "-n", "20", "-f"]
timeout = 0

[panels.info]
type = "info"

[layout]
type = "columns"          # side by side; "rows" stacks
ratios = [1.2, 1.0]
children = [
  { panel = "art" },
  { type = "rows", children = [{ panel = "info" }, { panel = "log" }] },
]
```

More complete files are in [`examples/`](../examples).

## Changing settings from the command line

| Option | Changes |
|---|---|
| `-o KEY=VALUE` | the `art` panel |
| `--panel NAME.KEY=VALUE` | any panel, for example `--panel info.wrap=false` |

Both can be repeated.

## Environment variables

| Variable | Effect |
|---|---|
| `NO_COLOR` | Any value removes all colors, like `--no-color`. |
| `COLORTERM` | `truecolor` or `24bit` turns on full color in auto mode. |
| `XDG_CONFIG_HOME` | Moves the config file. Your own scenes stay in `~/.config` unless the next variable is set. |
| `ANIMATED_FETCH_SCENES` | Folder with your own scenes. Default: `~/.config/animated-fetch/scenes`. |

## Drawings

`animated-fetch --draw NAME` makes and changes drawings. Each one is a file, `NAME.drawing.json`, in the same folder as
your own scenes. It holds only pictures and never runs code. Use `scene = "NAME"` to play it from the config file.

| Limit | Value |
|---|---|
| Name | Lowercase letters, digits and dashes; not the name of another scene |
| Grid | 24x24, 48x48 or 96x96 |
| Frames | 200 |
| Speed | 1 to 10 frames per second |
| Colors | 255 |

- **Terminal size:** full size needs one column per grid cell and one row per two cells, plus a row for the prompt: 25
  rows for 48x48. Smaller terminals shrink the drawing and favor its rarest colors, so thin lines stay visible. Large
  ones enlarge it 2x, 3x and so on, never in between, to keep the pixels even. The preview uses the height your
  terminal had when you started; a narrow window can shrink the drawing further.
- **Stopping:** the page works until you press Ctrl+C in the terminal. After that it can only download your drawing.
- **Over SSH:** the link is printed instead of opened. Forward its port from your own computer, then open the link there:
  `ssh -L PORT:127.0.0.1:PORT your-server`.

## Sharp images

Everything is drawn as text unless you set `images = "auto"`. Then, in Kitty 0.28 or newer, scenes, pictures, GIFs and
video are real images. Text is still used:

- in other terminals, unless you set `images = "kitty"` (they need Kitty's Unicode placeholders; not tested yet);
- inside tmux or screen, unless you set `images = "kitty"`;
- with `pixel_size` set to 1 or more;
- in pipes and files, with `NO_COLOR` or `--no-color`, and with `color = "256"`.

`animated-fetch --doctor` says which one you get and why. Scenes and GIFs start at 4 pixels per column and drop to 3 or 2
when frames take too long; resizing or switching scenes starts again at 4. Screenshots (`s`) always save blocks.

## Troubleshooting

| Problem | Try |
|---|---|
| Typed letters disappear, or `.ansi` files appear | Use `--greet` in your shell startup file. Plain `animated-fetch` uses `s`, `n`, `p`, `h` and space as shortcuts. |
| The art is missing | The window is too small for it. Make it wider or taller. |
| Strange symbols instead of the art | The terminal cannot show Kitty images; remove `images = "kitty"`. |
| It uses too much CPU | Use `--images off`, a lower `--fps`, or a smaller `max_scale`. |
| Colors look rough | Your terminal may not set `COLORTERM`; try `--color truecolor`. |
| Wrong info text | `--debug` prints why a provider was skipped. |
| A scene is missing | `--list` prints a warning for scenes that failed to load. |
| No colors in a pipe or file | Expected: colors are removed when the output is not a terminal. |

## Known limits in 0.5

- Command panels give programs a pipe, not a real terminal, so programs such as `btop` may not work.
- Tested on Linux only.
