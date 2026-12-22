"""HX-98: where a program of the PATH is, remembered for half a minute.

`shutil.which` asks the disk for every folder of the PATH with every ending (".exe", ".cmd"...): on Windows some two
thousand questions and 10 ms each time, and one page of a chat asked it ten times. What is found is looked at again each
time, so a program that is gone is not given; one just installed shows up within `KEEP`.
"""
from __future__ import annotations

import os
import shutil
import time
from typing import Any

KEEP = 30.0
_found: dict[tuple[Any, ...], tuple[float, str | None]] = {}


def which(name: str) -> str | None:
    """`shutil.which(name)`. Another PATH, or another `shutil.which` (the tests), is another question."""
    key = (name, os.environ.get("PATH"), os.environ.get("PATHEXT"), shutil.which)
    kept, now = _found.get(key), time.monotonic()
    if kept is not None and now < kept[0] and (kept[1] is None or os.path.isfile(kept[1])):
        return kept[1]
    path = shutil.which(name)
    if len(_found) > 200:
        _found.clear()
    _found[key] = (now + KEEP, path)
    return path
