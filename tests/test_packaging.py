"""Publish-readiness checks for metadata and repository docs."""

from __future__ import annotations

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
