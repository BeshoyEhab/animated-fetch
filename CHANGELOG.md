# Changelog

All notable changes to `animated-fetch` are documented here.
This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and semantic versioning.

## [0.5.0] - 2027-01-01

### Added
- `animated_fetch.preview` saves animated `.webp` and `.png` files, which keep the transparency of the steam. Transparent GIFs get a fine dot pattern instead.

### Changed
- The mug's steam is see-through by default: shade characters in text, real transparency in Kitty images. `-o steam=true` brings back solid gray.
- Art is drawn as text by default, in Kitty too. Use `--images auto` or `images = "auto"` for real images there.
- An unknown `steam` value is an error.

### Fixed
- The tests no longer read your own scenes and drawings.

## [0.4.0] - 2026-12-28

### Added
- `--pixel-size N` and the `pixel_size` setting draw scenes, pictures, GIFs and video in even blocks N columns wide, for a pixel art look in any terminal.

## [0.3.0] - 2026-12-26

### Added
- `--draw NAME` opens a drawing page in the browser to make an animation frame by frame, with no programming and nothing extra to install. `--art NAME` plays it, and the page can export a GIF.
- Sharp images in Kitty for scenes, pictures, GIFs and video, on by default there. `--images auto|kitty|off` and the `images` setting control it, and `--doctor` shows the result.
- `python -m animated_fetch.preview --loop [FRAMES]` saves GIFs that restart without a visible jump. `--seeds N1 N2` changes the randomness and `--bg` sets the background color or makes it transparent.

### Changed
- `--doctor` reports invalid settings in the config file, not only invalid TOML.
- The `n` key skips scenes that cannot be loaded instead of getting stuck on them.

## [0.2.1] - 2026-12-26

### Added
- Configuration guide (`docs/configuration.md`) covering every setting, troubleshooting and known limits.

### Fixed
- `info.valign` now works beside a scene in the default layout. The new default, `"auto"`, lines the text up with the art as before.
- Command panels no longer print window titles and other control strings as text.
- A command stopped while printing in color no longer colors its next run.
- Video stops while the animation is paused and continues from the same frame.

## [0.2.0] - 2026-12-25

### Added
- Golden frame snapshots, performance budgets, Ruff/mypy configs, pre-commit hooks, CI lint/type/build checks and an asciinema demo.
- Rocking coffee liquid with travelling ripples and moving highlights in angled/top mug views, and latte art that gently follows the liquid.
- `--greet [SECONDS]` for shell startup files: a short animation that leaves everything you type to the shell.
- Tag-triggered PyPI Trusted Publishing workflow, release guide (`RELEASING.md`) and release metadata checks.

### Changed
- `./neural.toml` is no longer loaded automatically, because a config can run commands and the current folder may not be trusted. Use `--config neural.toml`; `--doctor` reports an ignored file.

### Fixed
- Info text no longer slides down while paused or above 10 fps.
- Text inside hyperlinks that end with `ESC \` is no longer erased.
- `cmd:` and command panels respect quotes, e.g. `cmd:sh -c 'echo hi'`.
- Media panels accept `~` in configured paths.
- Command panels keep dim, italic, underline and reversed text, and no longer freeze on less common escape sequences.

## [0.1.0] - 2026-12-19

### Added
- Animated vector scenes (mug, water tank), images/GIFs, videos, live command and code panels beside fetch output.
- Config files (`./neural.toml`, `~/.config/animated-fetch/config.toml`), layouts, `--doctor`, `--new-scene`, `--new-config`.
- Render-time interpolation between 10 Hz simulation ticks, per-scene `sim_hz`, state-preserving resize, and crossfaded scene/egg transitions.
- Interactive pause, next scene, ANSI screenshot and help keys.
- Scene descriptions/options in `--list`, ANSI-aware info soft-wrap, `--panel` overrides, in-place resize redraw.
- Shell completion scripts for bash, zsh and fish, plus a packaged man page (`--man`).
- Gallery plugin discovery through `animated_fetch.scenes` / `animated_fetch.logos` entry points.

### Changed
- Core remains stdlib-only; Pillow, rich and wcwidth stay optional extras.
- Invalid config, CLI options and plugins report friendly errors and never break the prompt.
