"""The Tools page: what a local model can do, and the owner's own tools (CH-11)."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..local_harness import TOOLS
from ..user_tools import UserToolError
from .deps import CTX, AppContext

router = APIRouter()
EXAMPLES = Path(__file__).resolve().parent.parent / "tool_examples"


def _examples_missing(folder: Path) -> list[Path]:
    return [p for p in sorted(EXAMPLES.glob("*.py")) if not (folder / p.name).exists()]


@router.get("/tools", response_class=HTMLResponse)
async def tools_page(request: Request, error: str = "", ctx: AppContext = CTX):
    # Reading the folder parses each file's text; nothing in it is run.
    files = await asyncio.to_thread(ctx.user_tools.overview)
    return ctx.page(
        request, "tools.html", "models", files=files, builtin=TOOLS.available(has_workspace=True),
        folder=ctx.user_tools.folder, examples=len(_examples_missing(ctx.user_tools.folder)),
        error=error[:300],
    )


@router.post("/tools/examples")
async def tools_examples(request: Request, csrf: str = Form(""), ctx: AppContext = CTX):
    """Copy the worked examples into the tools folder. They arrive turned off,
    and a file that is already there is never replaced."""
    ctx.check_post(request, csrf)
    folder = ctx.user_tools.folder
    folder.mkdir(parents=True, exist_ok=True)
    for example in _examples_missing(folder):
        shutil.copyfile(example, folder / example.name)
    return RedirectResponse("/tools", status_code=303)


@router.post("/tools/{file_name}/{tool_name}/{action}")
async def tools_switch(
    request: Request,
    file_name: str,
    tool_name: str,
    action: Literal["enable", "disable"],
    sha256: str = Form(""),
    csrf: str = Form(""),
    ctx: AppContext = CTX,
):
    ctx.check_post(request, csrf)
    try:
        # The names are looked up in what the folder holds; they are never used as a path.
        await asyncio.to_thread(ctx.user_tools.set_enabled, file_name, tool_name, sha256, action == "enable")
    except UserToolError as exc:
        return RedirectResponse(f"/tools?error={quote(str(exc))}", status_code=303)
    return RedirectResponse(f"/tools#{quote(tool_name)}", status_code=303)
