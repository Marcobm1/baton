"""HF-26. Signed-in Atlas rehearsal. Only the transport and data are synthetic."""

import asyncio
from dataclasses import dataclass, field
import json
import re
import secrets
from threading import Lock
from types import SimpleNamespace
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

from baton import pulls

_REPO = "sample/atlas"
_ME = "Robin"
_FIELDS = {"comment": {"text"}, "review": {"event", "text"}, "merge": set(),
           "watch": {"watching"}, "link": {"thread"}}
_EVENTS = {"APPROVE": "approve", "REQUEST_CHANGES": "changes", "COMMENT": "comment"}


@dataclass
class Item:
    number: int
    title: str
    author: str
    label: str
    body: str
    thread: str | None = None
    branch: str = ""
    added: int = 0
    removed: int = 0
    job: str = ""
    result: str = "SUCCESS"
    state: str = "open"
    conflict: bool = False
    permission: str = "WRITE"
    watching: bool = False
    comments: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    revision: str = field(default_factory=lambda: secrets.token_hex(32))
    sha: str = ""

    def __post_init__(self):
        if self.branch:
            self.sha = secrets.token_hex(20)

    def repository(self):
        # Supply GitHub's raw policy inputs. Huo computes the verdict and the reason.
        node = {"__typename": "PullRequest" if self.branch else "Issue", "id": str(self.number),
                "number": self.number, "title": self.title, "author": {"login": self.author},
                "viewerDidAuthor": self.author == _ME, "body": self.body, "ended": self.state.upper()}
        if self.branch:
            decision = next((r["event"] for r in reversed(self.reviews)
                             if r["sha"] == self.sha and r["event"] != "comment"), "")
            blocked = self.result != "SUCCESS" or decision != "approve"
            job = {"__typename": "StatusContext", "context": self.job, "state": self.result, "isRequired": True}
            node.update(state=self.state.upper(), baseRefName="main", headRefName=self.branch,
                        headRefOid=self.sha, additions=self.added, deletions=self.removed,
                        mergeable="CONFLICTING" if self.conflict else "MERGEABLE",
                        mergeStateStatus="BLOCKED" if blocked else "CLEAN",
                        reviewDecision={"approve": "APPROVED", "changes": "CHANGES_REQUESTED"}.get(
                            decision, "REVIEW_REQUIRED" if self.result == "SUCCESS" else None),
                        statusCheckRollup={"state": self.result, "contexts": {"nodes": [job]}})
        return {"nameWithOwner": _REPO, "viewerPermission": self.permission,
                "squashMergeAllowed": True, "issueOrPullRequest": node}

    def summary(self, one=None):
        one = one or pulls.shape(self.repository(), _ME)
        return {"kind": one["kind"], "number": self.number, "title": self.title,
                "author": self.author, "state": self.state, "labels": [self.label],
                "checks": one.get("checks", {}).get("state"),
                "conflict": self.conflict, "commentCount": len(self.comments),
                "thread": self.thread, "watching": self.watching}

    def detail(self):
        one = pulls.shape(self.repository(), _ME)
        merge = one.get("merge", {})
        jobs = one.get("checks", {}).get("items", [])
        # Keep literal plain text, including the markup sample, for the client's text renderer.
        return {**self.summary(one), "revision": self.revision, "sha": self.sha, "base": one.get("base", ""),
                "branch": self.branch, "body": self.body, "added": self.added, "removed": self.removed,
                "comments": self.comments.copy(), "reviews": self.reviews.copy(),
                "jobs": [{"name": job["name"], "state": job["state"]} for job in jobs],
                "canMerge": merge.get("can", False), "reason": merge.get("why", ""),
                "canReview": self.state == "open" and one["can"].get("verdict", False),
                "canComment": self.state == "open" and one["can"]["comment"]}


def _samples():
    green = Item(46, "Keep map labels readable", "Mira", "maps", "Space labels at half size.",
                 "pilot-b", "map-labels", 28, 8, "Map snapshots")
    green.comments.append({"author": "Sam", "text": "The harbour names are easier to read."})
    green.reviews.append({"author": "Ivo", "text": "The coast looks clear.", "event": "approve", "sha": green.sha})
    focus = Item(51, "Keyboard focus on mobile", "Ivo", "accessibility",
                 "Return focus after closing the map sheet.", "pilot-a")
    focus.comments.append({"author": "Mira", "text": "Check <b>focus</b> with a hardware keyboard."})
    items = [
        green,
        Item(44, "Keep related tabs open", "Sam", "navigation", "Preserve tabs when switching workers.",
             "pilot-a", "related-tabs", 23, 11, "Keyboard navigation", "FAILURE", watching=True),
        Item(45, "Fit the mobile sheet", "Mira", "mobile", "Keep the panel inside the viewport.",
             "pilot-a", "mobile-sheet", 17, 4, "Mobile snapshots", "PENDING"),
        Item(47, "Resolve map legend overlap", "Ivo", "maps", "Move the key away from the islands.",
             None, "legend", 12, 4, "Map snapshots", conflict=True),
        Item(48, "Protect the release branch", _ME, "release", "Restrict changes to release settings.",
             None, "release-rules", 4, 1, "Validate rules", permission="READ"),
        Item(42, "Align the workspace", "Sam", "layout", "Align the draft area with the header.",
             "pilot-a", "layout", 86, 24, "Desktop snapshots", state="merged"),
        Item(43, "Restore keyboard focus", "Ivo", "accessibility", "Restore focus after closing search.",
             "pilot-a", "keyboard", 32, 9, "Keyboard navigation", state="merged"),
        focus,
        Item(52, "Add a scale bar", "Sam", "maps", "Show distance on the coast map."),
        Item(53, "Fix the print margin", "Mira", "print", "Keep the map inside the page.", state="closed"),
    ]
    return {item.number: item for item in items}


class OfflineHub:
    """The only synchronous write available to Pulls is a conditional, in-memory merge."""

    def __init__(self, item, data_dir):
        self.item = item
        self.settings = SimpleNamespace(data_dir=data_dir)

    def invalidate_pulls(self, repo):
        assert repo == _REPO

    def merge(self, repo, number, sha, method, *, credits):
        assert (repo, number, method) == (_REPO, self.item.number, "squash")
        if sha != self.item.sha:
            raise pulls.PullError("moved")
        self.item.state = "merged"
        self.item.watching = False


class OfflinePulls(pulls.Pulls):
    """Exercise one(), act() and their checks without a GitHub client or token."""

    async def _send(self, method, path, body=None):
        item = self.hub.item
        assert method == "POST"
        if path == "/graphql":
            assert body["variables"] == {"owner": "sample", "name": "atlas", "number": item.number}
            return 200, {"data": {"repository": item.repository(), "viewer": {"login": _ME}}}
        note = {"author": _ME, "text": body["body"]}
        if path == f"/repos/{_REPO}/issues/{item.number}/comments":
            item.comments.append(note)
        elif path == f"/repos/{_REPO}/pulls/{item.number}/reviews":
            if body["commit_id"] != item.sha:
                raise pulls.PullError("moved")
            item.reviews.append({**note, "event": _EVENTS[body["event"]], "sha": body["commit_id"]})
        else:
            raise AssertionError("Unexpected transport operation")
        return 201, {}


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid pull request action")


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


async def _body(request: Request, action: str):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 65536:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(isinstance(body, dict) and action in _FIELDS)
        _require(body.keys() == {"revision", "sha"} | _FIELDS[action])
        _require(isinstance(body["revision"], str) and re.fullmatch("[0-9a-f]{64}", body["revision"]))
        _require(isinstance(body["sha"], str) and re.fullmatch("(?:[0-9a-f]{40})?", body["sha"]))
        if action == "watch":
            _require(isinstance(body["watching"], bool))
        if action == "link":
            _require(body["thread"] in (None, "pilot-a", "pilot-b"))
        if action == "review":
            _require(body["event"] in _EVENTS.values())
        if "text" in body:
            _require(isinstance(body["text"], str) and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", body["text"]))
            text = body["text"].strip()
            _require((text or body.get("event") == "approve") and len(text.encode("utf-16-le")) <= 4000)
            body["text"] = text
        return body
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error


def add_pulls(app: FastAPI, preview):
    ctx = app.state.ctx
    items = _samples()
    # TestClient may use separate event loops. Serialize all reads and writes in worker
    # threads so two PRs cannot claim the same chat at once.
    lock = Lock()

    def advance(number):
        with lock:
            item = items[number]
            assert item.branch and item.state == "open"
            item.sha = secrets.token_hex(20)
            item.result = "PENDING"
            item.revision = secrets.token_hex(32)

    app.state.hf26_advance = advance

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")

    async def check(request: Request):
        pinned(request)
        origin = f"{request.url.scheme}://{request.url.netloc}"
        post = request.method == "POST"
        if (request.headers.getlist("origin") not in ([[origin]] if post else [[], [origin]])
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        if post:
            tokens = request.headers.getlist("x-baton-csrf")
            if len(tokens) != 1 or not tokens[0].isascii():
                raise HTTPException(403, "Invalid CSRF token")
            ctx.check_post(request, tokens[0])
        if "number" in request.path_params and request.query_params:
            raise HTTPException(422, "Unexpected parameters")

    def get_item(number: str):
        if not re.fullmatch("[1-9][0-9]{0,7}", number) or int(number) not in items:
            raise HTTPException(404, "Unknown Atlas item")
        return items[int(number)]

    router = APIRouter(prefix="/pilot/api/pulls", dependencies=[Depends(check)])

    @router.get("/list")
    def listing(request: Request, kind: str):
        if kind not in ("pr", "issue") or request.query_params.multi_items() != [("kind", kind)]:
            raise HTTPException(422, "Expected one kind")
        with lock:
            return [item.summary() for item in items.values() if bool(item.branch) == (kind == "pr")]

    @router.get("/{number}")
    def read(number: str):
        with lock:
            return get_item(number).detail()

    @router.post("/{number}/do/{action}")
    def act(request: Request, number: str, action: str, body: Annotated[dict, Depends(_body)]):
        with lock:
            pinned(request)
            item = get_item(number)
            _require(bool(body["sha"]) == bool(item.branch))
            if body["revision"] != item.revision or body["sha"] != item.sha:
                raise HTTPException(409, "Atlas item changed")
            if action == "link":
                if item.thread != body["thread"]:
                    item.watching = False
                    item.thread = body["thread"]
            elif action == "watch":
                _require(item.branch and item.thread and item.state == "open")
                if body["watching"]:
                    if any(other is not item and other.thread == item.thread and other.watching
                           for other in items.values()):
                        raise HTTPException(422, "Chat already watching another pull request")
                item.watching = body["watching"]
            else:
                detail = item.detail()
                if ((action == "comment" and not detail["canComment"])
                        or (action == "review" and not detail["canReview"])
                        or (action == "merge" and detail["checks"] != "passed")):
                    raise HTTPException(403, "Action unavailable")
                api = OfflinePulls(OfflineHub(item, ctx.settings.data_dir))
                try:
                    if action == "merge":
                        body["method"] = "squash"
                    asyncio.run(api.act(_REPO, item.number, action, body))
                except pulls.PullError as error:
                    raise HTTPException(409 if error.key == "moved" else 403, error.key) from error
            item.revision = secrets.token_hex(32)
            return item.detail()

    app.include_router(router)
