# Changelog

All notable changes to `animated-fetch` are documented here.
This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and semantic versioning.

## [Unreleased]

### Added
- Golden frame snapshots, performance budgets, Ruff/mypy configs, pre-commit hooks, CI lint/type/build checks and an asciinema demo.
- Rocking coffee liquid with travelling ripples and moving highlights in angled/top mug views, and latte art that gently follows the liquid.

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
