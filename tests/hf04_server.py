"""Exercise saved history and navigation against a disposable, synthetic profile."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import socket
from tempfile import mkdtemp
from threading import Thread
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from baton import db, marks, projects
from baton.chat_history import ChatHistory
from baton.machines import MachineStore
from baton.routes import chat
from baton.task_store import Task, TaskStore

_COPY = {"key": "sample/atlas@ab12cd34", "label": "Atlas", "branch": "layout", "fork": ""}
_REFERENCE = 1_798_344_000
_PAGES = (
    "/", "/index.html", "/chat", "/chat/{id}", "/agents", "/workbench",
    "/projects", "/projects/{id}", "/p/{id}", "/p/{owner}/{repo}",
    "/tasks", "/tasks/{id}", "/files", "/files/{id}", "/settings", "/settings/{section}",
)
_ASSETS = {
    "index.html": "text/html",
    "assets/client.js": "text/javascript",
    "assets/appearance.js": "text/javascript",
    "assets/client.css": "text/css",
    "assets/huo.svg": "image/svg+xml",
}
_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src data:; img-src 'self'; "
           "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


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
    messages = []
    for display in ("a desktop", "a narrow window", "a phone"):
        for feature, check in checks:
            messages.extend([f"How should I check the {feature} on {display}?", check])
    threads = [
        ("pilot-a", "Layout and keyboard navigation", "codex", "Astra", messages),
        ("pilot-b", "Release notes", "claude-code", "Opus", [
            "What should the release notes highlight?",
            "Readers can switch conversations without losing their place or an unsent draft.",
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
    TaskStore(data).save_many([
        Task(
            id="pilot-review", repo="sample/atlas", title="Align the workspace", details="", agent="codex",
            where="local", status="done", created_at=_REFERENCE, finished_at=_REFERENCE + 10, chat_thread_id="pilot-a",
            summary="Aligned the conversation and draft area with the project header.",
            pr_url="https://github.com/sample/atlas/pull/42", merged=True,
        ),
        Task(
            id="pilot-notes", repo="sample/atlas", title="Prepare release notes", details="", agent="claude-code",
            where="local", status="queued", created_at=_REFERENCE - 60, chat_thread_id="pilot-b",
            summary="Describe the new shortcuts and saved reading position.",
        ),
    ])
    # A new profile would otherwise initialise its inbox timestamp on the first list GET.
    marks.seen(data, now=_REFERENCE)
    with db.connect(data) as conn:
        for index, (tid, title, agent, model, history) in enumerate(threads):
            start = _REFERENCE - 3600 * index
            conn.execute(
                """INSERT INTO chat_threads (id, title, agent, model, effort, folder_key, folder_label,
                   mode, session_id, created_at, updated_at) VALUES (?, ?, ?, ?, 'high', ?, ?, 'confirm', '', ?, ?)""",
                (tid, title, agent, model, _COPY["key"], _COPY["label"], start, start + len(history)),
            )
            conn.executemany(
                """INSERT INTO chat_messages (thread_id, role, content, reasoning, meta, created_at)
                   VALUES (?, ?, ?, '', '', ?)""",
                [(tid, "user" if i % 2 else "assistant", text, start + i)
                 for i, text in enumerate(history, start=1)],
            )
        conn.execute("INSERT INTO chat_groups (id, name, created_at) VALUES ('review', 'Review', ?)", (_REFERENCE,))
        conn.execute("UPDATE chat_threads SET group_id = 'review', done_at = ? WHERE id = 'pilot-done'", (_REFERENCE,))
        conn.execute("UPDATE chat_threads SET archived_at = ? WHERE id = 'pilot-archive'", (_REFERENCE,))
        conn.execute("UPDATE chat_threads SET pinned_at = ?, pull = 'sample/atlas#42 merged' WHERE id = 'pilot-a'", (_REFERENCE,))


class _PilotHistory(ChatHistory):
    def list_threads(self, **filters):
        # A regular Huo page gets copy branches from its folder list at startup.
        # This isolated page knows one synthetic copy and needs no directory access.
        rows = super().list_threads(**filters)
        for row in rows:
            if row["folder_key"] == _COPY["key"]:
                row["branch"] = _COPY["branch"]
        return rows


def _pilot_app(data: Path, dist: Path | None) -> FastAPI:
    # Register the production handlers directly. No application startup, CLI probes, live agents or write routes.
    app = FastAPI(openapi_url=None, redirect_slashes=False)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    app.state.ctx = SimpleNamespace(
        settings=SimpleNamespace(data_dir=data), chat_history=_PilotHistory(data),
        store=TaskStore(data), machines=MachineStore(data), looks=SimpleNamespace(now=set()),
        agent_chats=SimpleNamespace(for_thread=lambda _tid: None), chat_keeper=None, chat_folders=lambda: [_COPY],
    )
    app.get("/api/chat-threads")(chat.chat_threads_list)
    app.get("/api/chat-threads/{thread_id}/card")(chat.chat_thread_card)
    app.get("/api/chat-threads/{thread_id}")(chat.chat_threads_get)

    @app.get("/api/pilot-resources")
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

        def serve(name: str):
            return Response(files[name], media_type=_ASSETS[name], headers={
                "Content-Security-Policy": _POLICY, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
            })

        async def index():
            return serve("index.html")

        for page in _PAGES:
            app.get(page)(index)

        @app.get("/assets/{name}")
        async def asset(name: str):
            key = "assets/" + name
            if key not in files:
                raise HTTPException(404)
            return serve(key)

    return app


@contextmanager
def pilot_server(tmp_path: Path, dist: Path | None = None) -> Iterator[str]:
    """Yield the loopback origin, optionally serving the reviewed web pilot on that same origin."""
    # pytest holds database connections until fixture teardown. It also owns profile cleanup.
    directory = Path(mkdtemp(prefix="hf04-", dir=tmp_path))
    with db.held_open(directory):
        _seed(directory)
        app = _pilot_app(directory, dist)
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
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive(), "The pilot server did not shut down"
                assert observer.execute("PRAGMA data_version").fetchone()[0] == version, "Pilot changed the database"
