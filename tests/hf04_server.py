"""Exercise saved history and navigation against a disposable, synthetic profile."""

import base64
from collections.abc import Iterator
import hashlib
from contextlib import contextmanager
from pathlib import Path
import socket
from tempfile import mkdtemp
from threading import Thread
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from baton import db, marks, projects, task_questions
from baton.chat_history import ChatHistory
from baton.machines import MachineStore
from baton.routes import chat
from baton.task_store import Task, TaskStore, pr_number
from hf16_fixture import LiveReplay
from hf17_fixture import DecisionReplay
from hf18_fixture import TurnReplay
from hf20_fixture import DebateReplay
from hf21_fixture import worker_lineage

_COPY = {"key": "sample/atlas@ab12cd34", "label": "Atlas", "branch": "layout", "fork": ""}
_REFERENCE = 1_798_344_000
_MAX_MESSAGE_ID = (1 << 53) - 1  # JavaScript's largest safe integer.
# Fixed CI snapshots. The fixture never contacts a forge.
_CHECKS = {42: "passed", 43: "passed", 44: "failed", 45: "pending"}
_PAGES = (
    "/", "/index.html", "/chat", "/chat/{id}", "/agents", "/workbench",
    "/projects", "/projects/{id}", "/p/{id}", "/p/{owner}/{repo}",
    "/tasks", "/tasks/{id}", "/files", "/files/{id}", "/settings", "/settings/{section}",
)
_ASSETS = {
    "index.html": "text/html",
    "assets/client.js": "text/javascript",
    "assets/diagram.html": "text/html",
    "assets/appearance.js": "text/javascript",
    "assets/client.css": "text/css",
    "assets/huo.svg": "image/svg+xml",
}
_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src data:; img-src 'self' data:; frame-src 'self'; "
           "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

# Each environment answers independently. No production account route, quota file or CLI is used.
_ACCOUNT_SAMPLES = {
    ("codex", "pc"): {"state": "ready", "quota": {"remaining": 72, "resetMinutes": 130}},
    ("codex", "sandbox"): {"state": "ready"},
    ("claude-code", "pc"): {"state": "ready", "quota": {"remaining": 5, "resetMinutes": 35}},
    ("claude-code", "sandbox"): {"state": "signed-out"},
    ("gemini", "pc"): {"state": "unknown"},
    ("gemini", "sandbox"): {"state": "unavailable"},
}

# Project only the composer fields used by the picker. Calling the live groups helper
# could discover CLIs and record newly seen models, even on a GET.
_STANDARD = ["low", "medium", "high"]
_CATALOGUES = {
    "codex": {
        "groups": [{"provider": "fav", "models": ["Astra"]},
                   {"provider": "codex", "models": ["Astra-mini", "Astra-preview"]}],
        "labels": {"Astra": "Astra", "Astra-mini": "Astra Mini", "Astra-preview": "Astra Preview"},
        "efforts": {"Astra": [*_STANDARD, "xhigh"], "Astra-mini": [], "Astra-preview": []},
        "fast": ["Astra"], "fav": ["Astra"], "disabled": ["Astra-preview"],
    },
    "claude-code": {
        "groups": [{"provider": "claude-code", "models": ["Opus", "Sonnet"]}],
        "labels": {"Opus": "Opus", "Sonnet": "Sonnet"},
        "efforts": {"Opus": [*_STANDARD, "max"], "Sonnet": _STANDARD},
        "fast": ["Opus"], "fav": [],
    },
    "gemini": {
        "groups": [{"provider": "gemini", "models": ["Neon", "Flash"]}],
        "labels": {"Neon": "Neon", "Flash": "Flash"}, "efforts": {"Neon": _STANDARD, "Flash": []},
        "fast": [], "fav": [],
    },
    "opencode": {
        "groups": [{"provider": "ollama", "models": ["ollama/local"]},
                   {"provider": "opencode-go", "models": ["opencode-go/orbit"]}],
        "labels": {"ollama/local": "Local", "opencode-go/orbit": "Orbit"}, "efforts": None,
        "fast": [], "fav": [],
    },
}


def _earlier_messages() -> Iterator[str]:
    """The offline fixture generates the same older rows one page at a time."""
    yield "Where did we put the amber lighthouse?"
    yield "The opening illustration is on the first page of the atlas."
    reviews = (
        ("How does map {} look at half size?", "The coast remains clear. The smallest labels need more space."),
        ("Are the rivers on map {} easy to follow?", "Yes. The longest river now runs uninterrupted from the hills to the bay."),
        ("What changed on map {}?", "The key is closer to the border.\n\nThat leaves more room for the islands."),
        ("Which route should we highlight on map {}?", "Mark the footpath between the two headlands."),
    )
    for number in range(2, 601):
        prompt, answer = reviews[(number - 2) % len(reviews)]
        yield prompt.format(number)
        yield answer


_RELEASE = r"""Readers can switch conversations without losing their place or an unsent draft. **All 160 maps passed** the checks in [guide.md](docs/guide.md#L2).

## Atlas release

| Layer | Maps | Status |
| --- | ---: | --- |
| Coast | 96 | Ready |
| Hills | 64 | Ready |

The coverage ratio is $\frac{96+64}{160}=1$.

```ts file="src/atlas.ts"
export const layers = ["Coast", "Hills"];
export const ready = (passed: number) => passed === 160;
```

```diff title="src/atlas.ts"
@@ -1 +1 @@
-const maps = 159;
+const maps = 160;
```

```mermaid
flowchart LR
  A[Atlas] --> B[Check maps]
  B --> C[Publish]
```

```html
<section>
  <h2>Atlas field guide</h2>
  <p><strong>160 maps</strong> ready to explore.</p>
</section>
```

![Coast and headlands](atlas/coast.svg)

The [release check](src/atlas.ts#L2) now covers both layers."""


def _work_trace() -> list[dict]:
    # Simulate the event stream before persistence. Saved history limits tools per turn.
    paths = ["docs/guide.md", "src/atlas.ts", *(f"maps/{n:03d}.json" for n in range(3, 161))]
    events = [{"id": str(i), "kind": "read", "name": "Read", "title": path, "status": "completed"}
              for i, path in enumerate(paths, 1)]
    lines = ["Checking 160 maps", *(f"ok {i}  {path}" for i, path in enumerate(paths, 1)), "160 maps verified."]
    return [*events,
            {"id": "index", "kind": "other", "title": "Checked the atlas index", "status": "completed",
             "output": "Atlas index: 160 entries, 0 duplicates."},
            {"id": "verify", "kind": "execute", "title": "npm run verify:maps", "status": "completed",
             "output": "\n".join(lines), "exitCode": 0}]


def _seed(data: Path) -> None:
    """Fixed keys, chronology and ordering across OSes, independent of the wall clock."""
    checks = [
        ("conversation list", "Resize the sidebar without moving the active conversation."),
        ("title bar", "Keep the project label and shorten only the conversation title."),
        ("message list", "Read an earlier answer while another message arrives."),
        ("draft", "Switch conversations and check that the unsent text stays with its author."),
        ("focus ring", "Open the menu with Enter and return to the same control with Escape."),
        ("details panel", "Close the panel and return to the same line in the transcript."),
        ("empty conversation", "Show the empty state without borrowing content from another thread."),
        ("unavailable thread", "Keep the other conversations reachable when a saved link is missing."),
    ]
    messages = list(_earlier_messages())
    for display in ("a desktop", "a narrow window", "a phone"):
        for feature, check in checks:
            messages.extend([f"How should I check the {feature} on {display}?", check])
    messages[-2] = "Check all 160 maps and explain the fallback for an unavailable thread."
    messages[-1] = ("**All 160 maps passed.** The [release check](src/atlas.ts#L2) covers both layers.\n\n"
                    + messages[-1])
    threads = [
        ("pilot-a", "Layout and keyboard navigation", "codex", "Astra", messages),
        ("pilot-b", "Release notes", "claude-code", "Opus", [
            "What should the release notes highlight?",
            _RELEASE,
        ]),
        ("pilot-empty", "New conversation", "gemini", "Neon", []),
        ("pilot-done", "Retired prototype", "codex", "Astra", [
            "Which prototype was retired?", "The early split view.",
        ]),
        ("pilot-archive", "Earlier design", "claude-code", "Opus", [
            "How did we verify the download?", "Compare the checksum with the release manifest.",
        ]),
    ]
    projects.change(data, "sample/atlas", name="Atlas")

    def completed(key, title, agent, model, number, request, summary, added, removed):
        when = _REFERENCE + (number - 42) * 60
        return Task(
            id=key, repo="sample/atlas", title=title, details=request, agent=agent, model=model,
            where="local", status="done", created_at=when, finished_at=when + 10, chat_thread_id="pilot-a",
            summary=summary, pr_url=f"https://github.com/sample/atlas/pull/{number}", merged=number in {42, 43},
            diff_stat={"files": 2, "insertions": added, "deletions": removed},
        )

    TaskStore(data).save_many([
        completed("pilot-review", "Align the workspace", "codex", "Astra", 42,
                  "Align the conversation and draft area with the project header.",
                  "Aligned the conversation and draft area with the project header.", 86, 24),
        Task(
            id="pilot-access", repo="sample/atlas", title="Review visual snapshots",
            details="Compare the mobile layout at both text sizes.", agent="claude-code", model="Opus",
            where="local", status="running", created_at=_REFERENCE + 30, chat_thread_id="pilot-a",
            summary="The larger text now wraps without clipping the controls.",
            questions=[{"id": "snapshots", "state": "pending", "text": "Approve the updated mobile snapshots?",
                        "options": ["Approve", "Revise"], "asked_at": _REFERENCE + 31, "deadline": _REFERENCE + 300}],
        ),
        completed("pilot-keys", "Restore keyboard focus", "gemini", "Neon", 43,
                  "Return focus to the selected conversation after closing search.",
                  "Restored keyboard focus when search closes.", 32, 9),
        completed("pilot-tabs", "Keep related tabs open", "codex", "Astra", 44,
                  "Keep related tabs open when switching workers.",
                  "Kept both tabs open. The keyboard navigation check needs review.", 23, 11),
        completed("pilot-sheet", "Fit the mobile sheet", "claude-code", "Opus", 45,
                  "Keep the panel within the mobile viewport.",
                  "Adjusted the sheet height for small screens.", 17, 4),
        Task(
            id="pilot-notes", repo="sample/atlas", title="Prepare release notes",
            details="Summarise the workspace changes.", agent="claude-code", model="Opus",
            where="local", status="queued", created_at=_REFERENCE - 60, chat_thread_id="pilot-b",
            summary="Describe the new shortcuts and saved reading position.",
        ),
    ])
    # A new profile would otherwise initialise its inbox timestamp on the first list GET.
    marks.seen(data, now=_REFERENCE)
    with db.connect(data) as conn:
        for index, (tid, title, agent, model, history) in enumerate(threads):
            updated = _REFERENCE - 3600 * index
            start = updated - 30 * len(history)
            conn.execute(
                """INSERT INTO chat_threads (id, title, agent, model, effort, folder_key, folder_label,
                   mode, session_id, created_at, updated_at) VALUES (?, ?, ?, ?, 'high', ?, ?, 'confirm', '', ?, ?)""",
                (tid, title, agent, model, _COPY["key"], _COPY["label"], start, updated),
            )
            conn.executemany(
                """INSERT INTO chat_messages (thread_id, role, content, reasoning, meta, created_at)
                   VALUES (?, ?, ?, '', '', ?)""",
                [(tid, "user" if i % 2 else "assistant", text, start + i * 30)
                 for i, text in enumerate(history, start=1)],
            )
        conn.execute("INSERT INTO chat_groups (id, name, created_at) VALUES ('review', 'Review', ?)", (_REFERENCE,))
        conn.execute("UPDATE chat_threads SET group_id = 'review', done_at = ? WHERE id = 'pilot-done'", (_REFERENCE,))
        conn.execute("UPDATE chat_threads SET archived_at = ? WHERE id = 'pilot-archive'", (_REFERENCE,))
        conn.execute("UPDATE chat_threads SET pinned_at = ?, pull = 'sample/atlas#42 merged' WHERE id = 'pilot-a'", (_REFERENCE,))


def _worker(task: Task) -> dict:
    # Freeze the decision at the same instant for both the offline and loopback samples.
    pending = task_questions.pending(task.questions, now=_REFERENCE + 200)
    status = task.status
    if status == "running":
        status = "waiting" if pending else "working"
    pull = None
    if task.pr_url:
        number = pr_number(task.pr_url)
        pull = {"number": number, "title": task.title, "checks": _CHECKS[number], "merged": task.merged}
    diff = task.diff_stat or {}
    return {
        "id": task.id, "title": task.title, "agent": task.agent, "model": task.model,
        "status": status, "summary": task.summary, "request": task.details,
        "lineage": worker_lineage(status, task.details, task.summary),
        "decision": pending["text"] if pending else "", "pull": pull,
        "added": diff.get("insertions", 0), "removed": diff.get("deletions", 0),
    }


def _message_page(conn, thread_id: str, *, before: int, limit: int) -> list[dict]:
    # The thread/id index seeks directly to the exclusive boundary. Only reverse this bounded page.
    rows = conn.execute(
        """SELECT id, role, content, created_at FROM chat_messages
           WHERE thread_id = ? AND id < ? ORDER BY id DESC LIMIT ?""",
        (thread_id, before, limit),
    ).fetchall()
    return [dict(row) for row in reversed(rows)]


class _PilotHistory(ChatHistory):
    def get_thread(self, thread_id: str, *, debate_limit: int = 0):
        tid = thread_id.strip()
        if tid != "pilot-a":
            thread = super().get_thread(tid, debate_limit=debate_limit)
            if thread and tid == "pilot-b":
                thread["messages"][-1]["tools"] = _work_trace()
            return thread
        # Keep the normal chat handler, but do not load a long transcript just to slice its tail.
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT id, folder_key FROM chat_threads WHERE id = ?", (tid,)).fetchone()
            if row is None:
                return None
            recent = _message_page(conn, tid, before=_MAX_MESSAGE_ID + 1, limit=48)
            recent[-1]["tools"] = _work_trace()
            return {**dict(row), "messages": recent}

    def list_threads(self, **filters):
        # A regular Huo page gets copy branches from its folder list at startup.
        # This isolated page knows one synthetic copy and needs no directory access.
        rows = super().list_threads(**filters)
        for row in rows:
            if row["folder_key"] == _COPY["key"]:
                row["branch"] = _COPY["branch"]
        return rows


def add_read_routes(app: FastAPI, data: Path, live=None, turns=None, *, prefix=""):
    @app.get(prefix + "/api/pilot-accounts")
    def account(request: Request, agent: str, target: str):
        if request.query_params.multi_items() != [("agent", agent), ("target", target)]:
            raise HTTPException(422, "Expected agent and target")
        session = _ACCOUNT_SAMPLES.get((agent, target))
        if session is None:
            raise HTTPException(404, "Unknown account sample")
        return JSONResponse({"agent": agent, "target": target, **session}, headers={"Cache-Control": "no-store"})

    @app.get(prefix + "/api/agent-models")
    def models(request: Request, agent: str, composer: str):
        if composer != "1" or len(request.query_params.multi_items()) != 2:
            raise HTTPException(422, "Only composer catalogues are available")
        if agent not in _CATALOGUES:
            raise HTTPException(404, "Unknown agent")
        return JSONResponse({**_CATALOGUES[agent], "profile": {"agent": agent}}, headers={"Cache-Control": "no-store"})

    @app.get(prefix + "/api/chat-threads/{thread_id}/messages")
    def older(thread_id: str, before: int = Query(gt=0, le=_MAX_MESSAGE_ID)):
        if turns and turns.supports(thread_id):
            return JSONResponse({"id": thread_id, "before": before, "messages": turns.older(thread_id, before)},
                                headers={"Cache-Control": "private, no-store"})
        with db.connect(data) as conn:
            extra = live.extra(thread_id) if live else []
            if not any(m["id"] == before for m in extra) and not conn.execute(
                "SELECT 1 FROM chat_messages WHERE id = ? AND thread_id = ?", (before, thread_id)
            ).fetchone():
                raise HTTPException(404, "Unknown message cursor")
            page = _message_page(conn, thread_id, before=before, limit=100)
            if extra:
                page = (page + [m for m in extra if m["id"] < before])[-100:]
        return JSONResponse({"id": thread_id, "before": before, "messages": page},
                            headers={"Cache-Control": "no-store"})

    @app.get(prefix + "/api/pilot-details/{thread_id}")
    def details(thread_id: str):
        ctx = app.state.ctx
        if not ctx.chat_history.who(thread_id):
            raise HTTPException(404)
        workers = [_worker(task) for task in ctx.store.for_thread(thread_id)]
        return JSONResponse({
            "id": thread_id, "workers": workers,
            "pulls": [worker["pull"] for worker in workers if worker["pull"]],
            "added": sum(worker["added"] for worker in workers),
            "removed": sum(worker["removed"] for worker in workers),
        }, headers={"Cache-Control": "no-store"})

    @app.get(prefix + "/api/pilot-resources")
    def resources():
        # Project only the synthetic tasks. File excerpts are fixed strings, never path lookups.
        tasks = [
            {"id": task.id, "title": task.title, "project": _COPY["label"], "status": task.status,
             "summary": task.summary, "threadId": task.chat_thread_id}
            for task in app.state.ctx.store.api_overview()
            if task.repo == "sample/atlas" and task.id in {"pilot-review", "pilot-notes"}
        ]
        excerpts = [
            {"id": "pilot-guide", "project": _COPY["label"], "path": "docs/navigation.md",
             "excerpt": "# Navigation\n\nUse the project list to open a conversation. Go back to return to the same project."},
            {"id": "pilot-keys", "project": _COPY["label"], "path": "src/shortcuts.ts",
             "excerpt": 'export const shortcuts = {\n  search: "Ctrl+K",\n  focus: "F6",\n} as const;'},
        ]
        return JSONResponse({"tasks": tasks, "files": excerpts}, headers={"Cache-Control": "no-store"})


def serve(files: dict[str, bytes], name: str):
    policy = _POLICY
    if name == "assets/diagram.html":
        script = files[name].partition(b"<script>")[2].partition(b"</script>")[0]
        digest = base64.b64encode(hashlib.sha256(script).digest()).decode("ascii")
        policy = ("sandbox allow-scripts; frame-ancestors 'self'; default-src 'none'; "
                  f"script-src 'sha256-{digest}'; style-src 'unsafe-inline'; img-src data:")
    return Response(files[name], media_type=_ASSETS[name], headers={
        "Content-Security-Policy": policy, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    })


def _pilot_app(data: Path, dist: Path | None, live: LiveReplay | None = None,
               decisions: DecisionReplay | None = None, turns: TurnReplay | None = None,
               debates: DebateReplay | None = None) -> FastAPI:
    # No application startup, CLI probes, live agents or production write routes.
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    app.state.ctx = SimpleNamespace(
        settings=SimpleNamespace(data_dir=data), chat_history=_PilotHistory(data),
        store=TaskStore(data), machines=MachineStore(data), looks=SimpleNamespace(now=set()),
        agent_chats=SimpleNamespace(for_thread=lambda _tid: None), chat_keeper=None, chat_folders=lambda: [_COPY],
    )
    if live:
        live.register(app, data)
    if decisions:
        if live is None:
            raise ValueError("Decision replay requires live sessions")
        decisions.register(app, live)
    if turns:
        if live is None or decisions is not None:
            raise ValueError("Turn replay needs a dedicated live session")
        turns.register(app, live, _message_page)
    if debates:
        if turns is None:
            raise ValueError("Debate replay requires turn replay")
        debates.register(app, live, turns, _CATALOGUES)
    listing = live.project(chat.chat_threads_list, decisions=bool(decisions), turns=turns,
                           debates=bool(debates)) if live else chat.chat_threads_list
    app.get("/api/chat-threads")(listing)
    app.get("/api/chat-threads/{thread_id}/card")(chat.chat_thread_card)
    app.get("/api/chat-threads/{thread_id}")(live.project(chat.chat_threads_get, turns=turns) if live else chat.chat_threads_get)

    add_read_routes(app, data, live, turns)

    if dist is not None:
        root = Path(dist).resolve(strict=True)
        files = {}
        for name in _ASSETS:
            path = (root / name).resolve(strict=True)
            if not path.is_relative_to(root):
                raise ValueError(f"Pilot file outside build directory: {name}")
            files[name] = path.read_bytes()

        # Nested entry URLs need root-relative assets. The standalone sample keeps its own URLs.
        files["index.html"] = files["index.html"].replace(b'="./assets/', b'="/assets/')

        async def index():
            return serve(files, "index.html")

        for page in _PAGES:
            app.get(page)(index)

        @app.get("/assets/{name}")
        async def asset(name: str):
            key = "assets/" + name
            if key not in files:
                raise HTTPException(404)
            return serve(files, key)

    return app


@contextmanager
def pilot_server(tmp_path: Path, dist: Path | None = None, *, live: LiveReplay | None = None,
                 decisions: DecisionReplay | None = None, turns: TurnReplay | None = None,
                 debates: DebateReplay | None = None) -> Iterator[str]:
    """Yield the loopback origin, optionally serving the reviewed web pilot on that same origin."""
    # pytest holds database connections until fixture teardown. It also owns profile cleanup.
    directory = Path(mkdtemp(prefix="hf04-", dir=tmp_path))
    with db.held_open(directory):
        _seed(directory)
        app = _pilot_app(directory, dist, live, decisions, turns, debates)
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False,
                                                timeout_graceful_shutdown=1))
        with socket.create_server(("127.0.0.1", 0)) as listener, db.connect(directory) as observer:
            # Use one independent connection for both reads. Even a hidden commit by a GET must fail the pilot.
            version = observer.execute("PRAGMA data_version").fetchone()[0]
            port = listener.getsockname()[1]
            worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            worker.start()
            try:
                yield f"http://127.0.0.1:{port}"
            finally:
                if live:
                    live.close()
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive(), "The pilot server did not shut down"
                assert observer.execute("PRAGMA data_version").fetchone()[0] == version, "Pilot changed the database"
