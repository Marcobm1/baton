"""HX-134: he says in the chat how one of his helpers should change ("give Reviewer a skill", "look every morning at 9") and a press does it.

The cards of new helpers (`aide_cards.py`) with one that is there already, and the same rules:

- **When** (`meant`): only his own words are looked at, and they have to speak of a helper of his, or be said in a conversation of one.
- **What the agent gets** (`block`): the helper whole, because what changes is written whole again.
- **What it answers is data** (`read`). It may change the job, the skills and what it does by itself, and nothing else: not its name, its project, who does it
  nor what it asks him. A helper of his can be one that asks nothing, so a card is drawn only where he had asked for a change.
- **A card changes nothing.** He leaves ticked what he wants and presses "Change", and "Undo" puts it back, unless the helper has changed since.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import aide_looks, db
from .aide_cards import FENCE, MAX_WHY, PLANS, READ, SKILLS, _by_itself, _FENCED, by_itself_rule, hours
from .aide_looks import said
from .aides import MAX_JOB, MAX_SKILL, MAX_SKILL_NAME, Aide

ROOM = 20_000                   # characters of the skills of all the helpers it is told of; what does not fit goes by its name
BACK = 12                       # messages of his that are looked at to know whether he asked for it

# ------------------------------------------------------------------ when he asks for it

_CODE = r"(?!\s+(?:functions?|methods?|class(?:es)?|modules?|scripts?|files?|components?|hooks?))"
_WHO = re.compile(rf"\b(?:ayudantes?|(?:my|huo)\s+helpers?{_CODE}|helpers?\s+(?:de|en|in|of)\s+huo)\b", re.I)
_VERB = re.compile(r"\b(?:p[oó]n(?:l[eo]s?|te|me)?|a[nñ][aá]d\w*|agr[eé]g\w*|d[aá](?:l[eo]s?|te)|c[aá]mbi\w*|mej[oó]r[ae]\w*|modif[ií]\w*|actual[ií]\w*|aj[uú]st\w*|qu[ií]t\w*|ens[eé][nñ]\w*|af[ií]n\w*|haz|que\s+(?:mire|revise|haga|deje|trabaje)n?|"
                   r"add|give|change|improve|modify|update|adjust|remove|teach|make|let|tune|stop)\b", re.I)
_SKILL = re.compile(r"\b(?:habilidad(?:es)?|skills?)\b", re.I)
_JOB = re.compile(r"\b(?:(?:tu|su|el)\s+encargo|(?:your|its)\s+job)\b", re.I)


def meant(text: str, own: Iterable[Aide], here: str = "") -> list[str]:
    """The helpers that he may be asking to change, or none. `here`: the one of this conversation."""
    words = _FENCED.sub(" ", (text or "")[:READ])
    when, own = hours(words) is not None, list(own)
    if not own or not (when or _VERB.search(words)):
        return []
    of_it, about = when or bool(_SKILL.search(words) or _JOB.search(words)), bool(_WHO.search(words))
    named = [a.id for a in own if (about or of_it or " " in a.name) and re.search(rf"(?<!\w){re.escape(a.name)}(?!\w)", words, re.I)]
    return named or ([a.id for a in own] if about else [here] if of_it and any(a.id == here for a in own) else [])


def timed(said_before: Iterable[str], own: Iterable[Aide], here: str = "") -> bool:
    """As `aide_cards.wants_hours`: whether his words, the newest first and back to where he asked for the change, ask for hours."""
    own = list(own)
    for words in said_before:
        if (told := hours(words)) is not None:
            return told
        if meant(words, own, here):
            break
    return False


# ------------------------------------------------------------------ what the agent gets

@dataclass(frozen=True)
class Now:
    """One of his helpers, as it is. `does`: what it does by itself, by its number."""
    aide: Aide
    project: str
    does: tuple[tuple[str, str], ...] = ()


_SHAPE = """\
```huo-helpers
[
  {
    "helper": "<the id of the helper, exactly>",
    "why": "one or two sentences: what gets better",
    "job": "the whole new job, only when it changes",
    "skills": [{"name": "How to read a change", "text": "the steps, the commands and the criteria for one part of the job"}],
    "by_itself": [{"days": ["mon", "tue", "wed", "thu", "fri"], "at": ["09:00"], "does": "talk", "say": "what it is told each time", "instead_of": "<an id, when it takes the place of one it has>"}],
    "without": []
  }
]
```"""


def _whole(now: Now, room: int) -> tuple[str, int]:
    a, rows = now.aide, []
    for one in a.skills:
        room -= len(one["text"])
        rows.append(f'- "{one["name"]}":\n{one["text"]}' if room >= 0 else f'- "{one["name"]}" (too long to show: leave it as it is)')
    parts = [f"## {a.name} [id: {a.id}], project {now.project}", "Its job:\n" + a.job, "Its skills:\n" + "\n".join(rows) if rows else "It has no skills.",
             "What it does by itself:\n" + "\n".join(f"- [id: {ident}] {text}" for ident, text in now.does) if now.does else "It does nothing by itself."]
    return "\n\n".join(parts), max(room, 0)


def block(some: Iterable[Now], *, here: str = "", reads: bool = True) -> str:
    """What goes with his message. `here`: the helper of this conversation, which is the agent itself."""
    whole, room = [], ROOM
    for now in some:
        text, room = _whole(now, room)
        whole.append(text)
    parts = [
        "He may be asking to change a helper of his in Huo, the app you are talking through. If his message is about something else, pass over all of this and do not mention it.",
        "A helper of Huo is an agent with a job of its own, its own memory and, if he wants, a schedule. He changes it by pressing a button on a card that you write. You cannot change it, "
        "and you do not need any tool for this: do not write files." + (f" You are the one with the id {here}." if here else ""),
        *whole,
        "Answer with one or two sentences and then this block, a JSON list, with one element for each helper that changes:\n\n" + _SHAPE,
        "\n".join([
            "- Write only what changes. Leave out, or leave empty, what stays as it is, and do not change what he did not ask for.",
            '- "job": it takes the place of the one it has, so write it whole, up to 3000 characters, with what was there and is still good.',
            f'- "skills": up to {SKILLS}, new or changed, each one whole. One with the name of one it has takes its place.',
            '- "by_itself": ' + by_itself_rule(reads),
            '- "without": the ids of what it must stop doing by itself, and the names of the skills it must lose.',
            "- Its name, its project, who does it and what it asks him are not changed from here: he does that on its page, in Helpers.",
            "- If he asks you to change what is on the card, answer with the whole block again. Write in the language he writes in.",
        ]),
    ]
    return f"<{FENCE}>\n" + "\n\n".join(parts) + f"\n</{FENCE}>"


# ------------------------------------------------------------------ what it answers

@dataclass(frozen=True)
class Change:
    hash: str                                   # of what the agent wrote: the same card after a reload
    aide_id: str
    why: str
    job: str = ""                               # "" when it stays
    skills: tuple[dict[str, str], ...] = ()
    by_itself: tuple[dict[str, Any], ...] = ()  # as those of a card, each with `instead`: the one whose place it takes, or ""
    without: tuple[str, ...] = ()               # ids of what it does by itself, and names of skills, that are there


def is_one(raw: Any) -> bool:
    return isinstance(raw, dict) and bool(raw.get("helper"))


def digest(raw: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def raws(answer: str) -> list[dict[str, Any]]:
    return [one for some in aide_looks.lists((answer or "")[:aide_looks.MAX_ANSWER]) for one in some if is_one(one)]


def _skills(raw: Any, has: Mapping[str, str]) -> tuple[dict[str, str], ...]:
    """New, or not as it has them. One that is too long is left out: cut, it would be worse than the one it has."""
    out = [{"name": said(one.get("name"), MAX_SKILL_NAME), "text": said(one.get("text"), MAX_SKILL + 1, lines=True)} for one in raw if isinstance(one, dict)] if isinstance(raw, list) else []
    return tuple(one for one in out if one["name"] and 0 < len(one["text"]) <= MAX_SKILL and has.get(one["name"].casefold()) != one["text"])[:SKILLS]


def read(answer: str, own: Iterable[Now]) -> list[Change]:
    """What a block changes of the helpers he has: one for each, and only what is not so already."""
    by_id = {n.aide.id: n for n in own}
    by_id |= {n.aide.name.casefold(): n for n in by_id.values()}                       # some agents write the name
    out: list[Change] = []
    for raw in raws(answer):
        now = by_id.get(str(raw["helper"]).strip().casefold())
        if now is None or any(c.aide_id == now.aide.id for c in out):
            continue
        has, does, plans = {s["name"].casefold(): s["text"] for s in now.aide.skills}, [ident for ident, _ in now.does], []
        for one in raw.get("by_itself") if isinstance(raw.get("by_itself"), list) else []:
            instead = str(one.get("instead_of") or "") if isinstance(one, dict) else ""
            if (plan := _by_itself(one)) and not any(p | {"instead": ""} == plan | {"instead": ""} for p in plans):
                plans.append(plan | {"instead": instead if instead in does and not any(p["instead"] == instead for p in plans) else ""})
        plans = plans[:PLANS]
        lost = [str(x).strip() for x in raw["without"]] if isinstance(raw.get("without"), list) else []
        lost = [x for x in dict.fromkeys(lost) if x in does and not any(p["instead"] == x for p in plans) or x.casefold() in has]
        job = said(raw.get("job"), MAX_JOB + 1, lines=True)
        one = Change(hash=digest(raw), aide_id=now.aide.id, why=said(raw.get("why"), MAX_WHY),
                     job=job if job != now.aide.job and len(job) <= MAX_JOB else "", skills=_skills(raw.get("skills"), has), by_itself=tuple(plans), without=tuple(lost))
        if one.job or one.skills or one.by_itself or one.without:
            out.append(one)
    return out


# ------------------------------------------------------------------ what was done, to undo it

def keep(data_dir: Path, thread_id: str, card: str, aide_id: str, before: dict[str, Any], after: dict[str, Any]) -> None:
    with db.connect(data_dir) as conn:
        conn.execute("INSERT OR REPLACE INTO aide_changes (id, aide_id, at, before, after) VALUES (?, ?, ?, ?, ?)",
                     (f"{thread_id}:{card}", aide_id, time.time(), json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))


def done(data_dir: Path, thread_id: str) -> dict[str, str]:
    """The cards of a conversation that he pressed and are not undone, each with its helper."""
    with db.connect(data_dir) as conn:
        return {r["id"].rpartition(":")[2]: r["aide_id"] for r in conn.execute("SELECT id, aide_id FROM aide_changes WHERE id LIKE ? || ':%'", (thread_id,))}


def kept(data_dir: Path, thread_id: str, card: str) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT * FROM aide_changes WHERE id = ?", (f"{thread_id}:{card}",)).fetchone()
    return (row["aide_id"], json.loads(row["before"]), json.loads(row["after"])) if row else None


def forget(data_dir: Path, thread_id: str, card: str) -> None:
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM aide_changes WHERE id = ?", (f"{thread_id}:{card}",))
