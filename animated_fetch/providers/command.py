from __future__ import annotations

import subprocess

from ..frame import sanitize_text
from .base import ProviderError


class CommandProvider:
    """Run any command and use its stdout as the info lines."""

    def __init__(self, name: str, argv: list[str], timeout: float = 3.0) -> None:
        self.name, self.argv, self.timeout = name, argv, timeout

    def fetch(self) -> list[str]:
        try:
            proc = subprocess.run(self.argv, capture_output=True, text=True, timeout=self.timeout)
        except FileNotFoundError as exc:
            raise ProviderError(f"{self.name}: not found ({exc.filename})") from exc
        except subprocess.TimeoutExpired as exc:
            raise ProviderError(f"{self.name}: timed out after {self.timeout}s") from exc
        if proc.returncode != 0:
            raise ProviderError(f"{self.name}: exit code {proc.returncode}")
        return [sanitize_text(line).rstrip() for line in proc.stdout.splitlines()]
