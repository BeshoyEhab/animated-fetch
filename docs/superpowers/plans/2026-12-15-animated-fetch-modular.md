# Animated Fetch Modular Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor `neural.py` into a modular terminal dashboard with swappable panels and info providers, including the built-in fallback and image/GIF/video/command/code panels.

**Architecture:** A panel protocol renders a rectangular `Frame`; a small columns/rows layout tree assigns rectangles; one compositor writes the screen. Info providers are separate from the info panel. The default layout is mug + info with a provider chain `fastfetch -> neofetch -> builtin`.

**Tech Stack:** Python 3.11+, standard library, `tomllib`, pytest, optional Pillow for images/GIFs, optional rich for code highlighting, optional ffmpeg for video.

**Spec:** `docs/superpowers/specs/2026-12-15-animated-fetch-modular-design.md`

## Global Constraints

- Python >= 3.11.
- POSIX terminal; no Windows support in v1.
- Core package uses only the standard library. Optional extras: `media` (Pillow), `unicode` (wcwidth), `code` (rich).
- Video requires the `ffmpeg` binary.
- Default FPS is 10; mug simulation runs at a fixed internal 10 Hz.
- Root output is a compact block: height is the largest preferred panel height, capped at `terminal_rows - 1`.
- Default layout is 50/50 columns with gap 3.
- `python neural.py [auto|big|small]` must keep working.
- Only the app/session writes stdout; panels return frames.
- Provider failures must fall back, not crash.
- `--once` and non-TTY output must print a single frame without cursor manipulation.
- Preserve the current mug appearance using xterm-256; truecolor is for media.

## Review Focus

- Tiny/narrow terminals: every split and panel must produce non-negative sizes and a frame no larger than its rectangle.
- Missing fastfetch/neofetch and empty provider output: the built-in info must appear.
- ANSI + wide Unicode in provider/command output: visible width and clipping must not overflow.
- Missing Pillow/ffmpeg or a bad media path: the panel shows an error; the app keeps running.
- Ctrl-C/SIGTERM and non-TTY mode: cursor/termios restored; no escape garbage when piped.

---

### Task 1: Package scaffold and frame utilities

**Files:**
- Create: `pyproject.toml`
- Create: `animated_fetch/__init__.py`
- Create: `animated_fetch/frame.py`
- Create: `tests/test_frame.py`

**Interfaces:**
- Consumes: none.
- Produces:
  - `@dataclass(frozen=True) Size(columns: int, rows: int)`
  - `@dataclass(frozen=True) Frame(width: int, height: int, lines: list[str])`
  - `visible_width(text: str) -> int`
  - `sanitize_text(text: str) -> str`
  - `strip_sgr(text: str) -> str`
  - `clip_text(text: str, width: int) -> str`
  - `pad_text(text: str, width: int) -> str`
  - `blank_frame(width: int, height: int) -> Frame`
  - `text_frame(lines: list[str], width: int, height: int, valign: str = "center") -> Frame`

- [ ] **Step 1: Write failing tests for ANSI width, clipping, padding, and text frames**

Assertions:
- `visible_width("\x1b[31mred\x1b[0m") == 3`
- `visible_width("界") == 2` when wcwidth is available; otherwise 2 from the fallback
- `visible_width("\x1b]8;;https://x\x07link\x1b]8;;\x07") == 4`
- `clip_text("\x1b[31mabcdef\x1b[0m", 4)` has visible width 4 and ends in `…`
- `pad_text("ab", 4) == "ab  "`
- `text_frame(["x"], 3, 3)` has height 3, width 3, and centers `x` on row 1

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_frame.py -q`
Expected: FAIL because `animated_fetch.frame` does not exist.

- [ ] **Step 3: Implement frame helpers**

Implement a regex that handles CSI, OSC, and two-character escape sequences. Use `wcwidth` when importable; otherwise use `unicodedata.east_asian_width` and combining characters. `sanitize_text` keeps SGR (`\x1b[...m`) and removes cursor/clearing/OSC sequences. `clip_text` preserves ANSI sequences within the visible budget and appends reset when any SGR was emitted.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_frame.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml animated_fetch tests/test_frame.py
git commit -m "feat: add frame and ANSI width utilities"
```

---

### Task 2: Layout tree

**Files:**
- Create: `animated_fetch/layout.py`
- Create: `tests/test_layout.py`

**Interfaces:**
- Consumes: `Size` from `animated_fetch.frame`.
- Produces:
  - `@dataclass(frozen=True) Rect(x: int, y: int, columns: int, rows: int)`
  - `@dataclass(frozen=True) Leaf(panel: str)`
  - `@dataclass(frozen=True) Split(direction: str, ratios: tuple[float, ...], children: tuple[LayoutNode, ...])`
  - `parse_layout(data: dict) -> LayoutNode`
  - `allocate_layout(node: LayoutNode, rect: Rect, gap: int = 0) -> dict[str, Rect]`
  - `preferred_layout_size(node: LayoutNode, available: Size, panels: dict[str, object]) -> Size`

- [ ] **Step 1: Write failing layout tests**

Assertions:
- Two columns in `Rect(0, 0, 80, 24)` with gap 3 produce widths 38 and 39 (or 39/38; pin the chosen floor-left rule and assert exact).
- Nested rows/columns produce non-overlapping rectangles.
- A 1-column terminal with 3 panels and gap 3 produces zero-width rectangles, not negative ones.
- `left + gap + right == total` for the two-column case.
- `preferred_layout_size` for two columns is `(sum widths + gap, max heights)`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_layout.py -q`
Expected: FAIL because `animated_fetch.layout` does not exist.

- [ ] **Step 3: Implement layout**

Normalize ratios. Compute usable space after gaps. Use floor for each child except the last, which receives the remainder. Clamp sizes to zero. `parse_layout` accepts `{"panel": "id"}` for leaves and `{"type": "columns"|"rows", "ratios": [...], "children": [...]}` for splits.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_layout.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/layout.py tests/test_layout.py
git commit -m "feat: add split layout tree"
```

---

### Task 3: Terminal session

**Files:**
- Create: `animated_fetch/session.py`
- Create: `tests/test_session.py`

**Interfaces:**
- Consumes: none.
- Produces:
  - `TerminalSession(input_stream=None, output_stream=None)` context manager
  - `.interactive: bool`
  - `.reserve(height: int) -> None`
  - `.draw(lines: list[str], height: int) -> None`
  - `.clear(height: int) -> None`
  - `.wait_key(timeout: float) -> bool`

- [ ] **Step 1: Write failing session tests**

Assertions:
- With `io.StringIO` as both streams, `interactive` is false, and `draw` writes the lines without `\x1b[?25l`.
- `reserve(3)` on an interactive fake is not tested with real termios; instead test the pure string builder `_frame_buffer(lines, height)` returns cursor-up + lines + clear-to-end.
- Non-interactive `wait_key` returns `True` immediately or false without blocking; pin the chosen behavior.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_session.py -q`
Expected: FAIL because `animated_fetch.session` does not exist.

- [ ] **Step 3: Implement session**

Use `termios`/`tty` only when both streams are TTYs. Save termios, enter cbreak in `__enter__`, restore and show cursor in `__exit__`. `draw` writes cursor-up, each line + `\x1b[K\n`, and flushes. `clear` writes `\x1b[2J\x1b[H` plus reserved newlines.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_session.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/session.py tests/test_session.py
git commit -m "feat: add terminal session"
```

---

### Task 4: Mug panel

**Files:**
- Create: `animated_fetch/panels/__init__.py`
- Create: `animated_fetch/panels/base.py`
- Create: `animated_fetch/panels/mug.py`
- Create: `tests/test_mug.py`
- Modify: `neural.py` eventually via shim in Task 7.

**Interfaces:**
- Consumes: `Size`, `Frame`, `text_frame`? Mug builds its own lines; `RenderContext` from `base.py`.
- Produces:
  - `@dataclass(frozen=True) RenderContext(tick: int, elapsed: float, fps: int)`
  - `class Panel(Protocol)` with `preferred_size`, `start`, `stop`, `render`
  - `MugPanel(profile: str = "auto")`
  - `.preferred_size(available: Size) -> Size`
  - `.start()`, `.stop()`, `.render(size: Size, ctx: RenderContext) -> Frame`

- [ ] **Step 1: Write failing mug tests**

Assertions:
- `MugPanel("big").render(Size(80, 24), RenderContext(0, 0.0, 10))` returns a frame whose height and width are at most 80/24 and whose lines all have the same visible width.
- `MugPanel("small").preferred_size(Size(80, 24))` fits.
- `MugPanel("auto").preferred_size(Size(10, 5))` returns a zero frame rather than raising.
- The fixed internal tick advances only once per 0.1 seconds: two renders at elapsed 0.0 and 0.05 do not add two physics steps.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_mug.py -q`
Expected: FAIL because the mug module does not exist.

- [ ] **Step 3: Implement mug panel**

Move the existing logo arrays, profiles, `logo_grid`, `nearest`, `lerp`, steam, gloss, `build`, and `render` code into `panels/mug.py`. Add a `MugPanel` that selects the largest fitting profile/scale, keeps steam state per instance, pre-rolls 150 ticks in `start`, and uses `int(elapsed * 10)` to decide how many internal physics ticks to advance. Center the rendered mug inside the assigned rectangle using `blank` space; return a `Frame`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_mug.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/panels tests/test_mug.py
git commit -m "feat: extract mug into a panel"
```

---

### Task 5: Info providers

**Files:**
- Create: `animated_fetch/providers/__init__.py`
- Create: `animated_fetch/providers/base.py`
- Create: `animated_fetch/providers/builtin.py`
- Create: `animated_fetch/providers/command.py`
- Create: `animated_fetch/providers/fastfetch.py`
- Create: `animated_fetch/providers/neofetch.py`
- Create: `tests/test_providers.py`

**Interfaces:**
- Consumes: `sanitize_text` from `frame.py`.
- Produces:
  - `class ProviderError(RuntimeError)`
  - `class InfoProvider(Protocol)` with `fetch() -> list[str]`
  - `ProviderChain(providers: list[InfoProvider])` with `.fetch() -> list[str]`, `.errors: list[str]`
  - `BuiltinProvider`
  - `CommandProvider(name: str, command: list[str] | str, timeout: float = 3.0)`
  - `FastfetchProvider(config_path: str | None = None, timeout: float = 3.0)`
  - `NeofetchProvider(args: list[str] | None = None, timeout: float = 3.0)`
  - `build_provider(name: str, options: dict) -> InfoProvider`

- [ ] **Step 1: Write failing provider tests**

Assertions:
- `BuiltinProvider().fetch()` returns non-empty lines containing `OS` and `User` when `/proc` is unavailable; monkeypatch `platform.system` to a known value and assert it appears.
- A chain with a failing provider then a working provider returns the working output and records one error.
- `CommandProvider` with `sys.executable -c "print('hello')"` returns `["hello"]`.
- A command with a nonzero exit raises `ProviderError`.
- `FastfetchProvider` chooses `fastfetch -c <path> --pipe false` when the path exists and plain `fastfetch` otherwise. Monkeypatch `shutil.which` and `subprocess.run` to assert the argv.
- `sanitize_text` removes `\r` and cursor sequences from provider output.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_providers.py -q`
Expected: FAIL because provider modules do not exist.

- [ ] **Step 3: Implement providers**

Implement the built-in provider with `platform`, `socket`, `getpass`, `os.cpu_count`, `/proc/meminfo`, `/proc/uptime`, and `shutil.disk_usage`; skip unavailable fields. Use `subprocess.run` with capture, UTF-8 replacement, timeout, and no shell. `ProviderChain` tries each provider, records `TypeError`/`ProviderError`/`OSError` messages, and returns the first non-empty result; if all fail, return `[]`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_providers.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/providers tests/test_providers.py
git commit -m "feat: add built-in and external info providers"
```

---

### Task 6: Info panel and config

**Files:**
- Create: `animated_fetch/panels/info.py`
- Create: `animated_fetch/config.py`
- Create: `tests/test_info_panel.py`
- Create: `tests/test_config.py`
- Create: `examples/default.toml`

**Interfaces:**
- Consumes: `ProviderChain`, `build_provider`, `text_frame`, `LayoutNode`, `parse_layout`.
- Produces:
  - `InfoPanel(providers: ProviderChain, refresh: float = 0.0)`
  - `.preferred_size`, `.start`, `.stop`, `.render`
  - `@dataclass AppConfig(fps: int, gap: int, panels: dict[str, object], layout: LayoutNode, config_path: str | None)`
  - `load_config(path: str | None = None, profile_override: str | None = None) -> AppConfig`
  - `default_config() -> AppConfig`

- [ ] **Step 1: Write failing tests**

Assertions:
- `InfoPanel` renders centered lines and clips a long line with an ellipsis.
- `InfoPanel.start()` calls `fetch` once; `render` does not call it again.
- Loading the default config creates `mug` and `info` panels and a layout with two leaves.
- A config with an invalid panel type raises `ValueError` with the panel id.
- A config with `providers = ["builtin"]` creates a chain that returns built-in lines.
- `~` is expanded in media paths.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_info_panel.py tests/test_config.py -q`
Expected: FAIL because the modules do not exist.

- [ ] **Step 3: Implement info panel and config**

`InfoPanel` fetches in `start`, caches lines, and optionally refreshes in a worker thread only when `refresh > 0`; on failure keeps last good lines. `load_config` uses `tomllib`, search order `--config`, `./neural.toml`, XDG config, built-in defaults. Build providers from `[providers.*]` and panel `providers` lists. Support panel types `mug`, `info`, `command`, `media`, `code`; unsupported types raise `ValueError`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_info_panel.py tests/test_config.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/panels/info.py animated_fetch/config.py tests/test_info_panel.py tests/test_config.py examples/default.toml
git commit -m "feat: add info panel and TOML config"
```

---

### Task 7: Compositor, app, CLI, compatibility shim

**Files:**
- Create: `animated_fetch/compositor.py`
- Create: `animated_fetch/app.py`
- Create: `animated_fetch/cli.py`
- Create: `animated_fetch/__main__.py`
- Modify: `neural.py` to a thin shim
- Create: `tests/test_compositor.py`
- Create: `tests/test_cli.py`

**Interfaces:**
- Consumes: layout, session, config, panels.
- Produces:
  - `compose(regions: list[tuple[Rect, Frame]], width: int, height: int) -> list[str]`
  - `class App(config: AppConfig, input_stream=None, output_stream=None)` with `.run_once() -> list[str]`, `.run() -> int`
  - `main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write failing tests**

Assertions:
- `compose` puts a 2x2 frame at the correct offset, leaves gaps blank, and returns exactly `height` lines of `width` visible cells.
- Overlapping/zero-size regions do not raise.
- `neural.py --once` prints one frame and exits without `\x1b[?25`.
- `--once` output contains the built-in provider text when fastfetch is unavailable.
- `--profile small` reaches the mug panel.
- `--doctor` prints provider and media availability.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_compositor.py tests/test_cli.py -q`
Expected: FAIL because the modules do not exist.

- [ ] **Step 3: Implement compositor and app**

Compose row by row from sorted rectangles; pad each panel line to its width; fill gaps with spaces; append reset. `App` starts panels, computes root height, allocates layout, renders, and either prints once or runs the session loop. Restore terminal on SIGINT/SIGTERM/SIGHUP by setting a stop flag. In non-TTY mode strip SGR and print lines without cursor control.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_compositor.py tests/test_cli.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch neural.py tests/test_compositor.py tests/test_cli.py
git commit -m "feat: add compositor, app, and CLI"
```

---

### Task 8: Command panel

**Files:**
- Create: `animated_fetch/panels/command.py`
- Create: `tests/test_command_panel.py`

**Interfaces:**
- Consumes: `sanitize_text`, `text_frame`, `RenderContext`.
- Produces:
  - `CommandPanel(command: list[str] | str, refresh: float = 0.0, timeout: float = 2.0)`
  - `.preferred_size`, `.start`, `.stop`, `.render`

- [ ] **Step 1: Write failing tests**

Assertions:
- `refresh=0` runs the command in `start`; `render` returns its stdout.
- Output `"\x1b[2Jhello\r"` is sanitized to `hello`.
- A failing command shows an error line, not an exception.
- A refresh thread updates output; `stop()` joins and leaves no live thread.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_command_panel.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement command panel**

Parse strings with `shlex.split`. Use `subprocess.run(..., timeout=timeout)` in `start` for `refresh=0`. For `refresh > 0`, start a daemon worker that loops until a stop event and stores the latest lines under a lock. Render cached lines with `text_frame`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_command_panel.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/panels/command.py tests/test_command_panel.py
git commit -m "feat: add command output panel"
```

---

### Task 9: Static images and GIFs

**Files:**
- Create: `animated_fetch/media/__init__.py`
- Create: `animated_fetch/media/render.py`
- Create: `animated_fetch/media/image.py`
- Create: `animated_fetch/media/gif.py`
- Create: `animated_fetch/panels/media.py`
- Create: `tests/test_media.py`

**Interfaces:**
- Consumes: `Frame`, `RenderContext`, `Size`, Pillow.
- Produces:
  - `MediaSource` protocol with `.duration: float`, `.frame_at(t: float) -> PIL.Image.Image`
  - `ImageSource(path: str)`
  - `GifSource(path: str)`
  - `render_image(image, size: Size, fit: str, background: str, truecolor: bool) -> Frame`
  - `MediaPanel(source: str, fit: str = "contain", background: str = "#000000", loop: bool = True, paused: bool = False)`
  - `.preferred_size`, `.start`, `.stop`, `.render`

- [ ] **Step 1: Write failing media tests**

Assertions:
- A generated 4x4 PNG renders to a frame with the requested dimensions and at least one non-space cell.
- `contain` preserves aspect ratio; `stretch` fills the rectangle.
- Alpha is composited over the configured background.
- A generated 2-frame GIF at 0.1s per frame returns different frames at t=0 and t=0.15.
- A missing image path shows an error frame and does not raise.
- If Pillow is unavailable, the panel shows an install message (test by monkeypatching the import guard).

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_media.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement image rendering**

Use Pillow to resize to `(columns, rows*2)` with LANCZOS, preserving aspect for `contain` and cropping for `cover`. Composite alpha over the background. Emit half-block cells: `█` for same top/bottom, `▀` with fg top and bg bottom for different, `▄` for bottom-only. Use truecolor when enabled; otherwise use `nearest`-style 256 quantization.

- [ ] **Step 4: Implement sources and panel**

Load static images once. Load GIF frames and cumulative durations once in `start`. `MediaPanel.render` selects the frame for `ctx.elapsed`; cache rendered frames per size. On errors return `text_frame(["media error: ..."], ...)`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_media.py -q`
Expected: PASS or SKIP if Pillow is unavailable.

- [ ] **Step 6: Commit**

```bash
git add animated_fetch/media animated_fetch/panels/media.py tests/test_media.py
git commit -m "feat: add image and GIF panels"
```

---

### Task 10: Video panel

**Files:**
- Create: `animated_fetch/media/video.py`
- Modify: `animated_fetch/panels/media.py`
- Create: `tests/test_video.py`

**Interfaces:**
- Consumes: ffmpeg binary, `MediaSource`.
- Produces:
  - `VideoSource(path: str, columns: int, rows: int, fps: int = 30)`
  - `.duration`, `.frame_at(t)`, `.close()`
  - `MediaPanel` dispatches `.mp4`, `.webm`, `.mkv`, `.mov`, `.avi` to `VideoSource`.

- [ ] **Step 1: Write failing video tests**

Assertions:
- `shutil.which("ffmpeg")` missing -> error frame, no crash.
- A generated 1-second test video (ffmpeg `lavfi` testsrc) produces a frame of the requested size; skip if ffmpeg is unavailable.
- `close()` stops the worker and terminates the process.
- Render does not block waiting for a frame; an empty queue returns the last frame or a blank frame.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_video.py -q`
Expected: FAIL or SKIP.

- [ ] **Step 3: Implement video source**

Start `ffmpeg -re -stream_loop -1 -i path -vf scale=W:H -f rawvideo -pix_fmt rgb24 -`. Read exact frame bytes in a daemon thread into a bounded queue. Keep `latest`. `frame_at` returns `latest` if available; never blocks. Close the process, join the thread, and drain the queue.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_video.py -q`
Expected: PASS or SKIP.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/media/video.py animated_fetch/panels/media.py tests/test_video.py
git commit -m "feat: add video media source"
```

---

### Task 11: Code panel

**Files:**
- Create: `animated_fetch/panels/code.py`
- Create: `tests/test_code_panel.py`

**Interfaces:**
- Consumes: `text_frame`.
- Produces:
  - `CodePanel(path: str, language: str | None = None, start_line: int = 1, end_line: int | None = None, refresh: float = 0.0)`
  - `.preferred_size`, `.start`, `.stop`, `.render`

- [ ] **Step 1: Write failing tests**

Assertions:
- Plain text file renders its lines.
- `start_line`/`end_line` restrict the output.
- A missing file renders an error line.
- If rich is unavailable, plain rendering still works.
- A changed mtime reloads in `render` when `refresh > 0`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_code_panel.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement code panel**

Read the slice. If `rich` is importable, use `rich.syntax.Syntax` and `rich.console.Console(record=True, force_terminal=True, color_system="256")` to export ANSI text; otherwise return plain lines. Cache by `(mtime, width)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_code_panel.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add animated_fetch/panels/code.py tests/test_code_panel.py
git commit -m "feat: add source code panel"
```

---

### Task 12: Examples, README, doctor, final verification

**Files:**
- Create: `README.md`
- Create: `examples/image.toml`
- Create: `examples/command.toml`
- Create: `examples/dashboard.toml`
- Modify: `animated_fetch/cli.py` for `--doctor`
- Create: `tests/test_integration.py`

**Interfaces:**
- Consumes: everything above.
- Produces: documented installation/use and end-to-end tests.

- [ ] **Step 1: Write failing integration tests**

Assertions:
- `python -m animated_fetch --once` exits 0 and prints the default frame.
- `python neural.py --once` does the same.
- An image config with a generated PNG prints a frame containing a block character.
- A dashboard config with three panels renders three rectangles without overlap.
- `--doctor` mentions `fastfetch`, `ffmpeg`, and the loaded config path.

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_integration.py -q`
Expected: FAIL until the docs/examples/doctor wiring exists.

- [ ] **Step 3: Implement docs and examples**

Write README with install/run, default config, image/GIF/video/command/code recipes, multi-panel layouts, provider fallback, and troubleshooting. Add the example TOMLs. Implement `--doctor` output.

- [ ] **Step 4: Run the full suite**

Run: `python3 -m pytest -q`
Expected: PASS, or SKIP for unavailable optional backends.

- [ ] **Step 5: Commit**

```bash
git add README.md examples animated_fetch/cli.py tests/test_integration.py
git commit -m "docs: add usage examples and integration coverage"
```
