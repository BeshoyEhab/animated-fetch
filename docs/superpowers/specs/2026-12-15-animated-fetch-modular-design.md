# Animated Fetch: Modular Panel Dashboard

Date: 2026-12-15
Status: Approved for implementation (user instruction)

## Intent

Turn the current single-file `neural.py` into a small modular terminal project with two
independent extension points:

1. **Panels** that fill rectangular areas of the terminal. The built-in animated mug is one
   panel; images, GIFs, videos, command output, source code, and fetch info are others.
2. **Info providers** that supply text for an info panel: fastfetch, neofetch, a built-in
   Python fallback, or an arbitrary command.

The same architecture must support both of these layouts:

- **Replace the mug:** a single art panel beside the info panel.
- **Multi-panel dashboard:** several panels arranged in columns and rows.

The current look and feel should survive the refactor. On a machine with fastfetch available,
`python neural.py` should look essentially the same as it does today. On a machine without
it, the built-in provider keeps the info panel working.

## Goals

- Make the mug one interchangeable panel rather than a special case.
- Add a panel protocol and a small layout tree that supports side-by-side and stacked panels.
- Add a provider protocol and a fallback chain with a built-in system-info provider.
- Support local images, animated GIFs, and video as art panels without blocking the frame loop.
- Support a command-output panel for live or generated text/art.
- Support a source-code panel as an optional convenience.
- Keep the base installation standard-library only. Media and syntax highlighting are optional
  extras with clear failure messages.
- Preserve `python neural.py [auto|big|small]` as a compatibility entry point.
- Make the code testable without starting the animation loop.

## Non-goals

- A general-purpose terminal window manager or compositor.
- Pixel-graphics protocols (kitty graphics, sixel, iTerm2 images) in the first release.
  The initial media renderer uses ANSI half blocks so it composes with text panels.
- Audio playback.
- Remote media URLs in v1. A local path is required; users can use `yt-dlp`/`curl` in a
  command panel if they want remote content.
- Auto-discovery of third-party Python plugins via entry points. Built-in panel/provider types
  plus the command panel/provider cover custom use cases. A plugin loader can come later.
- Windows support in v1. The current program already depends on POSIX termios; the design
  keeps that constraint.
- A configuration TUI.

## Anti-goals

- Making fastfetch, neofetch, Pillow, imageio, rich, or any external binary mandatory for the
  base mug-and-info experience.
- Letting a panel write directly to stdout, own the event loop, or sleep. That causes cursor
  fights, flicker, and unresponsive resizing.
- Building a flexible layout engine so general that a simple two-panel layout becomes hard to
  configure.
- Breaking the existing `neural.py` interface.
- Hiding panel/provider failures completely. Failures should degrade gracefully, and
  `--debug` should explain them.

## Constraints

- Python >= 3.11 (uses `tomllib`).
- POSIX terminal with ANSI color support. Truecolor is used for media when `COLORTERM`
  indicates it; otherwise xterm-256. The mug keeps its current 256-color output so its
  appearance does not change.
- The frame loop defaults to 10 FPS and is configurable.
- The core package depends only on the standard library. Optional extras:
  - `media`: Pillow; video additionally requires the `ffmpeg` binary
  - `unicode`: wcwidth
  - `code`: rich
- External tools are detected at runtime:
  - fastfetch / neofetch for info providers
  - ffmpeg for video
- Terminal rendering remains half-block based. One cell represents a 1x2 pixel area.
- The root output is a compact block, not a full-screen TUI: its height is the largest
  preferred panel height, capped at `terminal_rows - 1`, preserving the current
  "sits above the prompt" behavior.
- The mug runs on a fixed 10 Hz internal simulation clock, independent of the output FPS.

## Approaches Considered

### A. Single art slot

Keep the current structure and add an `--art` option that swaps the mug for an image, GIF,
video, or command. This is the smallest change, but the mug cannot coexist with another art
panel and a future dashboard would require another refactor.

### B. Fixed dashboard slots

Hard-code left, right, top, and bottom slots. This is simpler than a layout engine and covers
some dashboards, but every new arrangement becomes a special case.

### C. Panel protocol plus layout tree (chosen)

Every visual element implements a small `Panel` contract and renders into a rectangle.
A layout tree of horizontal/vertical splits allocates rectangles. The info provider is wrapped
by an info panel. Replacing the mug is just a different panel in the tree; a dashboard is a
larger tree.

Chosen because it supports both requested modes with one mental model, keeps the frame loop and
compositor in one place, and leaves room for future panel types without rewriting the app.

## Architecture

### Process overview

```text
CLI + config
    |
    v
App
    |-- TerminalSession (raw mode, cursor, signals, resize)
    |-- Layout tree (rectangles)
    |-- Panels (render a rectangle)
    |       |-- MugPanel
    |       |-- MediaPanel
    |       |-- CommandPanel
    |       |-- CodePanel
    |       `-- InfoPanel -> InfoProvider
    `-- Compositor (pad, clip, join, one stdout write)
```

Only the app and terminal session touch stdout. Panels are pure renderers that return a frame.

### Frame

A frame is ANSI-colored text with a known visible size:

```python
@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    lines: list[str]
```

`Frame` invariants:

- `len(lines) == height`
- Every line has visible width `<= width`; the compositor pads to exactly `width`.
- ANSI escape sequences are allowed, but no cursor movement, clearing, or OSC clipboard/title
  sequences. Panels must only use color/style sequences.
- `vlen`/`clip` logic is replaced with a reusable ANSI-aware width layer. It should understand
  CSI and OSC sequences, and optionally use `wcwidth` for wide characters. A stdlib fallback
  uses `unicodedata.east_asian_width` and combining-character checks.

### Panel protocol

```python
@dataclass(frozen=True)
class Size:
    columns: int
    rows: int

@dataclass(frozen=True)
class RenderContext:
    tick: int
    elapsed: float
    fps: int

class Panel(Protocol):
    def preferred_size(self, available: Size) -> Size: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def render(self, size: Size, ctx: RenderContext) -> Frame: ...
```

Panels are stateful objects created once from config. `preferred_size` lets the app choose the
compact root height and lets content-aware layouts improve later. `start`/`stop` own optional
background workers and external processes; `render` only reads cached state and never waits on
a subprocess or decoder. They must not write to stdout. If rendering fails, the app catches the
error and substitutes a one-line error frame; details go to `--debug`.

`preferred_size` is advisory: a panel may return a size larger than the terminal. The app caps
the root height and clips widths. `InfoPanel` returns its text width and line count. `MugPanel`
returns the largest mug rectangle that fits the available terminal. `MediaPanel` returns the
image aspect ratio bounded by the available height; `CommandPanel` and `CodePanel` return their
line dimensions.

The initial panel types:

- `mug`: the existing canvas/steam/gloss code, moved behind the panel contract.
- `media`: local image/GIF/video.
- `command`: captured command output, optionally refreshed.
- `code`: source file with optional rich highlighting.
- `info`: wraps an info provider and renders its lines.

### Layout

The internal layout model is a tree:

```text
PanelLeaf(panel_id)
Split(direction="columns"|"rows", ratios=[...], children=[...])
```

The app computes terminal content space, then recursively divides it. `gap` cells separate
siblings. Ratios are normalized. Children are clipped to the terminal; panels always receive
non-negative dimensions. A zero-sized panel renders an empty frame.

For v1 the config exposes recursive `children` entries, so this is valid:

```toml
[layout]
type = "columns"
ratios = [0.5, 0.5]
children = [
  { panel = "art" },
  { type = "rows", ratios = [0.7, 0.3], children = [
      { panel = "cmd" },
      { panel = "info" },
  ] },
]
```

The tree is intentionally small. It supports columns, rows, nesting, and ratios; it is not a
constraint solver.

Sizing policy:

- The default two-panel layout uses 50/50 columns. This keeps the mug usable and gives the info
  panel roughly the current minimum width on an 80-column terminal. This is a deliberate
  "same overall vibe" choice, not pixel-for-pixel preservation of the old adaptive layout.
- The root height is `min(terminal_rows - 1, max(panel.preferred_size(...).rows))`. This
  preserves the compact block above the prompt instead of turning the program into a
  full-screen TUI. `[app] height = "full"` can opt into full terminal height later.
- Panels adapt their contents to their assigned rectangle.
- `MugPanel` chooses the largest profile/scale that fits; it centers the mug and returns blank
  margins around it.
- `InfoPanel` centers its text vertically and clips with an ellipsis when the rectangle is too
  narrow. It does not wrap mid-line in v1.
- `MediaPanel` supports `contain` (default), `cover`, and `stretch` fit modes.
- Content-aware auto ratios are a future enhancement, not part of v1.

### Frame loop and terminal session

`TerminalSession` owns:

- TTY detection.
- Hiding/showing the cursor.
- Saving and restoring termios.
- Entering cbreak mode.
- Reserving the output area.
- Redrawing without clearing each frame.
- Resize handling.
- Restoring the terminal on normal exit, Ctrl-C, SIGTERM, and SIGHUP.
- A non-interactive path that renders one frame and exits.

The app loop:

1. Read terminal size.
2. Compute preferred panel sizes and the compact root height.
3. Compute the layout.
4. Render each panel.
5. Composite frames into one buffer.
6. Write and flush once.
7. Wait for the frame delay or a keypress.
8. On resize, recompute and clear/redraw once.
9. Exit on any key, `q`, Esc, or Ctrl-C.

The mug advances on a fixed 10 Hz simulation tick derived from elapsed time, so changing
`--fps` changes only redraw smoothness, not steam/gloss speed. `InfoPanel` fetches at `start`;
`CommandPanel` runs its command in a worker thread when `refresh > 0`; `MediaPanel` decodes
GIFs in `start` and streams video from a bounded background frame queue. `stop` closes these
resources before termios is restored.

Any key exits on a TTY, matching current behavior. `q`/Esc are also accepted.

### Info providers

```python
class InfoProvider(Protocol):
    def fetch(self) -> list[str]: ...
```

Providers run once at startup unless configured with a refresh interval. A provider failure is
a normal condition, not a crash. The info panel asks a fallback chain for the first successful
result.

Provider behavior:

- `fastfetch`: discover with `shutil.which`. If `~/.config/fastfetch/neo.jsonc` exists, use
  `fastfetch -c <path> --pipe false`; otherwise use plain `fastfetch`. Capture stdout, require
  exit code 0 and non-empty output, use a timeout and UTF-8 replacement.
- `neofetch`: run `neofetch --stdout --off` (or configured args), capture stdout, same
  validation.
- `builtin`: the Option 3 provider. Pure Python; no external binary.
- `command`: run a configured command; useful for custom fetch scripts.

The chain is configured per info panel, so two info panels can use different chains or refresh
rates. `[providers.*]` entries are global named provider options referenced by that chain.
Default chain:

```toml
providers = ["fastfetch", "neofetch", "builtin"]
```

This preserves the current fastfetch output when available and removes the hard dependency. If
a refresh attempt fails after a previous success, the panel keeps the last good output rather
than going blank.

Built-in provider lines (Linux-first, degrade gracefully elsewhere):

```text
OS      ...
Host    ...
Kernel  ...
Uptime  ...
Shell   ...
CPU     ...
Memory  ...
Disk    ...
User    ...
```

The built-in provider must never raise because `/proc` is missing; unavailable fields are
omitted or shown as `?`.

### Panels in detail

#### MugPanel

- Move `logo_grid`, profile data, `nearest`, `lerp`, steam state, gloss, `build`, and `render`
  into a mug module.
- Keep steam state per panel instance.
- Select the largest profile/scale that fits the assigned rectangle.
- Clear steam state when the selected profile changes.
- Pre-roll steam on startup and after a profile change.
- Preserve the current visual output as closely as practical.

#### MediaPanel

- Accept a local `source` path.
- Static images and GIFs: decode with Pillow and render to the same half-block canvas used by
  the mug. Pillow is an optional media extra. If it is missing, show a clear panel-level
  "install the media extra" message; do not crash.
- Video: stream decoded frames from an `ffmpeg` subprocess into a bounded queue, loop by
  default, and never block the main loop on a slow decode. If ffmpeg or its codec support is
  missing, show a panel-level error.
- `chafa` is not used by the first implementation: its output is anchored to its own size and
  terminal protocol, which makes compositing and `contain`/`cover` unreliable. It can be added
  later as an optional static-image backend.
- Fit into the rectangle with the configured mode and preserve aspect ratio for `contain` and
  `cover`.
- Composite alpha over a configurable background color. Default to black.
- Cache resized/rendered frames and invalidate on size change.
- Support `paused` and `loop` options.
- Truecolor is used for media when `COLORTERM` contains `truecolor`/`24bit`; otherwise the
  existing xterm-256 quantizer is used.

#### CommandPanel

- Run a configured command with `subprocess.run`, capture stdout, no shell by default.
- Accept either an argv list or a string parsed with `shlex.split`.
- `refresh = 0` runs once in `start`; `refresh > 0` runs in a worker thread that stores the
  latest output under a lock. `render` never waits for the command.
- Use a timeout. On failure, keep the previous output if there is one; otherwise show a concise
  error line.
- Sanitize output: reject/remove cursor movement and clearing sequences; keep SGR color
  sequences.
- Stop joins the worker with a short timeout and terminates any child process.
- This covers "code to run" when the user means command output.

#### CodePanel

- Read a local file and display a selected range.
- Use rich syntax highlighting when available; otherwise plain text.
- Optionally refresh when the file mtime changes.
- This covers "code" when the user means showing source rather than running it.

#### InfoPanel

- Fetch provider lines once at startup (or on configured refresh).
- Render them as text lines with ANSI-aware wrapping/clipping.
- Center vertically in its rectangle.
- Expose a minimum width for sanity, but never prevent the app from rendering on a tiny
  terminal.
- Keep a cached copy so the info does not run every frame.

## Configuration

Format: TOML, loaded with `tomllib`.

Search order:

1. `--config PATH`
2. `./neural.toml`
3. `$XDG_CONFIG_HOME/animated-fetch/config.toml` (or `~/.config/animated-fetch/config.toml`)
4. Built-in defaults

Default behavior (no config file): mug panel + info panel, provider chain
`fastfetch -> neofetch -> builtin`, 10 FPS, 50/50 columns.

Example: default mug + info.

```toml
[app]
fps = 10
gap = 3
max_scale = 2
truecolor = "auto"

[layout]
type = "columns"
ratios = [0.5, 0.5]
children = ["art", "info"]

[panels.art]
type = "mug"
profile = "auto"

[panels.info]
type = "info"
providers = ["fastfetch", "neofetch", "builtin"]
```

Example: replace the mug with an image.

```toml
[panels.art]
type = "media"
source = "~/Pictures/cat.png"
fit = "contain"
background = "#000000"
```

Example: command output as art.

```toml
[panels.art]
type = "command"
command = ["my-script", "--output"]
refresh = 1.0
timeout = 2.0
```

Example: three-panel dashboard.

```toml
[layout]
type = "columns"
ratios = [0.3, 0.35, 0.35]
children = ["mug", "media", "info"]

[panels.mug]
type = "mug"
profile = "small"

[panels.media]
type = "media"
source = "~/Pictures/cat.gif"
fit = "contain"

[panels.info]
type = "info"
providers = ["builtin"]
```

Example: provider configuration.

```toml
[providers.fastfetch]
config = "~/.config/fastfetch/neo.jsonc"
timeout = 3.0

[providers.neofetch]
args = ["--stdout", "--off"]
timeout = 3.0

[providers.builtin]
# no options

[providers.custom]
command = ["my-fetch", "--plain"]
timeout = 3.0
```

Path expansion (`~`) is performed by the config loader, not by subprocess or open calls.
Missing config or invalid types produce a clear error before the animation starts.

## CLI

Recommended interface:

```text
python neural.py [auto|big|small]        # compatibility
python -m animated_fetch [options]

Options:
  --config PATH
  --profile auto|big|small
  --fps N
  --once
  --no-color
  --debug
  --doctor
  --version
```

`--once` renders one frame and exits. It is the automatic behavior when stdout is not a TTY.
`--doctor` reports which providers/media backends are available and which config file was
loaded. `--debug` logs provider and panel failures to stderr. `--no-color` strips SGR
sequences from the final composed output; art panels become default-foreground half blocks,
which is an explicit tradeoff rather than a silent change in layout.

The old positional argument remains supported as a profile override when no config is given.

## Package structure

```text
animated-fetch/
├── neural.py                    # compatibility launcher
├── pyproject.toml
├── README.md
├── animated_fetch/
│   ├── __init__.py
│   ├── __main__.py
│   ├── app.py
│   ├── cli.py
│   ├── config.py
│   ├── session.py
│   ├── layout.py
│   ├── frame.py
│   ├── compositor.py
│   ├── panels/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── mug.py
│   │   ├── media.py
│   │   ├── command.py
│   │   ├── code.py
│   │   └── info.py
│   ├── providers/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── fastfetch.py
│   │   ├── neofetch.py
│   │   ├── builtin.py
│   │   └── command.py
│   └── media/
│       ├── base.py
│       ├── image.py
│       ├── gif.py
│       └── video.py
├── examples/
│   ├── default.toml
│   ├── image.toml
│   └── dashboard.toml
├── tests/
└── docs/superpowers/specs/
```

`neural.py` becomes a thin shim:

```python
from animated_fetch.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
```

## Error Handling

- Missing optional media support: panel-level message, app continues.
- Missing provider binary: provider skipped, fallback chain continues.
- Provider timeout/nonzero/empty output: same as missing.
- Invalid config: clear error and nonzero exit before raw mode/cursor changes.
- Panel exception: per-panel error frame; full traceback only with `--debug`.
- Ctrl-C, SIGTERM, SIGHUP: restore termios and cursor; no dangling raw terminal.
- Non-TTY/stdout pipe: one frame, no cursor manipulation; automatic once mode.

## Testing

Unit tests:

- `frame`: ANSI stripping, visible width, wide characters, clipping, padding.
- `layout`: ratios, gaps, nested splits, tiny terminal sizes.
- `config`: defaults, search order, invalid values, `~` expansion.
- `providers`: fallback chain on missing binary/timeout/nonzero/empty; built-in provider with
  mocked `/proc` and platform failures.
- `mug`: deterministic frame dimensions and profile selection.
- `command`: timeout and sanitization.
- `media`: optional fixture image/GIF; frame dimensions and fit modes; skip if extras missing.
- `app`/`cli`: `--once` output and non-TTY behavior.

No test should start the infinite animation loop.

## Implementation Phases

### Phase 1: Foundation and Option 3

- Create the package and compatibility shim.
- Move frame helpers, layout, terminal session, mug, and renderer into modules.
- Implement `Panel`, `InfoPanel`, `InfoProvider`, and the built-in provider.
- Implement provider chain `fastfetch -> neofetch -> builtin`.
- Preserve the current visual output and `python neural.py`.
- Add tests for frame, layout, providers, and mug dimensions.

### Phase 2: Config and simple panels

- Add TOML config, defaults, examples, and CLI options.
- Add `MediaPanel` for static images.
- Add `CommandPanel`.
- Add `--once`, `--doctor`, `--debug`.
- Add README usage and configuration recipes.

### Phase 3: Multi-panel layouts

- Add recursive columns/rows layouts and ratios.
- Add panel IDs and config validation.
- Add example dashboard configs.
- Add layout tests for nesting and tiny terminals.

### Phase 4: Animated media and code panel

- Add GIF playback.
- Add video playback with bounded frame cache and non-blocking decode.
- Add `CodePanel` with optional rich highlighting.
- Add media tests and performance checks.

## Decisions Left to the Builder

- Exact internal class names and dataclass shapes beyond the documented protocols.
- Whether `chafa` or Pillow is the primary static-image backend; the design requires both to
  remain optional and requires graceful degradation.
- The precise ANSI/OSC parser implementation and whether `wcwidth` is used when installed.
- The exact cache sizing for media and video.
- The exact built-in system-info line set beyond the required fields.
- Whether Python plugin discovery should be added after v1.
- Phasing details and test organization.
