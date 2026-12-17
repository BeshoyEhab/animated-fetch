"""Phase 3 performance tests: lazy imports, caches, fast paths, cheaper rendering."""
from __future__ import annotations

import io
import subprocess
import sys

import pytest


def test_importing_cli_is_lazy():
    code = (
        "import sys, animated_fetch.cli; "
        "heavy = ['animated_fetch.app', 'animated_fetch.panels', 'animated_fetch.providers', "
        "'animated_fetch.scene', 'animated_fetch.config']; "
        "print([m for m in heavy if m in sys.modules])"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
