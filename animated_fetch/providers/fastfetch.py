from __future__ import annotations

import os
import shutil

from .base import ProviderError
from .command import CommandProvider

DEFAULT_CONFIGS = ("~/.config/fastfetch/neo.jsonc", "~/.config/fastfetch/config.jsonc")


class FastfetchProvider:
    def __init__(self, config_path: str | None = None, timeout: float = 5.0) -> None:
        self.config_path, self.timeout = config_path, timeout

    def _config(self) -> str | None:
        for path in ([self.config_path] if self.config_path else list(DEFAULT_CONFIGS)):
            path = os.path.expanduser(path)
            if os.path.exists(path):
                return path
        return None

    def fetch(self) -> list[str]:
        if not shutil.which("fastfetch"):
            raise ProviderError("fastfetch is not installed")
        cfg = self._config()
        # --pipe false keeps colors although stdout is a pipe; --logo none because the art panel is the logo
        argv = ["fastfetch", "-c", cfg, "--pipe", "false", "--logo", "none"] if cfg \
            else ["fastfetch", "--pipe", "false", "--logo", "none"]
        return CommandProvider("fastfetch", argv, self.timeout).fetch()
