"""HX-94: which models an agent has begun to offer lately, for the word "new" beside them in the lists.

Nobody says since when a model exists, so Huo keeps the day it first saw each. The first list it sees of an agent is
what there was: nothing in it is new.
"""
from __future__ import annotations

import json
import time
from collections.abc import Iterable
from pathlib import Path

from . import db

KEY = "models_seen_"
NEW_FOR = 14 * 86400
MOST = 2000


def fresh(data_dir: Path, agent: str, models: Iterable[str], now: float | None = None) -> set[str]:
    """Those of `models` that were not there two weeks ago."""
    now, models = time.time() if now is None else now, list(models)
    try:
        seen = json.loads(db.meta_value(data_dir, KEY + agent) or "{}")
    except ValueError:
        seen = {}
    if not isinstance(seen, dict):
        seen = {}
    first, added = not seen, [m for m in models if m not in seen]
    if added:
        seen |= dict.fromkeys(added, 0 if first else round(now))
        db.set_meta_value(data_dir, KEY + agent, json.dumps(dict(list(seen.items())[-MOST:])))
    return {m for m in models if isinstance(at := seen.get(m), (int, float)) and at > now - NEW_FOR}
