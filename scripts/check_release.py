"""Check that a release tag matches every place the version is written.

Usage: python scripts/check_release.py v0.2.0
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def problems(tag: str) -> list[str]:
    project = tomllib.loads(read("pyproject.toml"))["project"]
    version = project["version"]
    errors = []
    if tag != f"v{version}":
        errors.append(f"tag {tag} does not match package version v{version}")
    runtime = re.search(r'^__version__ = "([^"]+)"', read("animated_fetch/__init__.py"), re.M)
    if runtime is None or runtime.group(1) != version:
        errors.append(f"animated_fetch/__init__.py: __version__ is not {version}")
    if f"## [{version}]" not in read("CHANGELOG.md"):
        errors.append(f"CHANGELOG.md has no section for {version}")
    if f"animated-fetch {version}" not in read("animated_fetch/man/animated-fetch.1").splitlines()[0]:
        errors.append(f"the man page header is not animated-fetch {version}")
    return errors


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: check_release.py <tag>", file=sys.stderr)
        return 2
    errors = problems(argv[0])
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print(f"Release metadata OK for {argv[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
