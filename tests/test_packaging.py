"""Publish-readiness checks for metadata and repository docs."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_metadata_is_publish_ready():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    assert project["readme"] == "README.md"
    assert project["license"] == "MIT"
    assert project["authors"] and project["keywords"] and project["classifiers"]
    assert project.get("urls")
    assert "animated-fetch" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "pip install animated-fetch" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_repository_docs_and_ci_are_present():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Bishoy Ehab" in license_text
    assert (ROOT / "CHANGELOG.md").exists()
    assert (ROOT / "CONTRIBUTING.md").exists()
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pytest" in workflow and "3.11" in workflow


def test_core_version_is_consistent_for_020_release():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = data["project"]["version"]
    assert version == "0.2.0"
    init = (ROOT / "animated_fetch" / "__init__.py").read_text(encoding="utf-8")
    assert f'__version__ = "{version}"' in init
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{version}]" in changelog
    man = (ROOT / "animated_fetch" / "man" / "animated-fetch.1").read_text(encoding="utf-8")
    assert f"animated-fetch {version}" in man.splitlines()[0]


def test_core_readme_and_release_runbook_are_pypi_ready():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "](previews/" not in readme
    for name in ("mug-side", "mug-angled", "mug-top", "water-tank"):
        assert (
            f"https://raw.githubusercontent.com/BeshoyEhab/animated-fetch/main/previews/{name}.gif"
            in readme
        )
    assert "https://img.shields.io/pypi/v/animated-fetch" in readme
    assert "actions/workflows/ci.yml/badge.svg" in readme
    assert "pipx install animated-fetch" in readme
    assert "pipx inject animated-fetch animated-fetch-gallery" in readme
    runbook = (ROOT / "RELEASING.md").read_text(encoding="utf-8")
    assert "publish.yml" in runbook
    assert "Repository: `animated-fetch`" in runbook
    assert "Environment name: `pypi`" in runbook


def test_release_tag_checker_accepts_current_version_and_rejects_mismatch():
    script = ROOT / "scripts" / "check_release.py"
    assert script.exists()
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    ok = subprocess.run([sys.executable, str(script), f"v{version}"], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    bad = subprocess.run([sys.executable, str(script), "v999.0.0"], capture_output=True, text=True)
    assert bad.returncode == 1
    assert "does not match package version" in bad.stderr


def test_publish_workflow_uses_tag_trusted_publishing_and_changelog_release():
    workflow = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    assert "tags:" in workflow and '- "v*"' in workflow
    assert "workflow_dispatch" not in workflow
    assert "python scripts/check_release.py" in workflow
    assert "python -m ruff check animated_fetch tests" in workflow
    assert "python -m mypy animated_fetch" in workflow
    assert "python -m pytest -q" in workflow
    assert "python -m build" in workflow
    assert "python -m twine check dist/*" in workflow
    assert "pypa/gh-action-pypi-publish@release/v1" in workflow
    assert "id-token: write" in workflow
    assert "name: pypi" in workflow
    assert "https://pypi.org/p/animated-fetch" in workflow
    assert "CHANGELOG.md" in workflow
    assert "gh release create" in workflow
    assert "password:" not in workflow and "PYPI_API_TOKEN" not in workflow
