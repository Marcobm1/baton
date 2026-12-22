"""FastAPI route modules for Baton."""

from __future__ import annotations

from fastapi import FastAPI

from . import (
<<<<<<< HEAD
    agent_tools, api, auth, chat, chat_projects, compare, copies, devices, flows, hooks, learn, learn_session, machines, models, notes, orchestration, outside, projects, pull_watch, pulls, push, quotas, race, ranking, recurring, settings, shift_left, tasks,
    terminals, tools, townhall, web_view, work, workbench, workers, workspace,
=======
    agent_tools, api, auth, chat, chat_projects, compare, copies, devices, hooks, learn, learn_session, machines, mcp, models, notes, orchestration, outside, projects, pull_watch, pulls, push, quotas, race, ranking, recurring, settings, shift_left, tasks,
    terminals, tools, townhall, voice, web_view, work, workbench, workers, workspace,
>>>>>>> claude/hx-88-answers
)
from .deps import AppContext

ROUTERS = (
    auth.router,
    devices.router,
    projects.router,
    quotas.router,
    ranking.router,
    flows.router,       # before tasks.router, as the next one
    recurring.router,   # before tasks.router: /tasks/recurring is not a task id
    tasks.router,
    race.router,
    models.router,
    tools.router,
    machines.router,
    agent_tools.router,
    settings.router,
    chat.router,
    chat_projects.router,
    mcp.router,
    workers.router,
    work.router,
    compare.router,
    notes.router,
    workbench.router,
    terminals.router,
    web_view.router,
    copies.router,
    pulls.router,
    pull_watch.router,
    outside.router,
    voice.router,
    hooks.router,
    shift_left.router,
    orchestration.router,
    townhall.router,
    learn_session.router,   # before learn.router: /learn/session is not a subject
    learn.router,
    api.router,
    workspace.router,
    push.router,
)


def register_routes(app: FastAPI) -> None:
    for router in ROUTERS:
        app.include_router(router)


__all__ = ["AppContext", "ROUTERS", "register_routes"]
