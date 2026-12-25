# Contributing

Thanks for helping improve `animated-fetch`!

## Development setup

```bash
git clone https://github.com/BeshoyEhab/animated-fetch.git
cd animated-fetch
python -m pip install -e '.[dev,unicode]'
python -m pytest -q
```

`dev` installs pytest and Pillow; `unicode` adds `wcwidth`. Runtime code in the core package must stay stdlib-only.

## Guidelines

- Keep public CLI/config defaults stable and document new flags in the README, man page and completions.
- Write a failing test first, make it pass, then run the full suite.
- Third-party scene/logo failures must never break the prompt; report them in `--list` instead.
- Keep changes focused and update `CHANGELOG.md` for user-visible changes.
- If you also change the gallery or docs, commit each repository separately.

## Releases

Maintainers: see [RELEASING.md](RELEASING.md).

## Pull requests

Include a short summary, tests you ran, and any new user-facing options. By contributing, you agree your work is licensed under the MIT License.
