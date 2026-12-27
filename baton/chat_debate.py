"""HX-143: fill the debate editor from an explicit request, without asking another model."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .townhall_bridge import MAX_PARTICIPANTS, MIN_PARTICIPANTS

TOPIC_LIMIT = 12_000


class Prepare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread: str = Field(default="", max_length=128)
    words: str = Field(max_length=TOPIC_LIMIT)


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=32)
    model: str = Field(min_length=1, max_length=300)
    effort: str = Field(default="", pattern=r"^[a-z]{0,12}$")


class CopyPlan(BaseModel):
    """A choice for the chat's first message. No worktree is created by a debate."""

    model_config = ConfigDict(extra="forbid")
    start: str = Field(default="", max_length=512)
    branch: str = Field(default="", max_length=512)
    name: str = Field(default="", max_length=200)


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    once: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,64}$")
    thread: str = Field(default="", max_length=128)
    agent: str = Field(max_length=32)
    chat_model: str = Field(default="", max_length=120)
    chat_effort: str = Field(default="", max_length=32)
    chat_folder: str = Field(default="", max_length=120)
    aide: str = Field(default="", max_length=128)
    chat_copy: CopyPlan | None = None
    topic: str = Field(min_length=1, max_length=TOPIC_LIMIT)
    people: list[Choice] = Field(min_length=MIN_PARTICIPANTS, max_length=MAX_PARTICIPANTS)
    folder: str = Field(default="", max_length=120)
    moderator: int = Field(default=0, ge=0, lt=MAX_PARTICIPANTS)
    mode: Literal["council", "open_floor"] = "council"
    rounds: int = Field(default=1, ge=0, le=3)
    turns: int = Field(default=6, ge=2, le=30)
    confirm_cost: StrictBool = False


def _plain(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().replace("-", " ").split())


def _choice(name: str, families: list[dict]) -> dict | None:
    """Only exact, unambiguous names can authorize automatic selection."""
    name = _plain(name).lstrip("@")
    if not name:
        return None
    hits = []
    for family in families:
        names = {_plain(family["id"]), _plain(family["label"])}
        if family["id"] == "claude-code":
            names.add("claude")
        for model in family["models"]:
            labels = {_plain(model["id"]), _plain(model["label"])}
            if name in labels or any(name in (f"{p} {m}", f"{p}:{m}") for p in names for m in labels):
                hits.append({"provider": family["id"], "model": model["id"]})
        if name in names:
            models = family["models"]
            return {"provider": family["id"], "model": models[0]["id"] if len(models) == 1 else ""}
    return hits[0] if len(hits) == 1 else None


_WITH = re.compile(r"^(?:entre|con|between|with)\s+(?:(?:(?:los|the)\s+)?(?:modelos(?: de ia)?|(?:ai )?models)\s+)?", re.I)
_MODELS = re.compile(
    r"^(?:(?:entre|con|de|between|with)\s+)?(?:(?:los|the)\s+)?(?:(dos|tres|cuatro|two|three|four|[234])\s+)?"
    r"(?:modelos(?: de ia)?|(?:ai )?models)(?=$|[:,]|\s+(?:sobre|para|acerca de|about|on|entre|with)\b)[:,]?\s*",
    re.I,
)
_SLOTS = {"dos": 2, "two": 2, "2": 2, "tres": 3, "three": 3, "3": 3, "cuatro": 4, "four": 4, "4": 4}
_ABOUT = re.compile(r"^(?:sobre|acerca de|para|about|on)\s+", re.I)
_DIVIDER = re.compile(r"(?<!\S)(?:sobre|acerca de|para|about|on)\s+|:\s+|\n", re.I)
_TRAILING = re.compile(r"(?<=\s)(?:con|with)\s+", re.I)
_SEPARATOR = re.compile(r"[,;+](?:\s+(?:y|e|and)(?=\s))?|(?<=\s)(?:y|e|and|vs\.?)(?=\s)", re.I)
_FORMAT = re.compile(r"^(?:(?:de|en|con|for)\s+)?(\d{1,2})\s+(rondas?|rounds?|turnos?|turns?)\b[,:]?\s*", re.I)
_CHAIR = re.compile(r",?\s(?:moderad[oa] por|modera|moderated by|moderator)\s+(.+)$", re.I)
_CONTEXT = re.compile(
    r"\b(?:esto|lo anterior|lo que hablamos|lo que acabamos de|(?:este|mi|el) (?:chat|proyecto|repo|código)|"
    r"esta (?:conversación|carpeta)|(?:la |tu )?(?:[úu]ltima|anterior) respuesta|lo que (?:dijiste|has dicho)|"
    r"the above|our discussion|(?:last|previous) (?:message|answer|reply)|(?:this|my|our) (?:chat|project|repo|code|folder))\b"
    r"|^this[.? !]*$", re.I,
)
# The chat can only start work now. Review common clock times, dates and delays.
_TIMING = re.compile(
    r"\b(?:\d{1,2}:\d{2}|\d{1,2}\s?(?:am|pm|h)|\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|"
    r"a las? (?:\d{1,2}|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce)|"
    r"dentro de|en (?:\d+|una?|dos|tres|media) (?:minutos?|horas?|d[ií]as?)|m[aá]s tarde|esta (?:tarde|noche)|"
    r"hoy|ma[ñn]ana|lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|cada (?:hora|d[ií]a|semana)|"
    r"(?:el|para el) \d{1,2} de|la semana que viene|el mes que viene|at \d{1,2}|"
    r"in (?:\d+|an?|one|two|three) (?:minutes?|hours?|days?)|later|tonight|today|tomorrow|this (?:morning|evening|afternoon)|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|next (?:week|month)|every (?:hour|day|week))\b",
    re.I,
)
_REVIEW = re.compile(
    r"\b(?:no|nunca|sin|antes|luego|despu[eé]s|cuando|espera|solo|sólo|si|pero|todav[ií]a|primero|"
    r"permiso|confirmaci[oó]n|aprobaci[oó]n|preg[uú]ntame|conf[ií]rmame|p[ií]deme|hasta que|salvo que|"
    r"don['’]t|not|never|unless|without|before|after|when|wait|only|if|but|yet|first|"
    r"ask me|confirm(?:ation)?|permission|approval|until|once|provided|hold off|pause|"
    r"rondas?|turnos?|modera(?:dor)?|rounds?|turns?|moderator|open floor|turno libre)\b", re.I,
)


def metered(provider: str, model: str) -> bool:
    """Only OpenCode Go belongs to the subscription whose quota Huo shows."""
    return provider == "opencode" and not model.startswith("opencode-go/")


def unpack(words: str, families: list[dict]) -> dict:
    """The browser has removed only the leading command. Preserve unrecognised text for editing."""
    text = original = words.strip().lstrip(":").strip()
    settings = {}
    if count := _FORMAT.match(text):
        n = int(count[1])
        if count[2].lower().startswith("r") and n <= 3:
            settings = {"mode": "council", "rounds": n}
        elif count[2].lower().startswith("t") and 2 <= n <= 30:
            settings = {"mode": "open_floor", "turns": n}
        if settings:
            text = text[count.end():].strip()
    # "Entre tres modelos" names a number of slots, never an actual provider or an instruction
    # to choose one on the owner's behalf. A bare "models" inside a question stays in the text.
    slots = 0
    if generic := _MODELS.match(text):
        slots = _SLOTS.get((generic[1] or "").lower(), 0)
        text = text[generic.end():].strip()
    topic = _ABOUT.sub("", text)
    lineup = ""
    trailing = False
    head = _WITH.sub("", text)
    if _ABOUT.match(text):
        tail = list(_TRAILING.finditer(topic))
        if tail:
            trailing = True
            mark = tail[-1]
            lineup, topic = topic[mark.end():], topic[:mark.start()]
    elif divider := _DIVIDER.search(head):
        lineup, topic = head[:divider.start()], head[divider.end():]
    elif head != text:
        lineup, topic = head, ""
    elif _choice(text, families):
        lineup, topic = text, ""
    else:
        tail = list(_TRAILING.finditer(text))
        if tail:
            trailing = True
            mark = tail[-1]
            lineup, topic = text[mark.end():], text[:mark.start()]
        elif _SEPARATOR.search(text):
            lineup, topic = text, ""
    chair = _CHAIR.search(lineup.strip())
    if chair:
        lineup = lineup.strip()[:chair.start()]
    names = _SEPARATOR.split(lineup, maxsplit=MAX_PARTICIPANTS) if lineup else []
    requested = [_choice(name, families) for name in names]
    people = [person for person in requested if person]
    uncertain = len(people) != len(requested) or len(requested) > MAX_PARTICIPANTS
    if chair:
        person = _choice(chair[1], families)
        if person in people and people.index(person) < MAX_PARTICIPANTS:
            settings["moderator"] = people.index(person)
        else:
            uncertain = True
    if uncertain:
        topic = original
    usable = {f["id"] for f in families if f["available"] and not f["quota"].get("exhausted")}
    exact = {(p["provider"], p["model"]) for p in people
             if p["model"] and p["provider"] in usable and not metered(p["provider"], p["model"])}
    # "Compare A with B" can describe the subject. Only a leading lineup can start on its own.
    intent = " ".join(original.split())
    context_needed = bool(_CONTEXT.search(" ".join(topic.split())))
    timing = bool(_TIMING.search(intent))
    complete = (not uncertain and not trailing and not context_needed and not timing and (not slots or slots == len(people))
                and not _REVIEW.search(" ".join((lineup + " " + topic).split()))
                and MIN_PARTICIPANTS <= len(people) == len(exact) and bool(topic.strip()))
    if trailing and len(people) < MIN_PARTICIPANTS and not uncertain:
        topic = _ABOUT.sub("", text)
    return {"topic": topic.strip(), "people": people[:MAX_PARTICIPANTS], "slots": slots, "complete": complete,
            "settings": settings, "context_needed": context_needed, "timing": timing, "unmatched": bool(people and uncertain)}
