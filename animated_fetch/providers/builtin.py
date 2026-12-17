"""Dependency-free system info, so the panel is never empty."""

from __future__ import annotations

import getpass
import os
import platform
import socket

CY, RS = "\x1b[36m", "\x1b[0m"


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


class BuiltinProvider:
    def __init__(self, proc_root: str = "/proc", os_release: str = "/etc/os-release") -> None:
        self.proc_root, self.os_release = proc_root, os_release

    def _os_name(self) -> str:
        for line in _read(self.os_release).splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
        return platform.system() or "unknown"

    def _uptime(self) -> str | None:
        try:
            secs = int(float(_read(os.path.join(self.proc_root, "uptime")).split()[0]))
        except (IndexError, ValueError):
            return None
        h, m = divmod(secs // 60, 60)
        return f"{h} hours, {m} mins" if h else f"{m} mins"

    def _cpu(self) -> str | None:
        for line in _read(os.path.join(self.proc_root, "cpuinfo")).splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
        return None

    def _memory(self) -> str | None:
        info = {}
        for line in _read(os.path.join(self.proc_root, "meminfo")).splitlines():
            key, _, rest = line.partition(":")
            try:
                info[key] = int(rest.split()[0])
            except (IndexError, ValueError):
                pass
        if "MemTotal" not in info or "MemAvailable" not in info:
            return None
        total, used = info["MemTotal"] / 1048576, (info["MemTotal"] - info["MemAvailable"]) / 1048576
        return f"{used:.2f} GiB / {total:.2f} GiB ({used / total:.0%})"

    def fetch(self) -> list[str]:
        try:
            user = getpass.getuser()
        except Exception:
            user = "user"
        rows = [("User", f"{user}@{socket.gethostname()}"), ("OS", self._os_name()),
                ("Kernel", platform.release()), ("Shell", os.path.basename(os.environ.get("SHELL", "")) or None),
                ("CPU", self._cpu()), ("Memory", self._memory()), ("Uptime", self._uptime()),
                ("Python", platform.python_version())]
        return [f"{CY}{k:<7}{RS}{v}" for k, v in rows if v]
