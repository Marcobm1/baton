"""HX-75: /settings, every setting of Huo in one page with sections and a search box, and what it tells
about itself: its log, the programs it runs, the disk it uses (`diagnostics.py`)."""

from __future__ import annotations

import asyncio
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .. import config, diagnostics, keys, own_settings, places, restart_continue, snooze, tongue
from ..agents import AGENTS
from ..api_tokens import CHAT_SCOPES, READ
from ..worktree_cleanup import MAX_DAYS
from . import agent_tools
from .deps import CTX, AppContext
from .outside import connect
from .voice import view as voice_view

router = APIRouter()
STATIC = Path(__file__).resolve().parent.parent / "static"

# (section, its name, its icon), in the order of the page.
SECTIONS = (("general", "st_general", "settings"), ("look", "st_look", "look"), ("agents", "agv_title", "bot"), ("chats", "set_chats", "chat"), ("projects", "cp_title", "projects"), ("git", "st_git", "branch"), ("voice", "voc_title", "mic"), ("mcp", "mcp_title", "plug"), ("keys", "keys_title", "keyboard"),
            ("notices", "set_notices", "bell"), ("access", "set_access", "lock"), ("storage", "st_storage", "disk"),
            ("updates", "st_updates", "reload"), ("diagnostics", "st_diagnostics", "activity"))

# What Ctrl+K finds: (id of the row, section, its name, what it says). His own small choices are added below.
_ROWS = (
    ("language", "general", "st_language", "st_language_hint"), ("device-language", "general", "st_tongue", "st_tongue_hint"), ("keep-awake", "general", "ka_title", "ka_hint"),
    ("restart-continue", "general", "rc_switch", "rc_hint"), ("places", "general", "pl_title", "pl_hint"),
    ("look-mode", "look", "theme", ""), ("look-colours", "look", "look", ""), ("look-night", "look", "st_look_night", ""), ("look-contrast", "look", "st_look_contrast", ""), ("look-ui", "look", "st_look_ui", "st_look_ui_hint"),
    ("look-chat", "look", "st_look_chat", ""), ("look-code", "look", "st_look_code", "st_look_code_hint"),
    ("look-wide", "look", "st_look_wide", "st_look_wide_hint"), ("look-lines", "look", "st_look_lines", ""),
    ("look-font", "look", "st_look_font", ""), ("look-mono", "look", "st_look_mono", ""), ("look-diff", "look", "st_look_diff", "st_look_diff_hint"), ("look-still", "look", "st_look_still", ""),
    ("look-awake", "look", "st_look_awake", "st_look_awake_hint"), ("look-buzz", "look", "st_look_buzz", "st_look_buzz_hint"),
    ("agents", "agents", "agv_title", ""), ("projects", "projects", "cp_title", "cp_list_hint"), ("project-add", "projects", "cp_add", "cp_github_hint"), ("github", "git", "ghs_title", "ghs_hint"),
    ("voice-models", "voice", "voc_models", "voc_models_hint"), ("mcp-add", "mcp", "mcp_add", "mcp_note"), ("mcp-found", "mcp", "mcp_found", "mcp_found_hint"),
    ("own-notices", "notices", "own_push", "own_push_hint"), ("notify", "notices", "ntf_title", "ntf_quiet_hours"),
    ("sessions", "access", "so_title", "dv_hint"), ("reach", "access", "dv_reach", ""), ("api-tokens", "access", "apitok_title", "apitok_hint"),
    ("outside-connect", "access", "out_connect", "out_connect_hint"), ("agent-guard", "access", "guard_title", "guard_hint"),
    ("disk", "storage", "st_disk", ""), ("worktrees", "storage", "wt_title", "wt_hint"), ("compact", "storage", "st_compact", "st_compact_hint"),
    ("copies-place", "storage", "cl_place", "cl_place_hint"), ("copies-clean", "storage", "cl_run", "cl_run_hint"), ("old-files", "storage", "cl_old", "cl_old_hint"),
    ("self-update", "updates", "update_title", ""), ("brought", "updates", "st_brought", ""), ("licences", "updates", "st_licences", ""),
    ("day", "diagnostics", "st_day", ""), ("programs", "diagnostics", "st_programs", "st_programs_top"), ("log", "diagnostics", "st_log", "st_log_find"),
    ("background-errors", "diagnostics", "bg_errors_title", ""), ("flaky-tests", "diagnostics", "flaky_title", ""),
)
_OWN = {"voice": "voice", "git": "git", "chats": "chats", "computer": "storage", "keys": "keys", "outside": "access", "clean": "storage", "awake": "general", "updates": "updates", "telegram": "notices"}
_TAGS = re.compile(r"<[^>]+>")


def rows() -> list[tuple[str, str, str, str]]:
    return [*_ROWS, *((f"key-{name}", "keys", f"keys_{name}", "") for name, one in keys.COMMANDS.items() if not one.fixed), *((f"own-{key}", _OWN[one.group], f"own_{key}", f"own_{key}_hint") for key, one in own_settings.SETTINGS.items() if one.group in _OWN)]


def find(t: dict[str, str], words: list[str], limit: int = 5) -> list[dict[str, str]]:
    """The settings whose name or explanation has all the words: those with them in the name go first."""
    names = {key: t[name] for key, name, _ in SECTIONS}
    found = []
    for row, section, name, hint in rows():
        title = t[name]
        if all(word in f"{title} {_TAGS.sub('', t.get(hint, ''))} {names[section]}".casefold() for word in words):
            found.append((not all(word in title.casefold() for word in words), {"title": title, "section": names[section], "href": f"/settings#{row}"}))
    return [one for _, one in sorted(found, key=lambda x: x[0])][:limit]


async def render(request: Request, ctx: AppContext, *, section: str = "", status_code: int = 200, notify_result: dict | None = None,
                 restart_result: dict | None = None, plain_draft: str | None = None, preferences_draft: dict | None = None,
                 api_token_created: dict | None = None, api_token_error: str = "") -> HTMLResponse:
    """The page. `section` is the one it opens on, for an answer drawn at the address of a form."""
    from .machines import _baton_repo, _flaky, investigate_href
    ask, t, cleanup = request.query_params, ctx.t, ctx.worktree_cleanup
    (enabled, days), flaky, guard, tokens, samples, brought, own = await asyncio.gather(
        asyncio.to_thread(cleanup.preferences),
        asyncio.to_thread(_flaky, ctx),
        asyncio.to_thread(ctx.guard_watch.summary) if ctx.guard_watch else asyncio.sleep(0, result=None),
        asyncio.to_thread(ctx.api_tokens.list) if ctx.api_tokens else asyncio.sleep(0, result=[]),
        asyncio.to_thread(ctx.machines.recent_samples, "local", hours=24.0, limit=5000),
        asyncio.to_thread(_brought, ctx.updater),
        asyncio.to_thread(own_settings.everything, ctx.settings.data_dir),
    )
    count, size = await asyncio.to_thread(cleanup.preview, days)
    errors = ctx.background_steps.error_report()
    saved = {"saved": "ntf_style_saved", "plain": "ntf_plain_saved", "preferences": "ntf_preferences_saved"}.get(ask.get("notify", ""))
    if notify_result is None and saved:
        notify_result = {"ok": True, "msg": t[saved]}
    cleaned = ask.get("cleaned", "")
    cleanup_notice = t["wt_saved"] if ask.get("cleanup") == "saved" else (
        t["wt_removed_one" if cleaned == "1" else "wt_removed_many"].format(count=int(cleaned)) if cleaned.isascii() and cleaned.isdigit() else "")
    freed = ask.get("freed", "")
    compacted = {"ok": True, "msg": t["st_compact_done"].format(size=human(int(freed)))} if freed.isascii() and freed.isdigit() else (
        {"ok": False, "msg": t["st_compact_failed"]} if freed == "no" else None)
    return ctx.page(
        request, "settings.html", "settings", status_code=status_code, open_section=section, own_lang=ctx.settings.lang, device_lang=tongue.now(""),
        st_sections=[(key, t[name], mark) for key, name, mark in SECTIONS],
        plain_draft=plain_draft, preferences_draft=preferences_draft,
        own=own, own_kinds=own_settings.SETTINGS, moments=snooze.chosen(own["chat_snooze"]),
        moment_words={k[5:]: v for k, v in t.items() if k.startswith("ls_m_")} | {"failed": t["chat_place_failed"]},
        agents_view=await asyncio.to_thread(agent_tools.for_page, ctx),
        notifier=ctx.notifier, notify_result=notify_result,
        restart_result=restart_result, env_file=ctx.settings.env_file,
        updater=ctx.updater, brought=brought, licences=diagnostics.licences(STATIC),
        flaky=flaky, chart=chart_rows(samples), compacted=compacted, log_place=diagnostics.tidy(str(Path(ctx.settings.data_dir) / diagnostics.LOG), str(Path.home())),
        cleanup_enabled=enabled, cleanup_days=days, cleanup_max_days=MAX_DAYS,
        cleanup_count=count, cleanup_size=size, cleanup_notice=cleanup_notice,
        background_errors=errors, guard=guard,
        investigate_href=investigate_href(errors, t, _baton_repo(ctx)),
        keep_awake=ctx.keep_awake.state() if ctx.keep_awake else None,
        keep_awake_notice=t["ka_saved"] if ask.get("awake") == "saved" else "",
        restart_continue=await asyncio.to_thread(restart_continue.enabled, ctx.store.dir),
        restart_continue_notice=t["rc_saved"] if ask.get("continue") == "saved" else "",
        places=await asyncio.to_thread(places.load, ctx.store.dir), place_agents=AGENTS,
        places_max=places.MAX_PLACES,
        places_notice={"saved": t["pl_saved"], "invalid": t["pl_invalid"]}.get(ask.get("places", ""), ""),
        auth_enabled=ctx.auth_enabled,
        signed_in=ctx.devices.list(session.device if (session := ctx.read_session(request) if ctx.auth_enabled else None) else ""),
        signed_out_notice=t["so_done"] if ask.get("signedout") == "1" else "",
        api_tokens=[one for one in tokens if one["scope"] == READ], api_token_error=api_token_error,
        api_token_created=api_token_created if api_token_created and api_token_created["scope"] == READ else None,
        voice=await asyncio.to_thread(voice_view, ctx), voice_words={key[4:]: text for key, text in t.items() if key.startswith("voc_")},
        outside=outside_view(ctx, tokens, api_token_created, ask.get("token") == "gone"),
        api_token_revoked=ask.get("token") == "revoked",
        shortcuts=ctx.shortcuts.page(), shortcut_groups=[(group, t[f"keys_group_{group}"]) for group in keys.GROUPS],
        words={key: t[key] for key in t if key.startswith(("stj_", "dvj_", "clj_"))},
    )


# HX-78: what can use the conversations: (its id, its name, the file its command goes in when it has no command to add one).
CLIENTS = (("claude-code", "Claude Code", ""), ("codex", "Codex", ""), ("gemini", "Gemini", "~/.gemini/config/mcp_config.json"),
           ("opencode", "OpenCode", "~/.config/opencode/opencode.json"), ("terminal", "", ""))


def outside_view(ctx: AppContext, tokens: list[dict[str, Any]], created: dict[str, Any] | None, gone: bool) -> dict[str, Any]:
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":        # the one without a console, which runs Huo on Windows
        python = python.with_name("python.exe")
    clients = []
    for key, name, file in CLIENTS:
        name = name or ctx.t["out_terminal"]
        ways = connect(name, python=str(python), data_dir=ctx.settings.data_dir, windows=os.name == "nt")
        clients.append({"id": key, "name": name, "file": file, "keep": ways["keep"], "way": ways[key]})
    mine = created if created and created["scope"] in CHAT_SCOPES else None
    return {"clients": clients, "tokens": [one for one in tokens if one["scope"] in CHAT_SCOPES], "gone": gone,
            "created": {**mine, "client": next((c for c in clients if c["name"] == mine["name"]), clients[-1])} if mine else None}


def _brought(updater: Any) -> list[dict[str, Any]]:
    return diagnostics.brought(updater) if updater is not None and getattr(updater, "running", "") else []


def human(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit in ("B", "KB") or size >= 100 else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def chart_rows(samples: list[dict[str, Any]], now: float | None = None) -> list[dict[str, Any]]:
    """What `_charts.html` draws of a computer's last 24 hours."""
    out = []
    for key, values in diagnostics.day(samples, time.time() if now is None else now).items():
        unit, seen = (" °C" if key == "gpu_temp_c" else "%"), [v for v in values if v is not None]
        out.append({"key": key, "path": diagnostics.path(values), "now": f"{seen[-1]:.0f}{unit}", "most": f"{max(seen):.0f}{unit}"})
    return out


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, ctx: AppContext = CTX):
    return await render(request, ctx)


@router.post("/settings/language")
async def language(request: Request, language: str = Form(""), csrf: str = Form(""), ctx: AppContext = CTX):
    """The language of the pages and of what Huo writes to him. It holds at once and after a restart."""
    ctx.check_post(request, csrf)
    try:
        await asyncio.to_thread(own_settings.put, ctx.settings.data_dir, "language", language)
    except ValueError as exc:
        raise HTTPException(400, "Unknown language") from exc
    ctx.speak(language)
    return RedirectResponse("/settings?language=saved#language", status_code=303)


@router.post("/api/settings/keys")
async def shortcuts(request: Request, ctx: AppContext = CTX):
    """HX-81: {"name", "keys": [...]} puts them, {"name", "reset": true} as they come, {"reset": true} all of them."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
        name, wanted = str(body.get("name") or ""), body.get("keys")
        if body.get("reset") is True:
            lost = await asyncio.to_thread(ctx.shortcuts.reset, name)
        else:
            lost = await asyncio.to_thread(ctx.shortcuts.put, name, wanted if isinstance(wanted, list) else [None])
    except keys.Taken as exc:
        raise HTTPException(409, ctx.t["stj_key_taken"].format(name=ctx.t["keys_" + exc.by])) from exc
    except (KeyError, ValueError, AttributeError, TypeError) as exc:
        raise HTTPException(400, ctx.t["stj_key_no"]) from exc
    return _json({"keys": ctx.shortcuts.page(), "lost": [ctx.t["keys_" + one] for one in lost]})


# HX-89: what a scope of GitHub lets a login do, in words (`ghs_can_<it>`); the ones left out are named as they are.
_SCOPES = {"repo": "repo", "public_repo": "public", "workflow": "workflow", "read:org": "org", "write:org": "org", "admin:org": "org", "delete_repo": "delete", "gist": "gist"}


def github_view(ctx: AppContext, found: dict[str, Any], gh: bool) -> dict[str, Any]:
    """The login of GitHub for the page: who, what it can do as far as GitHub says, and what to run when it is not enough."""
    t, by_hand = ctx.t, ctx.settings.token_source == "GITHUB_TOKEN"
    sign, where = "gh auth login", t["ghs_env"].format(file=ctx.settings.env_file or ".env")
    if why := found["why"]:
        text = {"token": t["ghs_none"], "login": t["ghs_refused"], "unreached": t["ghs_unreached"]}[why]
        help_ = "" if why == "unreached" else where if by_hand else t["ghs_run" if gh else "ghs_install"]
        return {"ok": False, "text": text, "about": "", "can": [], "note": help_, "command": "" if why == "unreached" or by_hand else sign}
    scopes, note, command = found["scopes"], "", ""
    if scopes is None:
        note = t["ghs_fine"]
    elif not {"repo", "public_repo"} & set(scopes) or "workflow" not in scopes:
        lacks = "workflow" if {"repo", "public_repo"} & set(scopes) else "repo"
        note, command = t["ghs_lacks_" + lacks] + " " + (where if by_hand else t["ghs_run"]), "" if by_hand else f"gh auth refresh -h github.com -s {lacks}"
    can = list(dict.fromkeys(t["ghs_can_" + _SCOPES[s]] if s in _SCOPES else s for s in scopes or []))
    about = t["ghs_from_env" if by_hand else "ghs_from_gh"] + (" " + t["ghs_expires"].format(date=found["expires"]) if found["expires"] else "")
    return {"ok": True, "text": t["ghs_in"].format(who=found["who"]), "about": about, "can": can, "note": note, "command": command}


@router.get("/api/settings/github")
async def github_login(ctx: AppContext = CTX):
    return _json(github_view(ctx, await ctx.pulls.login(), await asyncio.to_thread(config.gh_installed)))


@router.post("/api/settings/github")
async def github_again(request: Request, ctx: AppContext = CTX):
    """"Check again": after a `gh auth login`, Huo uses the new login at once."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    before = ctx.settings.github_token
    await asyncio.to_thread(ctx.settings.look_again)
    if ctx.settings.github_token != before:
        ctx.pulls.forget_all()
    return _json(github_view(ctx, await ctx.pulls.login(), await asyncio.to_thread(config.gh_installed)))


@router.post("/settings/compact")
async def compact(request: Request, csrf: str = Form(""), ctx: AppContext = CTX):
    ctx.check_post(request, csrf)
    try:
        freed: int | str = await asyncio.to_thread(diagnostics.compact, ctx.settings.data_dir)
    except diagnostics.COMPACT_ERRORS:
        freed = "no"
    return RedirectResponse(f"/settings?freed={freed}#compact", status_code=303)


def _json(data: Any) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/api/settings/log")
async def log(level: str = Query("all", max_length=8), q: str = Query("", max_length=120), ctx: AppContext = CTX):
    return _json(await asyncio.to_thread(diagnostics.log_lines, ctx.settings.data_dir, level=level, find=q))


@router.get("/api/settings/programs")
async def programs(ctx: AppContext = CTX):
    return _json(await asyncio.to_thread(diagnostics.programs, ctx))


@router.post("/api/settings/programs/end")
async def program_end(request: Request, ctx: AppContext = CTX):
    """{"pid", "since"} of a program that Huo opened and nothing of Huo owns."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
        pid, since = int(body["pid"]), float(body["since"])
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(400, "Unknown program") from exc
    if not await asyncio.to_thread(diagnostics.end_program, ctx, pid, since):
        raise HTTPException(409, ctx.t["stj_end_failed"])
    return _json({"ok": True})


@router.get("/api/settings/storage")
async def storage(ctx: AppContext = CTX):
    import shutil
    parts = await asyncio.to_thread(diagnostics.storage, ctx.settings.data_dir)
    try:
        disk = await asyncio.to_thread(shutil.disk_usage, ctx.settings.data_dir)
        free, total = disk.free, disk.total
    except OSError:
        free = total = 0
    return _json({"parts": parts, "free": free, "total": total})
