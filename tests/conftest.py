"""Pytest fixtures shared across integration tests.

The tests run Stage 1 and Stage 3 against the bundled `reference-materials/data-samples/`
data using a per-test isolated workdir under pytest's tmp_path, so they never
touch the agency's actual `out/` folder.
"""
from __future__ import annotations
import os
import sys
import shutil
import subprocess
from pathlib import Path

import pytest


# Make `scripts/lib` importable directly so tests can call the helpers without
# spawning a subprocess where they don't need to.
SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))


@pytest.fixture(scope="session")
def skill_root() -> Path:
    """Absolute path to the skill root (the directory holding SKILL.md)."""
    return SKILL_ROOT


@pytest.fixture(scope="session")
def sample_data(skill_root: Path) -> Path:
    """Path to the bundled CSV sample folder used by every test."""
    p = skill_root / "reference-materials" / "example-data"
    assert p.is_dir(), f"Sample data folder not found at {p}"
    return p


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    """A fresh, isolated workdir for each test."""
    d = tmp_path / "wd"
    d.mkdir()
    return d


def run_stage1(skill_root: Path, workdir: Path, *args: str) -> subprocess.CompletedProcess:
    """Run generate_data.py with the given extra args. Returns the completed
    process; the caller asserts on returncode + reads the workdir for outputs.
    """
    cmd = [
        sys.executable, str(skill_root / "scripts" / "generate_data.py"),
        "--client", "acme",
        "--source", str(skill_root / "reference-materials" / "example-data"),
        "--workdir", str(workdir),
    ] + list(args)
    env = {**os.environ, "MPLBACKEND": "Agg"}   # don't pop a window for charts
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(skill_root), env=env)


def run_stage3(skill_root: Path, workdir: Path, output: Path,
                *args: str) -> subprocess.CompletedProcess:
    """Run build_deck.py against an existing analysis in workdir."""
    cmd = [
        sys.executable, str(skill_root / "scripts" / "build_deck.py"),
        "--client", "acme",
        "--workdir", str(workdir),
        "--output", str(output),
    ] + list(args)
    env = {**os.environ, "MPLBACKEND": "Agg"}
    return subprocess.run(cmd, capture_output=True, text=True, cwd=str(skill_root), env=env)


# Expose the helpers on the conftest module so tests can `from conftest import ...`.
__all__ = ["run_stage1", "run_stage3"]
