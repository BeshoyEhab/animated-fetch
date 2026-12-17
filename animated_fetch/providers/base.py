from __future__ import annotations

from typing import Protocol


class ProviderError(Exception):
    """A provider could not produce lines (missing binary, timeout, bad exit code)."""


class InfoProvider(Protocol):
    def fetch(self) -> list[str]: ...


class ProviderChain:
    """Try providers in order; the first one that returns lines wins."""

    def __init__(self, providers: list[InfoProvider]) -> None:
        self.providers = providers
        self.errors: list[str] = []

    def fetch(self) -> list[str]:
        self.errors = []
        for provider in self.providers:
            name = type(provider).__name__
            try:
                lines = provider.fetch()
            except ProviderError as exc:
                self.errors.append(f"{name}: {exc}")
                continue
            except Exception as exc:  # never let a provider bug kill the prompt
                self.errors.append(f"{name}: unexpected {type(exc).__name__}: {exc}")
                continue
            if lines:
                return lines
            self.errors.append(f"{name}: produced no output")
        return []
