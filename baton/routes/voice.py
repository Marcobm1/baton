"""HX-64: dictation for the page (`baton/voice.py`): what there is, getting the model ready, and a recording into words."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import own_settings, projects
from ..voice import MAX_SECONDS, MAX_WAV, MODELS, VoiceError
from ..tongue import under
from .deps import CTX, AppContext

_log = logging.getLogger(__name__)
router = APIRouter()
VOICE = "/api/voice"


def _no(ctx: AppContext, exc: VoiceError) -> HTTPException:
    return HTTPException(exc.status, {"text": ctx.t["voc_err_" + exc.key].format(**exc.words), "why": exc.key})


def view(ctx: AppContext) -> dict[str, Any]:
    state = ctx.voice.state()
    return state | {"why": ctx.t["voc_err_" + state["why"]].format(n=MAX_SECONDS // 60) if state["why"] else ""}


def button(ctx: AppContext) -> dict[str, Any]:
    """What a page with a microphone needs (`_voice.html`)."""
    state = ctx.voice.state()
    return {"on": state["on"], "ready": state["ready"], "words": {k: v for k, v in under(ctx.t, "voc_").items() if not k.startswith("err_")}}


async def _shown(ctx: AppContext, status: int = 200) -> JSONResponse:
    return JSONResponse(await asyncio.to_thread(view, ctx), status, headers={"Cache-Control": "no-store"})


@router.get(VOICE)
async def voice_state(ctx: AppContext = CTX):
    return await _shown(ctx)


@router.post(VOICE + "/warm")
async def voice_warm(request: Request, ctx: AppContext = CTX):
    """He pressed the microphone: the model is read while he speaks. What goes wrong is said with his words, or here."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        await asyncio.to_thread(ctx.voice.warm)
    except VoiceError as exc:
        raise _no(ctx, exc) from exc
    return JSONResponse({"ok": True})


@router.post(VOICE + "/words")
async def voice_words(request: Request, project: str = "", ctx: AppContext = CTX):
    """A recording (WAV, as `static/voice.js` makes it) into words. It is not kept. `project`: the one he speaks of,
    for the names it has of its own (HX-92); one Huo does not know has none."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        said = request.headers.get("content-length", "")
        if not said.isdecimal() or int(said) > MAX_WAV:
            raise VoiceError("long", 413, n=MAX_SECONDS // 60)
        sound = await request.body()
        text = await asyncio.to_thread(lambda: ctx.voice.write(sound, projects.said(ctx.settings.data_dir, project[:300])))
    except VoiceError as exc:
        raise _no(ctx, exc) from exc
    return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})


@router.post(VOICE + "/models/{key}/{what}")
async def voice_model(request: Request, key: str, what: str, ctx: AppContext = CTX):
    """`download` a model, `cancel` it, `remove` it from the disk, or `use` it."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    if key not in MODELS or what not in ("download", "cancel", "remove", "use"):
        raise HTTPException(404)

    def run() -> None:
        voice, data = ctx.voice, ctx.settings.data_dir
        if what in ("download", "use"):
            own_settings.put(data, "voice_model", key)
        if what == "download":
            voice.models.start(key)
        elif what == "cancel":
            voice.models.cancel()
        elif what == "remove":
            voice.stop()                     # Windows does not delete a file that a program has open
            voice.models.remove(key)
    try:
        await asyncio.to_thread(run)
    except VoiceError as exc:
        raise _no(ctx, exc) from exc
    except OSError as exc:
        _log.warning("A dictation model could not be removed (%s)", type(exc).__name__)
        raise _no(ctx, VoiceError("disk_write", 500)) from exc
    return await _shown(ctx)
