"""GN-105: `.env` backups must never be committed; `.env.example` stays tracked."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def _ignored(name: str) -> bool:
    # check-ignore exits 0 when the path is ignored, 1 when it is not.
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", name],
        cwd=REPO,
        capture_output=True,
    )
    assert result.returncode in (0, 1), result.stderr
    return result.returncode == 0


pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


@pytest.mark.parametrize("name", [".env", ".env.bak-20261203", ".env.local", ".env.backup"])
def test_env_files_and_backups_are_ignored(name):
    assert _ignored(name)


def test_env_example_is_not_ignored():
    assert not _ignored(".env.example")
