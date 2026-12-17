from __future__ import annotations

import shutil

from .base import ProviderError
from .command import CommandProvider


class NeofetchProvider:
    def __init__(self, args: list[str] | None = None, timeout: float = 8.0) -> None:
        self.args = args if args is not None else ["--stdout", "--off"]
        self.timeout = timeout

    def fetch(self) -> list[str]:
        if not shutil.which("neofetch"):
            raise ProviderError("neofetch is not installed")
        return CommandProvider("neofetch", ["neofetch", *self.args], self.timeout).fetch()
