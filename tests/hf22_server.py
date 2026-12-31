"""HF-22. Opt-in, signed-in rehearsal in a fresh Baton application, never on a user's profile."""

from contextlib import ExitStack
from dataclasses import dataclass
from html import escape
import logging
from pathlib import Path
import re
import secrets
from tempfile import mkdtemp
from unittest.mock import patch

from fastapi import Request, Response
from fastapi.responses import RedirectResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from baton import web
from baton.config import Settings
from hf04_server import _ASSETS, _COPY, _seed, add_read_routes, serve
from hf22_package import CONTRACT, load_bundle


@dataclass(frozen=True)
class Snapshot:
    digest: str
    files: dict[str, bytes]


class Preview:
    """Replace a complete immutable release at once. The previous UI here is always Jinja."""

    def __init__(self, build: str, label: str):
        self.baseline = {"client": "jinja", "entry": "/chat", "server": build}
        self.label = label
        self.generation = 0
        self.active: Snapshot | None = None

    def activate(self, directory: Path, digest: str) -> bool:
        try:
            files = load_bundle(directory, digest)
            index = files["index.html"]
            root = b'<div id="root"></div>'
            if (index.count(root) != 1 or index.count(b"</head>") != 1
                    or any(index.count(f'"./assets/{name}"'.encode()) != 1
                           for name in ("client.js", "client.css", "appearance.js", "huo.svg"))):
                raise ValueError("Incompatible HTML entry")
            # Mark this one entry only. Keep an ordinary escape link until React mounts,
            # including when the script is blocked or cannot be downloaded.
            meta = (f'<meta name="huo-build" content="{escape(self.baseline["server"])}">'
                    f'<meta name="huo-pilot" content="{CONTRACT}:{digest}">')
            link = f'<div id="root"><a href="/chat">{escape(self.label)}</a></div>'
            files["index.html"] = (index.replace(b'="./assets/', f'="/pilot/{digest}/assets/'.encode())
                                   .replace(b"</head>", meta.encode() + b"</head>").replace(root, link.encode()))
        except (OSError, ValueError) as error:
            self.rollback()
            logging.warning("Rejected web preview (%s)", type(error).__name__)
            return False
        self.generation += 1
        self.active = Snapshot(digest, files)
        return True

    def rollback(self):
        self.active = None


class Profile:
    """A second app may reopen only this disposable profile, without reseeding history."""

    def __init__(self, tmp_path: Path):
        self.root = Path(mkdtemp(prefix="hf22-", dir=tmp_path))
        self.access_key = secrets.token_urlsafe(32)
        self.seeded = False


def rehearsal(tmp_path: Path, *, language="en", files=False, review=False, git=False, pulls=False,
              terminal=False, browser=False, projects=False, inbox=False, inbox_clock=None, tasks=False,
              helpers=False, schedules=False, automations=False, learning=False, access=False, usage=False,
              machines=False, machines_clock=None, desktop=False, mobile=False,
              profile: Profile | None = None, revision: str | None = None, owner=False):
    """Run only under the test harness with lifespan off, bound to loopback."""
    profile = profile or Profile(tmp_path)
    root = profile.root
    if root.resolve().parent != tmp_path.resolve():
        raise ValueError("Rehearsal profiles cannot leave the temporary directory")
    settings = Settings(data_dir=root / "data", self_update=False, lang=language, terminal=False,
                        codex_home=root / "codex", claude_home=root / "claude", opencode_db=root / "opencode.db",
                        chat_scratch=str(root / "scratch"),
                        access_key=profile.access_key)
    # Even a disabled updater normally asks Git for the server build at startup.
    disable_sealer = projects or inbox or tasks or helpers or schedules or automations or learning or access or usage or machines or desktop or mobile
    with ExitStack() as stack:
        if revision is not None or review or git or pulls or terminal or browser or disable_sealer:
            stack.enter_context(patch.object(web.SelfUpdate, "git", return_value=revision or ""))
        if disable_sealer or owner:
            # The runner has no sealer. Only the opt-in route can open its invented keys.
            stack.enter_context(patch.object(web.project_secrets, "windows", return_value=None))
        app = web.create_app(settings)
    ctx = app.state.ctx
    if not profile.seeded:
        _seed(settings.data_dir)
        profile.seeded = True
    # Jinja can render both providers without a sandbox, CLI or host catalogue.
    ctx.find_codex_fn = ctx.find_claude_fn = lambda: "fixture"
    ctx.find_agy_fn = ctx.find_opencode_fn = lambda: None
    ctx.agent_chats.sandbox_setup = lambda *args: []
    ctx.agent_chats.sessions = lambda *args: []
    if owner:
        ctx.agent_chats.confirm_setup = lambda *args: []
        ctx.opencode_models_fn = lambda: []
    ctx.catalog_fn = lambda agent: {("Astra" if agent == "codex" else "Opus"): {"efforts": ["high"]}}
    ctx.chat_folders = lambda: [dict(_COPY, path=str(root / "atlas"))]
    ctx.models.overview = lambda lang: {"models": [], "config": {"found": False, "path": "models.json"}}
    ctx.models.active_families = lambda: []
    preview = Preview(ctx.templates.env.globals["build_id"], ctx.t["pilot_openClassic"])
    add_read_routes(app, settings.data_dir, prefix="/pilot")
    if files:
        from hf23_fixture import add_files

        add_files(app, root / "atlas", preview)
    if review:
        from hf24_fixture import add_review

        add_review(app, preview)
    if git:
        from hf25_fixture import add_git

        add_git(app, root / "git", preview)
    if pulls:
        from hf26_fixture import add_pulls

        add_pulls(app, preview)
    if terminal:
        from hf27_fixture import add_terminals

        add_terminals(app, preview)
    if browser:
        from hf28_fixture import add_browser

        add_browser(app, preview)
    if projects:
        from hf29_fixture import add_projects

        add_projects(app, preview)
    if inbox:
        from hf30_fixture import add_inbox

        add_inbox(app, preview, clock=inbox_clock)
    if tasks:
        from hf31_fixture import add_tasks

        add_tasks(app, preview)
    if helpers:
        from hf32_fixture import add_helpers

        add_helpers(app, preview)
    if schedules:
        from hf33_fixture import add_schedules

        add_schedules(app, preview)
    if automations:
        from hf34_fixture import add_automations

        add_automations(app, preview)
    if learning:
        from hf35_fixture import add_learning

        add_learning(app, preview)
    if access:
        from hf36_fixture import add_access

        add_access(app, preview)
    if usage:
        from hf37_fixture import add_usage

        add_usage(app, preview)
    if machines:
        from hf38_fixture import add_machines

        add_machines(app, preview, clock=machines_clock)

    if mobile:
        if desktop:
            raise ValueError("Choose one shell per rehearsal")
        from hf40_fixture import add_mobile, landing

        receipt_scope = add_mobile(app, preview)

    @app.get("/pilot/")
    async def entry(request: Request, thread: str = ""):
        snapshot = preview.active
        path = "/chat?thread=" + thread if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", thread) else "/chat"
        if snapshot is None:
            if mobile and thread == "pilot-empty" and request.query_params.getlist("shared") in (["1"], ["0"]):
                path = "/chat?shared=" + request.query_params["shared"]
            return RedirectResponse(path, status_code=303, headers={"Cache-Control": "no-store"})
        if mobile and thread and path != "/chat":
            path += "&amp;classic=1"
        # The same bounded return route must work if the browser blocks the script.
        index = snapshot.files["index.html"].replace(b'<a href="/chat">', f'<a href="{path}">'.encode())
        if owner:
            index = index.replace(b"<title>Huo</title>", (
                f'<title>Huo · {escape(ctx.t["owner_data"])}</title>'
                '<link rel="stylesheet" href="/review/badge.css">'
                '<script defer src="/review/started.js"></script>'
            ).encode())
        if files:
            meta = f'<meta name="huo-files" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if review:
            index = index.replace(b"</head>", b'<meta name="huo-review" content="1"></head>')
        if git:
            meta = f'<meta name="huo-git" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if pulls:
            meta = f'<meta name="huo-pulls" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if terminal:
            meta = f'<meta name="huo-terminal" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if browser:
            meta = f'<meta name="huo-browser" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if projects:
            meta = f'<meta name="huo-projects" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if inbox:
            meta = f'<meta name="huo-inbox" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if tasks:
            meta = f'<meta name="huo-tasks" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if helpers:
            meta = f'<meta name="huo-helpers" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if schedules:
            meta = f'<meta name="huo-debate-schedules" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if automations:
            meta = f'<meta name="huo-automations" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if learning:
            meta = f'<meta name="huo-learning" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if access and ctx.auth_enabled and not getattr(request.state, "looks", False):
            meta = f'<meta name="huo-access" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if usage and ctx.auth_enabled and not getattr(request.state, "looks", False):
            meta = f'<meta name="huo-usage" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if machines and ctx.auth_enabled and not getattr(request.state, "looks", False):
            meta = f'<meta name="huo-machines" content="{escape(ctx.csrf_token)}">'
            index = index.replace(b"</head>", meta.encode() + b"</head>")
        if desktop and ctx.auth_enabled and not getattr(request.state, "looks", False):
            index = index.replace(b"</head>", b'<meta name="huo-windows" content="1"></head>')
        if mobile and ctx.auth_enabled and not getattr(request.state, "looks", False):
            session = ctx.read_session(request)
            if session is None:
                return Response(status_code=401, headers={"Cache-Control": "no-store"})
            scope = receipt_scope(session)
            meta = (f'<meta name="huo-mobile" content="{escape(ctx.csrf_token)}">'
                    f'<meta name="huo-receipt-scope" content="{scope}">'
                    '<link rel="manifest" href="/manifest.webmanifest">')
            response = serve({"index.html": index.replace(b"</head>", meta.encode() + b"</head>")}, "index.html")
            # Android's built-in share form targets the existing worker. Without it
            # the POST is still rejected before the app can read any form data.
            policy = response.headers["Content-Security-Policy"]
            response.headers["Content-Security-Policy"] = policy.replace(
                "form-action 'none'", f"form-action {request.url.scheme}://{request.url.netloc}/share")
            return response
        return serve({"index.html": index}, "index.html")

    @app.get("/pilot/{release}/assets/{name}")
    async def asset(release: str, name: str):
        snapshot = preview.active
        key = "assets/" + name
        if not snapshot or release != snapshot.digest or key not in _ASSETS:
            return Response(status_code=404)
        response = serve(snapshot.files, key)
        response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        return response

    @app.get("/pilot/status")
    async def status():
        return Response(status_code=204)

    @app.middleware("http")
    async def isolate(request: Request, call_next):
        # A rehearsal cannot launch agents, start an updater or use any other write action.
        # Authentication, cookie renewal, logout, CSRF and all history reads still go through Baton.
        path = request.url.path
        if owner:
            if path == "/review" or path.startswith("/review/"):
                method = "POST" if path in {"/review/start", "/review/stop"} else "GET"
                return await call_next(request) if request.method == method else Response(status_code=405)
            if path == "/chat":
                request.state.owner_review = True
        if mobile and not preview.active and request.method == "GET" and path == "/" and not request.url.query:
            # The installed manifest always launches at /, even after rollback.
            return RedirectResponse("/chat", status_code=303, headers={"Cache-Control": "no-store"})
        if mobile and preview.active:
            if target := landing(request):
                return target
            # Retain the original pairing form and its login CSRF / origin checks.
            if (path == "/pair" and request.method in ("GET", "POST")) or (path == "/sw.js" and request.method == "GET"):
                return await call_next(request)
        if request.method == "POST" and path in ("/login", "/logout"):
            return await call_next(request)
        save = files and request.method == "POST" and path == "/pilot/api/files/save"
        git_action = git and request.method == "POST" and path == "/pilot/api/git"
        terminal_action = terminal and request.method == "POST" and path == "/pilot/api/terminals"
        render = browser and request.method == "POST" and path == "/pilot/api/browser"
        project_action = projects and request.method == "POST" and path == "/pilot/api/projects"
        inbox_action = inbox and request.method == "POST" and path == "/pilot/api/inbox"
        task_action = tasks and request.method == "POST" and path == "/pilot/api/tasks"
        helper_action = helpers and request.method == "POST" and path == "/pilot/api/helpers"
        schedule_action = schedules and request.method == "POST" and path == "/pilot/api/debate-schedules"
        automation_action = automations and request.method == "POST" and path == "/pilot/api/automations"
        learning_action = learning and request.method == "POST" and path == "/pilot/api/learning"
        private_path = ((access and path == "/pilot/api/access") or (usage and path == "/pilot/api/usage")
                        or (machines and path == "/pilot/api/machines")
                        or (mobile and path == "/pilot/api/mobile-receipt"))
        pull_action = pulls and request.method == "POST" and re.fullmatch(
            r"/pilot/api/pulls/[1-9][0-9]{0,7}/do/[a-z]+", path
        )
        if request.method not in {"GET", "HEAD"} and not (
            save or git_action or pull_action or terminal_action or render or project_action
            or inbox_action or task_action or helper_action or schedule_action or automation_action
            or learning_action or (private_path and request.method == "POST")
        ):
            return Response(status_code=405)
        history = re.fullmatch(r"/api/chat-threads(?:/[\w-]+(?:/card)?)?", path)
        # Native shells own the badge and notifications. Use the existing
        # authenticated feed from this temporary profile, even in a pop-out.
        shell_feed = (desktop or mobile) and preview.active is not None and path == "/api/app/feed"
        if not (history or shell_feed or path.startswith(("/pilot/", "/static/"))
                or path in ("/login", "/chat", "/healthz", "/manifest.webmanifest")):
            return Response(status_code=404)
        if path == "/chat":
            allowed = {"thread", "agent", "switch"}
            if mobile and not preview.active and request.query_params.multi_items() in ([("shared", "1")], [("shared", "0")]):
                allowed.add("shared")
            if mobile and request.query_params.getlist("classic") == ["1"]:
                allowed.add("classic")
            if request.query_params.keys() - allowed:
                return Response(status_code=400)
            request.state.chat_preview = preview.active is not None
        pins = request.headers.getlist("X-Huo-Pilot")
        if pins or path == "/pilot/status" or path.startswith("/pilot/api/"):
            snapshot = preview.active
            if not snapshot or pins != [snapshot.digest] or not (
                history or path == "/pilot/status" or path.startswith("/pilot/api/")
            ):
                return Response(status_code=409, headers={"Cache-Control": "no-store"})
            response = await call_next(request)
            if private_path and response.status_code >= 400:
                # Only successful responses carry JSON. Preserve session and version headers.
                headers = {k: v for k, v in response.headers.items() if k not in ("content-type", "content-length")}
                response = Response(status_code=response.status_code, headers=headers)
            response.headers["X-Huo-Pilot"] = snapshot.digest
            response.headers["Cache-Control"] = "private, no-store"
            return response
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
    return app, preview
