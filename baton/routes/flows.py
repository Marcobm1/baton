"""HX-80: Tasks > Scheduled > Workflows: write one, begin it, follow its runs and answer them (docs/workflows.md).

The page is drawn by `static/flows.js` from what these addresses say. Every change needs the page's token. What a
workflow may name (projects, agents, commands) is looked at here when it is saved, with the same rules as a scheduled
message; `flows.py` reads its shape and `flow_runs.py` runs it.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import chat_rules, flows
from .. import recurring as rc
from ..agent_chat import CHAT_AGENTS
from ..agents import AGENTS, repo_key
from ..chat_approvals import thread_href
from ..flow_runs import ALIVE, ASKING, FORK, OTHERS, PAUSED, Line, Run, in_words
from ..flows import AGENT, ASK, COMMAND
from ..project_commands import of as commands_of
from ..tongue import under
from . import chat as chats
from . import outside as outside_routes
from . import recurring as scheduled
from .deps import CTX, AppContext
from .flow_steps import commands
from .once import message_key
from .tasks import Refused
from .workbench import private

router = APIRouter()
PAGE, API = "/tasks/workflows", "/api/workflows"


async def _body(request: Request, ctx: AppContext) -> dict[str, Any]:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    size = request.headers.get("content-length", "")
    if not size.isdecimal() or int(size) > 4 * flows.MAX_BODY:
        raise HTTPException(413, ctx.t["fl_err_long"])
    return await chats._json_body(request)


# ------------------------------------------------------------------ what the page shows

def _began(ctx: AppContext, run: Run, names: dict[str, str]) -> dict[str, str]:
    if not run.began:
        return {"text": ctx.t["fl_by_hand"], "href": ""}
    return {"text": names.get(run.began) or ctx.t["rt_gone"], "href": f"{scheduled.PAGE}#tpl-{run.began}" if run.began in names else ""}


def _row(ctx: AppContext, run: Run, names: dict[str, str]) -> dict[str, Any]:
    return {"id": run.id, "flow": run.flow_id, "name": run.name, "state": run.state, "at": min(run.at, len(run.steps)), "of": len(run.steps), "why": in_words(ctx.t, run.why),
            "step": run.steps[run.at]["name"] if run.at < len(run.steps) else "", "about": run.about, "began": _began(ctx, run, names),
            "created": run.created_at, "changed": run.changed_at, "ended": run.ended_at}


def _line(ctx: AppContext, run: Run, x: Line) -> dict[str, Any]:
    step, more = run.steps[x.step], x.more
    out = {"id": x.id, "n": x.step, "name": step["name"], "do": step["do"], "state": x.state, "began": x.began_at, "ended": x.ended_at, "until": x.until, "result": x.result,
           **{k: more[k] for k in ("exit", "command", "note", "text", "met", "way", "goes", "time", "most", "late") if k in more},
           "waits": in_words(ctx.t, more.get("waits", "")), "wrong": in_words(ctx.t, more.get("wrong", "")), "said": ctx.t.get(more.get("said", ""), "")}
    if step["do"] == ASK:
        out |= {"choices": step["choices"], "takes_note": bool(step.get("note"))}
    if step["do"] == AGENT:
        first = step
        while first.get("go_on"):
            first = run.steps[flows.index(run.steps, first["go_on"])]
        out |= {"agent": AGENTS.get(first["agent"], first["agent"]), "link": thread_href(first["agent"], x.thread_id) if x.thread_id else "",
                "live": chats._live_state(ctx, x.thread_id) if x.thread_id and not x.ended_at else ""}
    return out


def _detail(ctx: AppContext, run: Run) -> dict[str, Any]:
    svc = ctx.flows
    lines = svc.lines(run.id)
    now = svc.now_at(run)
    presses = ["stop"] if run.state in ALIVE else []
    if run.state == PAUSED:
        about_others = now is not None and run.steps[run.at]["do"] == COMMAND and run.trust in (OTHERS, FORK)
        presses = [*(["allow"] if about_others and run.trust == OTHERS else [] if about_others else ["again"]), "skip", "stop"]
    return _row(ctx, run, ctx.recurring.names()) | {
        "lines": [_line(ctx, run, x) for x in lines], "coming": [{"name": s["name"], "do": s["do"]} for s in run.steps[run.at + (now is not None):]] if run.state in ALIVE else [],
        "asks": now.id if run.state == ASKING and now is not None else 0, "presses": presses, "outside": bool(run.trust),
        "given": [{"label": v["label"], "text": (run.given.get(v["name"]) or {}).get("text", "")} for v in run.body["start"]]}


def _all(ctx: AppContext) -> dict[str, Any]:
    svc, sched, t = ctx.flows, ctx.recurring, ctx.t
    templates, zone = sched.list(), sched.zone()
    names, runs = {x.id: x.title for x in templates}, svc.recent()
    kept = flows.every(ctx.settings.data_dir)
    return {"flows": [{"id": f["id"], "name": f["name"], "start": f["start"], "steps": [{"name": s["name"], "do": s["do"]} for s in f["steps"]],
                       "starts": [{"id": x.id, "on": x.enabled and (x.timing != rc.HOOK or bool(x.hook_hash)), "when": scheduled.when_text(x, zone, t)} for x in templates if x.flow_id == f["id"]]} for f in kept],
            "runs": [_row(ctx, r, names) for r in runs]}


@router.get(PAGE, response_class=HTMLResponse)
async def flows_page(request: Request, ctx: AppContext = CTX):
    texts = {k: v for k, v in under(ctx.t, "fl_").items() if not k.startswith(("why_", "err_", "p_", "x_"))}
    return ctx.page(request, "flows.html", "tasks", texts=texts, first=await asyncio.to_thread(_all, ctx))


@router.get(API)
async def flows_all(ctx: AppContext = CTX):
    return private(await asyncio.to_thread(_all, ctx))


def _of(ctx: AppContext, run_id: str) -> Run:
    run = ctx.flows.get(run_id)
    if run is None:
        raise HTTPException(404, ctx.t["fl_err_no_run"])
    return run


@router.get(API + "/runs/{run_id}")
async def run_one(run_id: str, ctx: AppContext = CTX):
    return private(await asyncio.to_thread(lambda: _detail(ctx, _of(ctx, run_id))))


# ------------------------------------------------------------------ his presses on a run

@router.post(API + "/runs/{run_id}")
async def run_press(request: Request, run_id: str, ctx: AppContext = CTX):
    """`do`: answer {line, choice, note}, or again, skip, allow, stop."""
    body = await _body(request, ctx)
    await asyncio.to_thread(_of, ctx, run_id)
    try:
        if body.get("do") == "answer":
            note = body.get("note") or ""
            if type(body.get("line")) is not int or not isinstance(body.get("choice"), str) or not isinstance(note, str):
                raise rc.Refused("fl_err_choice")
            await asyncio.to_thread(ctx.flows.answer, run_id, body["line"], body["choice"], note)
        else:
            await asyncio.to_thread(ctx.flows.press, run_id, str(body.get("do")))
    except rc.Refused as exc:
        raise HTTPException(409, in_words(ctx.t, str(exc))) from exc
    return private(await asyncio.to_thread(lambda: _detail(ctx, _of(ctx, run_id))))


@router.post(API + "/{flow_id}/start")
async def flow_start(request: Request, flow_id: str, ctx: AppContext = CTX):
    """{values: {name: text}, key}: the same key begins it once, however many times it is sent."""
    body = await _body(request, ctx)
    values, key = body.get("values") or {}, message_key(flow_id, body.get("key"))
    if not key or not isinstance(values, dict) or any(not isinstance(v, str) or len(v) > flows.MAX_VALUE for v in values.values()):
        raise HTTPException(400, ctx.t["fl_err_values"].format(n=flows.MAX_VALUE))
    try:
        run = await asyncio.to_thread(ctx.flows.start, flow_id, {k: {"text": v.strip(), "who": ""} for k, v in values.items()}, key=f"page:{key}")
    except rc.Gone as exc:
        raise HTTPException(404, ctx.t["fl_err_no_flow"]) from exc
    except rc.Refused as exc:
        raise HTTPException(409, in_words(ctx.t, str(exc))) from exc
    return private({"id": run.id})


# ------------------------------------------------------------------ writing one

@router.get(API + "/examples")
async def flow_examples(ctx: AppContext = CTX):
    """The ones to begin from alone: the first list of models of the agents takes seconds, and these need none (HX-102)."""
    folders = await asyncio.to_thread(scheduled._folders, ctx)
    return private({"examples": _examples(ctx, folders, await asyncio.to_thread(_commands, ctx, folders))})


@router.get(API + "/options")
async def flow_options(ctx: AppContext = CTX):
    """What the editor offers: projects with their commands, agents with their models, and the ones to begin from."""
    folders = await asyncio.to_thread(scheduled._folders, ctx)
    agents, names = await usable_agents(ctx), await asyncio.to_thread(_commands, ctx, folders)
    return private({
        "projects": [f | {"commands": names[f["key"]], "copy": _has_git(f["key"])} for f in folders], "agents": agents,
        "examples": _examples(ctx, folders, names), "asks": asks_words(ctx), "terminal": ctx.terminal_ready, "brief": brief(folders, names, [a["id"] for a in agents])})


async def usable_agents(ctx: AppContext) -> list[dict[str, Any]]:
    """The agents he can choose, each with its models, the efforts of each and how much it may ask him."""
    usable = await asyncio.to_thread(chats._agent_availability, ctx)
    agents = [a for a in CHAT_AGENTS if not usable.get(a, "missing") and a not in ctx.agent_prefs["off"]]
    offered = await asyncio.gather(*(asyncio.to_thread(ctx.offered_opencode if a == "opencode" else lambda a=a: ctx.offered(a)) for a in agents))
    return [{"id": a, "name": AGENTS[a], "asks": [*chat_rules.levels_for(a, "confirm", True), "full"],
             "models": {m: list((models[m] if isinstance(models, dict) else {}).get("efforts", [])) for m in models}} for a, models in zip(agents, offered, strict=True)]


def asks_words(ctx: AppContext) -> dict[str, str]:
    return {a: ctx.t["ag_full"] if a == "full" else ctx.t["ag_asks_" + a] for a in rc.ASKS}


def _commands(ctx: AppContext, folders: list[dict[str, str]]) -> dict[str, list[str]]:
    return {f["key"]: [c["name"] for c in commands_of(ctx.settings.data_dir, f["key"])] for f in folders}


def _has_git(key: str) -> bool:
    return key != "scratch" and not key.startswith("folder:")


@router.get(API + "/{flow_id}")
async def flow_one(flow_id: str, ctx: AppContext = CTX):
    found = await asyncio.to_thread(flows.get, ctx.settings.data_dir, flow_id)
    if found is None:
        raise HTTPException(404, ctx.t["fl_err_no_flow"])
    flow = {k: found[k] for k in ("name", "at_once", "start", "steps")}
    return private({"id": flow_id, "flow": flow, "text": flows.to_text(flow)})


@router.post(API + "/read")
async def flow_read(request: Request, ctx: AppContext = CTX):
    """{text} that he pasted, or {flow} from the editor to have it as text. Nothing is saved, and nothing begins."""
    body = await _body(request, ctx)
    text = body.get("text")
    if isinstance(text, str) and len(text) > flows.MAX_BODY:
        raise HTTPException(413, ctx.t["fl_err_long"])
    flow, problems = flows.from_text(text) if isinstance(text, str) else flows.clean(body.get("flow"))
    problems = problems or await _fits(ctx, flow)
    return private({"flow": flow or None, "text": flows.to_text(flow) if flow else "", "problems": flows.words(ctx.t, problems, flow.get("steps", []))})


@router.post(API)
async def flow_save(request: Request, ctx: AppContext = CTX):
    """{flow, id}: keep it, or say all that is wrong with it. Saving begins nothing."""
    body = await _body(request, ctx)
    flow, problems = flows.clean(body.get("flow"))
    problems = problems or await _fits(ctx, flow)
    if problems:
        return private({"problems": flows.words(ctx.t, problems, flow.get("steps", []))})
    try:
        flow_id = await asyncio.to_thread(flows.save, ctx.settings.data_dir, flow, str(body.get("id") or ""))
    except KeyError as exc:
        raise HTTPException(404, ctx.t["fl_err_no_flow"]) from exc
    except ValueError as exc:
        raise HTTPException(409, ctx.t[str(exc)]) from exc
    return private({"id": flow_id})


@router.post(API + "/{flow_id}/delete")
async def flow_delete(request: Request, flow_id: str, ctx: AppContext = CTX):
    """With its runs and what begins it by itself. Not while a run has not ended."""
    await _body(request, ctx)

    def remove() -> None:
        if ctx.flows.unfinished(flow_id):
            raise HTTPException(409, ctx.t["fl_err_runs"])
        if not flows.remove(ctx.settings.data_dir, flow_id):
            raise HTTPException(404, ctx.t["fl_err_no_flow"])
        for x in ctx.recurring.list():
            if x.flow_id == flow_id:
                ctx.recurring.delete(x.id)
        ctx.flows.forget(flow_id)
    await asyncio.to_thread(remove)
    return private({"ok": True})


async def _fits(ctx: AppContext, flow: dict[str, Any]) -> list[dict[str, Any]]:
    """What is wrong with it on this computer. An agent, a model and an effort that it does not say are the ones his new
    conversations start with, and are written down."""
    steps, problems = flow["steps"], []
    folders = {f["key"] for f in await asyncio.to_thread(scheduled._folders, ctx)}
    for i, step in enumerate(steps):
        def no(key: str, text: str = "", i: int = i, **words: Any) -> None:
            problems.append({"key": key, "step": i, "words": words, "text": text})
        if step["do"] == AGENT and step.get("project"):
            project = step["project"]
            if project not in folders:
                no("project", name=project)
                continue
            if step.get("copy") and not _has_git(project):
                no("copy")
            try:
                agent = step.get("agent") or (await outside_routes._with(ctx, {}, project))[0]
                _, agent, model, effort, _ = await scheduled._conversation(ctx, "", project, agent, step.get("model", ""), step.get("effort", ""), step.get("model", ""), step["asks"])
                step |= {k: v for k, v in (("agent", agent), ("model", model), ("effort", effort)) if v}
            except (Refused, HTTPException) as exc:
                said = str(exc.detail if isinstance(exc, HTTPException) else exc)
                no("", ctx.t.get(said, said))
        elif step["do"] == COMMAND:
            first = step
            while first.get("in") or first.get("go_on"):
                first = steps[flows.index(steps, first.get("in") or first["go_on"])]
            if first["project"] not in folders:
                no("project", name=first["project"])
            elif len(await asyncio.to_thread(commands, ctx, repo_key(first["project"]), step["command"])) != 1:
                no("command", name=step["command"], project=first["project"])
    return problems


# ------------------------------------------------------------------ to begin from

def _examples(ctx: AppContext, folders: list[dict[str, str]], names: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Three that he can change, in one of his projects. They are only what the editor is filled with."""
    t = ctx.t
    first = next((f["key"] for f in folders if _has_git(f["key"]) and names[f["key"]]), next((f["key"] for f in folders if _has_git(f["key"])), folders[0]["key"] if folders else ""))
    tests = next((n for n in names.get(first, []) if "test" in n.casefold() or "prueba" in n.casefold()), (names.get(first) or [t["fl_x_tests"]])[0])
    run = {"name": re.sub(r"[^\w -]+", " ", tests).strip()[:40] or t["fl_x_tests"], "do": "command", "command": tests}
    w = lambda *keys: "\n\n".join(t["fl_x_" + k] for k in keys)  # noqa: E731
    fix = {"name": t["fl_x_fix"], "at_once": 1, "start": [{"name": "issue", "label": t["fl_x_issue"], "default": ""}], "steps": [
        {"name": t["fl_x_diagnose"], "do": "agent", "project": first, "copy": True, "asks": "edits", "text": w("diagnose_text", "issue_is")},
        {"name": t["fl_x_change"], "do": "agent", "go_on": t["fl_x_diagnose"], "text": w("change_text", "change_again").replace("TESTS", run["name"])},
        run | {"in": t["fl_x_diagnose"], "minutes": 30},
        {"name": t["fl_x_pass"], "do": "if", "of": run["name"], "is": "exit", "value": "0", "then": "go", "else": {"repeat": t["fl_x_change"], "times": 2}},
        {"name": t["fl_x_ask"], "do": "ask", "text": w("ask_text", "ask_tests").replace("TESTS", run["name"]), "choices": [t["fl_x_yes"], t["fl_x_no"]], "note": True},
        {"name": t["fl_x_open"], "do": "if", "of": t["fl_x_ask"], "is": "choice", "value": t["fl_x_yes"], "then": "go", "else": "stop"},
        {"name": t["fl_x_pull"], "do": "agent", "go_on": t["fl_x_diagnose"], "text": w("pull_text", "note")}]}
    plan = {"name": t["fl_x_plan"], "at_once": 1, "start": [{"name": "work", "label": t["fl_x_work"], "default": ""}], "steps": [
        {"name": t["fl_x_first"], "do": "agent", "project": first, "copy": True, "asks": "edits", "text": w("first_text")},
        {"name": t["fl_x_second"], "do": "agent", "project": first, "asks": "each", "text": w("second_text")},
        {"name": t["fl_x_ask"], "do": "ask", "text": w("plan_ask"), "choices": [t["fl_x_go"], t["fl_x_no"]], "note": True},
        {"name": t["fl_x_open"], "do": "if", "of": t["fl_x_ask"], "is": "choice", "value": t["fl_x_go"], "then": "go", "else": "stop"},
        {"name": t["fl_x_do"], "do": "agent", "go_on": t["fl_x_first"], "text": w("do_text", "note")}]}
    night = {"name": t["fl_x_night"], "at_once": 1, "start": [], "steps": [
        run | {"project": first, "minutes": 60},
        {"name": t["fl_x_pass"], "do": "if", "of": run["name"], "is": "exit", "value": "0", "then": "stop", "else": "go"},
        {"name": t["fl_x_look"], "do": "agent", "project": first, "copy": True, "asks": "edits", "minutes": 60, "text": w("look_text").replace("TESTS", run["name"])},
        {"name": t["fl_x_ask"], "do": "ask", "text": w("night_ask"), "choices": [t["fl_x_yes"], t["fl_x_no"]], "minutes": 720, "late": t["fl_x_no"]},
        {"name": t["fl_x_open"], "do": "if", "of": t["fl_x_ask"], "is": "choice", "value": t["fl_x_yes"], "then": "go", "else": "stop"},
        {"name": t["fl_x_pull"], "do": "agent", "go_on": t["fl_x_look"], "text": w("pull_text")}]}
    return [fix, plan, night]


def brief(folders: list[dict[str, str]], names: dict[str, list[str]], agents: list[str]) -> str:
    """What he gives an agent so that it writes one: the shape, and what there is here to name."""
    here = "\n".join(f"- {f['key']}: {', '.join(names[f['key']]) or '(no commands saved)'}" for f in folders[:40])
    return f"""{BRIEF}
Agents here: {', '.join(agents)}.
Projects here, each with its saved commands:
{here}
"""


BRIEF = """Write a workflow of Huo as one JSON object, in one block of code. Nothing runs until I read it and save it.

{"name": "...", "at_once": 1, "start": [{"name": "issue", "label": "What is wrong", "default": ""}], "steps": [...]}

At most 20 steps, done in order. Each has a "name" of its own (letters, digits, spaces and hyphens) and "do":
- "agent": "text", and either "project" (with "agent", "model", "effort", "asks": each | edits | auto | full, "copy": true for a copy of the repository of its own) or "go_on": the name of an earlier agent step, to go on in its conversation. Its result is the agent's last message.
- "command": "command", the name of a command saved in the project, and either "project" or "in": the name of an agent step, to run it in the folder of its conversation. Its result is what it printed; an exit code that is not 0 pauses the run unless an "if" looks at it.
- "ask": "text", "choices" (2 to 5), "note": true to let me add words. With "minutes", also "late": the choice to take when the time ends, or "stop".
- "if": "of" an earlier step, "is": "choice" | "exit" | "contains", "value", and "then" and "else", each one "go", "stop", {"to": a later step} or {"repeat": an earlier step, "times": up to 10}.
- "wait": "minutes", or "until": "09:00".
- "stop": "text", why.
"minutes" is also the time limit of an agent or a command. In a "text", {{start.issue}} is a start value, {{Step name}} the result of an earlier step, {{Step name.exit}} an exit code and {{Step name.note}} my words with an answer.
"""
