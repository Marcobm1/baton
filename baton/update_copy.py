"""HX-99: the copy apart where a new version of Huo is tested, with an environment of its own.

Until now the updater pulled the new version into the folder that is running and tested it there: for the length of
the tests the files were the new ones and the process the old one, and new tasks had to wait. Here the version is
tested in a second folder, and `self_update.py` moves the one that runs only when it passed.

    <data folder>/update-copy/repo       a clone that knows only the running folder: no remote, no branch, no GitHub
    <data folder>/update-copy/env        a virtual environment made from its pyproject.toml
    <data folder>/update-copy/env.json   what that environment was made from

- The clone shares no Git folder with the one that runs (a linked worktree would): nothing done there can reach it.
- The environment is made again, from nothing, when pyproject.toml or Python change, and when there was a doubt about
  it. So a version is also proved to install on its own.
- A failure here says nothing of the version. It is a `CopyTrouble`, and the updater tries again later.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil

_log = logging.getLogger(__name__)
FOLDER = "update-copy"
TROUBLE = "copy apart: "
FROM = "refs/remotes/origin/main"           # what the updater has just fetched, in the folder that runs
KEPT = "refs/huo/tested"                    # and its name in the copy
ROOM = 1024 ** 3                            # free bytes an environment needs to be made: it takes about 250 MB, and the tests write too
MAKE, INSTALL = 300, 1200
# The tests must be of the new code: that is asked from outside the copy, so only what is installed can answer.
WHERE = "import pathlib, sys, baton; sys.exit(pathlib.Path(baton.__file__).resolve().parents[1] != pathlib.Path(sys.argv[1]).resolve())"


class CopyTrouble(RuntimeError):
    """The copy could not be prepared. The version was not tried."""

    def __init__(self, why: object):
        super().__init__(f"{TROUBLE}{why}")


class Copy:
    def __init__(self, place: Path, python: Path, run: Callable[..., str]):
        self.place, self.maker, self.run = Path(place), python, run
        self.repo, self.env, self.stamp = self.place / "repo", self.place / "env", self.place / "env.json"

    @property
    def python(self) -> Path:
        return self.env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

    def around(self) -> dict[str, str]:
        """What a program run here has different from Huo itself. Git never looks for a repository above the copy."""
        return {"PYTHONPATH": "", "VIRTUAL_ENV": str(self.env), "GIT_CEILING_DIRECTORIES": str(self.place)}

    def ready(self, source: Path, target: str) -> None:
        """The files of `target`, which `source` has fetched, and an environment with what they ask for."""
        try:
            self.place.mkdir(parents=True, exist_ok=True)
            self.sweep()
            self.files(source, target)
            self.environment()
        except (OSError, RuntimeError) as exc:
            self.doubt()
            raise CopyTrouble(exc) from exc

    def files(self, source: Path, target: str) -> None:
        def git(*args: str) -> str:
            return self.run(self.repo, ["git", *args], "git " + args[0], env=self.around())

        if not (self.repo / ".git").is_dir():
            if self.repo.exists():
                shutil.rmtree(self.repo)
            self.repo.mkdir()
            git("init", "-q")
        git("fetch", "-q", "--no-tags", "--force", str(source), f"{FROM}:{KEPT}")
        git("checkout", "-q", "--force", "--detach", target)
        git("clean", "-ffdxq")
        if git("rev-parse", "HEAD") != target:
            raise RuntimeError("the files are not those of the new version")

    def _made_from(self) -> dict[str, Any]:
        asked = (self.repo / "pyproject.toml").read_bytes()
        return {"pyproject": hashlib.sha256(asked).hexdigest(), "python": sys.version, "repo": str(self.repo)}

    def environment(self) -> None:
        now = self._made_from()
        try:
            made = json.loads(self.stamp.read_text(encoding="utf-8")) if self.python.exists() else None
        except (OSError, ValueError):           # silent: it is not known what it was made from, so it is made again
            made = None
        if made != now:
            self.doubt()
            if shutil.disk_usage(self.place).free < ROOM:
                raise RuntimeError("not enough room on the disk")
            self.run(self.place, [self.maker, "-m", "venv", "--clear", str(self.env)], "new environment", timeout=MAKE, env=self.around())
            self.run(self.repo, [self.python, "-m", "pip", "install", "-q", "--no-input", "-e", ".[dev]"], "pip install",
                     timeout=INSTALL, env=self.around())
        self.run(self.place, [self.python, "-c", WHERE, str(self.repo)], "which code it runs", env=self.around())
        if made != now:
            self.stamp.write_text(json.dumps(now), encoding="utf-8")

    def doubt(self) -> None:
        """The environment is made again before the next version."""
        self.stamp.unlink(missing_ok=True)

    def sweep(self) -> int:
        """End what an earlier run left alive here: the workers of one that was cut, or the tests of a Huo that restarted."""
        inside, ended = os.path.normcase(str(self.env)) + os.sep, 0
        for process in psutil.process_iter(["cmdline"]):
            program = (process.info["cmdline"] or [""])[0]
            if os.path.normcase(program).startswith(inside):
                try:
                    process.kill()
                    ended += 1
                except psutil.Error:            # silent: it ended by itself meanwhile
                    continue
        if ended:
            _log.info("Ended %d processes left in the copy where new versions are tested.", ended)
        return ended
