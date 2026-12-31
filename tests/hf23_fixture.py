"""HF-23. One disposable Atlas project, only with the signed-in rehearsal enabled."""

from itertools import islice
import json
from pathlib import Path
import re
import stat
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from baton import file_views, text_search, workbench

# Only these paths can ever be requested. Neither a folder key nor a host path is accepted.
_TEXT = {
    "docs/navigation.md": "# Navigation\n\nUse the project list to open a conversation. Go back to return to the same project.",
    "docs/guide.md": """# Atlas field guide

Check every map before publishing. Include both the coast and the hills.

## Release checklist

- Confirm the map count for each layer.
- Open the project report and check the totals.
- Keep the previous export until the review is complete.

## Map coverage

| Layer | Maps | Checked |
| --- | ---: | ---: |
| Coast | 96 | 96 |
| Hills | 64 | 64 |
| **Total** | **160** | **160** |

## Quick check

```ts
const passed = 96 + 64;
const ready = passed === 160;
```
""",
    "docs/long.md": "".join(f"Waypoint {i}\n" for i in range(1, 201)),
    "src/atlas.ts": """export const layers = ["Coast", "Hills"];
export const ready = (passed: number) => passed === 160;

type Layer = {
  name: string;
  maps: number;
  checked: number;
};

const atlas: Layer[] = [
  { name: "Coast", maps: 96, checked: 96 },
  { name: "Hills", maps: 64, checked: 64 },
];

// Keep incomplete layers out of the release.
export function release(items: Layer[]) {
  const complete = items.filter(layer => layer.maps === layer.checked);
  const passed = complete.reduce((sum, layer) => sum + layer.checked, 0);

  return {
    passed,
    ready: ready(passed),
    layers: complete.map(layer => layer.name),
  };
}

export const report = release(atlas);
""",
    "src/shortcuts.ts": 'export const shortcuts = {\n  search: "Ctrl+K",\n  focus: "F6",\n} as const;',
}
_FILES = {*_TEXT, "data/large.txt", "data/sample.bin"}
_DIRS = {"", *(path.partition("/")[0] for path in _FILES)}
_MAX_JSON = 6 * workbench.MAX_TEXT + 2048  # Even a control character can take six bytes in JSON.


def _allowed(root: Path, path: str, directory: bool) -> bool:
    if path not in (_DIRS if directory else _FILES) or workbench.secret(path):
        return False
    # inside() accepts links that stay inside. This rehearsal refuses links altogether,
    # including a replaced parent directory, Windows junctions and hard-linked files.
    target = root
    try:
        for part in ("", *Path(path).parts):
            target = target / part
            info = target.lstat()
            if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return False
            if stat.S_ISREG(info.st_mode):
                return not directory and target == root / path and info.st_nlink == 1
            if not stat.S_ISDIR(info.st_mode):
                return False
    except OSError:
        return False
    return directory


def _read(root: Path, path: str) -> dict:
    if not _allowed(root, path, False):
        raise HTTPException(404, "Unknown Atlas file")
    item = workbench.read_file(root, path)
    result = {key: item[key] for key in ("path", "kind", "text", "size", "cut")}
    result["mark"] = item.get("mark", "") if path in _TEXT and item["kind"] == "text" and not item["cut"] else ""
    return result


def _hits(root: Path, q: str):
    find = re.compile(text_search.expression(q, word=False, regex=False), re.IGNORECASE)
    before = min(text_search.BEFORE, text_search.WIDE - len(q))
    # The fixed inventory bounds the work even when nothing matches. Search the same
    # previews the reader sees, with no command, index, regular expression input or git.
    for path in sorted(_FILES):
        if not _allowed(root, path, False):
            continue
        if find.search(path):
            yield {"path": path, "line": 0, "text": path}
        item = workbench.read_file(root, path)
        if item["kind"] != "text":
            continue
        for number, line in enumerate(item["text"].split("\n"), 1):
            match = find.search(line)
            if not match:
                continue
            start = max(0, match.start() - before)
            yield {"path": path, "line": number, "text": line[start:start + text_search.WIDE]}


async def _edit(request: Request) -> dict:
    if request.headers.get("content-type", "").partition(";")[0].lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > _MAX_JSON:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        edit = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(400, "Invalid JSON") from exc
    if (not isinstance(edit, dict) or edit.keys() != {"path", "text", "mark"}
            or not all(isinstance(value, str) for value in edit.values()) or not edit["mark"]
            or "\0" in edit["text"]):
        raise HTTPException(400, "Expected path, text and mark")
    return edit


def _check_size(current: dict, text: str) -> None:
    # Keep a complete preview after file_views.write restores the original CRLF and BOM.
    before = current["text"]
    crlf = current["size"] - len(before.encode("utf-8"))
    out = text.replace("\r\n", "\n")
    if crlf * 2 > before.count("\n"):
        out = out.replace("\n", "\r\n")
    if before.startswith("\ufeff") and not out.startswith("\ufeff"):
        out = "\ufeff" + out
    try:
        size = len(out.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise HTTPException(400, "Expected UTF-8 text") from exc
    if size > workbench.MAX_TEXT:
        raise HTTPException(413, "Text too large")


def _seed_files(root: Path) -> None:
    root.mkdir(mode=0o700)
    for path, text in _TEXT.items():
        target = root / path
        target.parent.mkdir(exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="")
    (root / "data").mkdir()
    (root / "data/large.txt").write_bytes(b"x" * (workbench.MAX_TEXT + 1))
    (root / "data/sample.bin").write_bytes(b"\0Atlas\xff")


def add_files(app: FastAPI, root: Path, preview) -> None:
    if not root.exists():
        _seed_files(root)
    app.state.hf23_root = root
    ctx = app.state.ctx
    # read_file reads the preview and its mark separately. Keep saves out of that interval.
    edits = Lock()

    async def same_origin(request: Request):
        origin = request.headers.get("origin")
        if (origin is not None or request.method == "POST") and origin != f"{request.url.scheme}://{request.url.netloc}":
            raise HTTPException(403, "Expected the rehearsal origin")

    router = APIRouter(prefix="/pilot/api/files", dependencies=[Depends(same_origin)])

    @app.exception_handler(workbench.WorkbenchError)
    async def refused(request: Request, error: workbench.WorkbenchError):
        return JSONResponse({"detail": error.key}, status_code=error.status)

    @router.get("/tree")
    def tree(path: str = ""):
        # A .git would make list_dir ask git for ignores. Atlas is never a repository.
        if not _allowed(root, path, True) or workbench.is_repo(root):
            raise HTTPException(404, "Unknown Atlas directory")
        listing = workbench.list_dir(root, path)
        prefix = path + "/" if path else ""
        entries = [{key: entry[key] for key in ("name", "dir", "ignored")}
                   for entry in listing["entries"] if _allowed(root, prefix + entry["name"], entry["dir"])]
        return {"path": path, "more": listing["more"], "entries": entries}

    @router.get("/read")
    def read(path: str):
        with edits:
            return _read(root, path)

    @router.get("/search")
    def search(q: str = Query(min_length=1, max_length=200)):
        if not q.strip() or any(c in q for c in "\r\n\0"):
            raise HTTPException(422, "Expected a single search term")
        limit = text_search.EACH
        hits = list(islice(_hits(root, q), limit + 1))
        return {"more": len(hits) > limit, "hits": hits[:limit]}

    async def checked_edit(request: Request):
        if not request.headers.get("x-baton-csrf", "").isascii():
            raise HTTPException(403, "Invalid CSRF token")
        ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
        return await _edit(request)

    @router.post("/save")
    def save(request: Request, edit: Annotated[dict, Depends(checked_edit)]):
        path = edit["path"]
        with edits:
            # The release could have been rolled back while receiving the request.
            snapshot = preview.active
            if (not snapshot or request.headers.getlist("x-huo-pilot") != [snapshot.digest]
                    or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
                raise HTTPException(409, "Inactive rehearsal")
            current = _read(root, path)
            if not current["mark"]:
                raise HTTPException(403, "Read-only file")
            _check_size(current, edit["text"])
            saved = file_views.write(root, path, edit["text"], edit["mark"])
        return {"mark": saved["mark"]}

    app.include_router(router)
