"""HF-24. Two fixed Atlas comparisons, independent of the disk and of HF-23 edits."""

from difflib import unified_diff
from hashlib import sha256
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

from baton import workbench
from hf23_fixture import _TEXT

# The whole completed task (routes/work.py), or the last checkpoint pair of
# this conversation (routes/workbench.py). No caller chooses either endpoint.
Source = Literal["task", "turn"]
_PAIRS = {"task": "pilot-review:base..pr42", "turn": "pilot-a:last:before..after"}
_ATLAS = "src/atlas.ts"
_GUIDE = "docs/guide.md"
_KEYS = "src/shortcuts.ts"
_BINARY = "data/sample.bin"
_REGIONS = ("bay", "cliffs", "delta", "harbour", "highlands", "ridge", "summit", "valley")
_TILES = {
    f"maps/{region}/tile-{number:02}.json": "deleted" if number == 12 else "added"
    for region in _REGIONS for number in range(1, 13)
}


def _inventory(source: Source, version: int) -> dict:
    # Like numstat, the list needs no patch text. Only the first file can advance.
    files = {
        _ATLAS: ("modified", 3 + int(version > 0), 3),
        _GUIDE: ("modified", 1, 1),
        _KEYS: ("added", 4, 0) if source == "task" else ("modified", 1, 1),
    }
    if source == "task":
        files[_BINARY] = ("binary", 0, 0)
        for path, status in _TILES.items():
            files[path] = (status, 1, 0) if status == "added" else (status, 0, 1)
    return files


def _comparison(source: Source, version: int, path: str) -> tuple[str, str]:
    # The task and the last turn reach the same release from different starting points.
    if path in _TILES:
        tile = '{"id": "' + path.removeprefix("maps/").removesuffix(".json") + '"}'
        return ("", tile) if _TILES[path] == "added" else (tile, "")
    after = _TEXT[path]
    if path == _ATLAS:
        threshold = ">= 96" if source == "task" else ">= 160"
        selection = "items" if source == "task" else "items.filter(layer => layer.checked > 0)"
        before = (after.replace("=== 160", threshold)
                  .replace("  name: string;", "    name: string;")
                  .replace("items.filter(layer => layer.maps === layer.checked)", selection))
        if version:
            after = f"// Atlas release candidate {version}\n" + after
    elif path == _GUIDE:
        old = "Check the coast." if source == "task" else "Check each layer."
        before = after.replace("Include both the coast and the hills.", old)
    else:
        before = "" if source == "task" else after.replace("F6", "F5")
    return before, after


def _lines(source: Source, version: int, path: str) -> list[dict]:
    if path == _BINARY:
        return []
    before, after = _comparison(source, version, path)
    diff = list(unified_diff(before.splitlines(), after.splitlines(), lineterm=""))
    # Huo's reader keeps the optional function name only. The pilot shows the full range.
    headers = (line for line in diff if line.startswith("@@ "))
    rows = workbench.patch_rows("\n".join(diff))["rows"]
    kinds = {"@": "hunk", " ": "context", "+": "add", "-": "remove"}
    return [{"kind": kinds[kind], "old": old or 0, "new": new or 0,
             "text": next(headers) if kind == "@" else text}
            for kind, old, new, text in rows]


def add_review(app: FastAPI, preview) -> None:
    versions = dict.fromkeys(_PAIRS, 0)
    lock = Lock()

    def advance(source: Source):
        with lock:
            versions[source] += 1

    app.state.hf24_advance = advance  # External change in a test only. No HTTP equivalent.

    def snapshot(source: Source):
        with lock:
            version = versions[source]
        revision = sha256(f"{_PAIRS[source]}:{version}".encode()).hexdigest()
        return version, revision

    async def check_request(request: Request):
        # Same-origin GETs often omit Origin. Reject contradictory browser metadata.
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if (request.headers.getlist("origin") not in ([], [origin])
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        if request.headers.getlist("x-huo-build") not in ([], [preview.baseline["server"]]):
            raise HTTPException(409, "Server build changed")
        params = request.query_params
        expected = {"source"} if request.url.path.endswith("/list") else {"source", "revision", "path"}
        if set(params) != expected or len(params.multi_items()) != len(expected):
            raise HTTPException(422, "Unexpected review parameters")

    router = APIRouter(prefix="/pilot/api/review", dependencies=[Depends(check_request)])

    @router.get("/list")
    async def listing(source: Source):
        version, revision = snapshot(source)
        files = [{"path": path, "status": status, "added": added, "removed": removed}
                 for path, (status, added, removed) in _inventory(source, version).items()]
        return {"source": source, "revision": revision, "files": files}

    @router.get("/patch")
    async def patch(source: Source, revision: str, path: str):
        version, current = snapshot(source)
        if revision != current:
            raise HTTPException(409, "Review changed")
        if path not in _inventory(source, version):
            raise HTTPException(404, "Unknown Atlas change")
        return {"source": source, "revision": revision, "path": path, "lines": _lines(source, version, path)}

    app.include_router(router)
