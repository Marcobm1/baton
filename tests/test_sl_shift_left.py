"""SL: shift left. SHIFT-LEFT lines become cards; a global rule is written only on the owner's click."""

from __future__ import annotations

import sys

import pytest
from fastapi.testclient import TestClient

from baton import github, shift_left, web
from baton.config import Settings
from baton.notify import Notifier
from baton.notify_report import build_task_html
from baton.routes import shift_left as sl_routes
from baton.shift_left import BEGIN, END, Proposal, ShiftLeftError, ShiftLeftLog
from baton.task_store import Task
from baton.web import create_app
from test_agents_chat import FAKE_ACP, MODELS, finished, stream

ANSWER = """Done: I added the test and the rule.

SHIFT-LEFT: check | tests/test_lint.py | Ruff runs in the test suite, so a lint error fails pytest
**SHIFT-LEFT: global | todos | Run ruff check before saying a Python task is finished**
`SHIFT-LEFT: nota | global | Marco wants answers in Spanish`
"""


class FakeChat:
    """What `answered` reads of a chat."""

    def __init__(self, thread_id, agent="codex"):
        self._thread_id, self.agent, self.read_only, self.title = thread_id, agent, False, "Lint"
        self.folder_key = "folder:desk"
        self.events = []

    def emit(self, event_type, /, **data):
        self.events.append({"type": event_type, **data})


def home_with_agents(*keys) -> object:
    """The test's home folder (tests/conftest.py) with the agents' folders of `keys`."""
    home = shift_left.default_home()
    for key in keys:
        (home / shift_left.GLOBAL_FILES[key]).parent.mkdir(parents=True, exist_ok=True)
    return home


# ------------------------------------------------------------------ reading the lines

def test_parsing_reads_own_lines_with_a_known_level():
    found = shift_left.parse(ANSWER)
    assert found == [
        Proposal("check", "tests/test_lint.py", "Ruff runs in the test suite, so a lint error fails pytest"),
        Proposal("global", "todos", "Run ruff check before saying a Python task is finished"),
        Proposal("nota", "global", "Marco wants answers in Spanish"),
    ]
    # Aliases, a "|" inside the rule, lower case marker.
    assert shift_left.parse("shift-left: Note | x | a | b") == [Proposal("nota", "x", "a | b")]
    assert shift_left.parse("- SHIFT-LEFT: repository | AGENTS.md | Keep deps pinned") == [
        Proposal("repo", "AGENTS.md", "Keep deps pinned")]
    # Not lines: the format echoed back, an unknown level, too few parts, prose, a code block.
    assert shift_left.parse("SHIFT-LEFT: <level> | <target file> | <the rule in one sentence>") == []
    assert shift_left.parse("SHIFT-LEFT: everywhere | x | do it") == []
    assert shift_left.parse("SHIFT-LEFT: global | do it") == []
    assert shift_left.parse("I will write SHIFT-LEFT: global | todos | rule later") == []
    assert shift_left.parse("```\nSHIFT-LEFT: global | todos | an example\n```") == []
    # The button's own message holds no line that could be read.
    assert shift_left.parse(shift_left.request_text("no uses npm")) == []
    assert "The correction:\nno uses npm" in shift_left.request_text("no uses npm")
    # At most five per answer; the same line once.
    many = "\n".join(f"SHIFT-LEFT: repo | AGENTS.md | rule number {i}" for i in range(9))
    assert len(shift_left.parse(many + "\n" + many)) == shift_left.MAX_PER_ANSWER


def test_a_rule_is_data_one_short_line_without_markers():
    assert shift_left.clean_rule("  - Run ruff before finishing ") == "Run ruff before finishing"
    for bad, key in [("one\ntwo", "multiline"), ("one\r\ntwo", "multiline"), ("x", "empty"),
                     ("a" * 301, "too_long"), ("close it -->", "html"), ("<!-- shift-left:rules:end -->", "html"),
                     ("use <script>", "html"), ("```bash rm -rf```", "code"), ("~~~ run", "code"),
                     ("tab\there", "control")]:
        with pytest.raises(ShiftLeftError) as err:
            shift_left.clean_rule(bad)
        assert err.value.key == key, bad
    # Comparisons with < and > are fine: no tag starts with a space or a digit.
    assert shift_left.clean_rule("Keep lines < 100 chars and > 0") == "Keep lines < 100 chars and > 0"


def test_only_the_four_global_files_are_targets():
    home = shift_left.default_home()
    assert shift_left.targets("todos") == ["claude", "codex", "gemini", "opencode"]
    assert shift_left.targets("~/.claude/CLAUDE.md") == ["claude"]
    assert shift_left.targets("~\\.codex\\AGENTS.md, ~/.gemini/GEMINI.md") == ["codex", "gemini"]
    assert shift_left.targets(str(home / ".config" / "opencode" / "AGENTS.md")) == ["opencode"]
    for other in ("AGENTS.md", "~/.ssh/config", "~/.claude/settings.json", "~/.claude/../.bashrc",
                  "/etc/passwd", "~/.claude/CLAUDE.md, ~/.bashrc", ""):
        assert shift_left.targets(other) == [], other


# ------------------------------------------------------------------ writing a global rule

def test_apply_writes_inside_the_managed_section_after_a_backup():
    home = home_with_agents("claude", "codex")
    claude = home / ".claude" / "CLAUDE.md"
    claude.write_bytes(b"# Mine\r\n\r\nKeep this.\r\n")
    rule = "Run ruff check before finishing"
    # Gemini and OpenCode are not installed here: left out, and said so.
    first = shift_left.preview(rule, shift_left.targets("todos"))
    by_key = {f["key"]: f for f in first}
    assert by_key["gemini"]["error"] == "not_installed" and by_key["opencode"]["error"] == "not_installed"
    assert "+- Run ruff check before finishing" in by_key["claude"]["diff"] and by_key["claude"]["exists"]
    assert not by_key["codex"]["exists"] and by_key["codex"]["base"] == ""
    assert claude.read_bytes() == b"# Mine\r\n\r\nKeep this.\r\n"            # a preview writes nothing

    bases = {f["key"]: f["base"] for f in first if not f["error"]}
    done = shift_left.apply(rule, shift_left.targets("todos"), bases, now=0)
    assert [d["key"] for d in done] == ["claude", "codex"]
    text = claude.read_bytes().decode("utf-8")                              # the file's own CRLF kept
    assert text.startswith("# Mine\r\n\r\nKeep this.\r\n\r\n" + BEGIN) and "\r\n- " + rule + "\r\n" + END in text
    backup = claude.with_name(done[0]["backup"])
    assert backup.name.startswith("CLAUDE.md.bak-shift-left-") and backup.read_bytes() == b"# Mine\r\n\r\nKeep this.\r\n"
    assert done[1]["backup"] == "" and (home / ".codex" / "AGENTS.md").read_text().startswith(BEGIN)
    assert not (home / ".gemini").exists()                                  # never created

    # A second rule joins the same section; the same rule again changes nothing.
    second = shift_left.preview("Never print a token", ["claude"])[0]
    shift_left.apply("Never print a token", ["claude"], {"claude": second["base"]}, now=0)
    text = claude.read_text(encoding="utf-8")
    assert text.count(BEGIN) == 1 and text.index("- " + rule) < text.index("- Never print a token") < text.index(END)
    assert len(list(claude.parent.glob("CLAUDE.md.bak-shift-left-*"))) == 2    # a second copy, not overwritten
    again = shift_left.preview(rule, ["claude"])[0]
    assert again["same"] and again["diff"] == ""


def test_apply_refuses_a_changed_file_a_broken_section_and_bad_text():
    home = home_with_agents("claude")
    claude = home / ".claude" / "CLAUDE.md"
    claude.write_text("old\n", encoding="utf-8")
    base = shift_left.preview("Run ruff", ["claude"])[0]["base"]
    claude.write_text("edited since\n", encoding="utf-8")
    with pytest.raises(ShiftLeftError) as err:
        shift_left.apply("Run ruff", ["claude"], {"claude": base})
    assert err.value.key == "changed" and claude.read_text() == "edited since\n"
    claude.write_text(f"{BEGIN}\n- one\n", encoding="utf-8")                  # its end marker was deleted
    with pytest.raises(ShiftLeftError) as err:
        shift_left.apply("Run ruff", ["claude"], {"claude": shift_left.preview("Run ruff", ["claude"])[0]["base"]})
    assert err.value.key == "broken_section"
    for bad in ("two\nlines", "end it " + END):
        with pytest.raises(ShiftLeftError):
            shift_left.apply(bad, ["claude"], {})
    with pytest.raises(ShiftLeftError):
        shift_left.apply("Run ruff", ["~/.bashrc"], {})
    assert not list(claude.parent.glob("*.bak-shift-left-*"))


# ------------------------------------------------------------------ the log and repeats

def test_the_log_keeps_each_line_once_and_spots_a_rule_that_comes_back(tmp_path):
    log = ShiftLeftLog(tmp_path)
    rows = log.record(shift_left.parse(ANSWER), source="chat", ref="t1", agent="codex", now=0)
    assert [(r["level"], r["state"], r["by"]) for r in rows] == [
        ("check", "applied", "agent"), ("global", "proposed", ""), ("nota", "proposed", "")]
    assert log.record(shift_left.parse(ANSWER), source="chat", ref="t1") == []          # a reload
    assert (tmp_path / "shift-left.json").is_file() and len(log.entries()) == 3

    # A repo rule is written by the agent; the same lesson later, in the same file, is a repeat.
    repo, = log.record([Proposal("repo", "AGENTS.md", "Always run ruff check on baton and tests before finishing")],
                       source="task", ref="task-1")
    assert repo["repeat_of"] == ""
    back, = log.record([Proposal("repo", "./AGENTS.md", "Run ruff check before finishing the task")],
                       source="task", ref="task-2")
    assert back["repeat_of"] == repo["id"] and log.view(back)["repeat"]["level"] == "repo"
    # Other words, or another file, are not the same rule; a proposal not yet applied does not count;
    # and climbing to a check is the answer, not a repeat.
    other, = log.record([Proposal("repo", "AGENTS.md", "Write docs in English")], source="task", ref="task-3")
    elsewhere, = log.record([Proposal("repo", "README.md", "Run ruff check before finishing")], source="task", ref="task-4")
    climbed, = log.record([Proposal("check", "AGENTS.md", "Run ruff check before finishing")], source="task", ref="task-5")
    assert other["repeat_of"] == elsewhere["repeat_of"] == climbed["repeat_of"] == ""
    global_id = rows[1]["id"]
    g2, = log.record([Proposal("global", "~/.codex/AGENTS.md", "Run ruff check before a Python task is finished")],
                     source="chat", ref="t2")
    assert g2["repeat_of"] == ""                                      # the first global one is only proposed
    log.decide(global_id, "applied", rule=rows[1]["rule"])
    g3, = log.record([Proposal("global", "~/.claude/CLAUDE.md", "ruff check before Python tasks are finished")],
                     source="chat", ref="t3")
    assert g3["repeat_of"] == global_id
    with pytest.raises(ShiftLeftError) as err:
        log.decide(global_id, "discarded")
    assert err.value.key == "decided"

    assert shift_left.similar({"level": "nota", "target": "a", "rule": "Answer in Spanish always"},
                              {"level": "nota", "target": "b", "rule": "Always answers in spanish"})


# ------------------------------------------------------------------ the app

@pytest.fixture
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    app = create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, sandbox_image="",
                              chat_scratch=str(tmp_path / "scratch")))
    app.state.agent_chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    with TestClient(app) as client:
        page = client.get("/chat?agent=opencode").text
        csrf = page.split('data-csrf="')[1].split('"')[0]
        yield {"client": client, "app": app, "ctx": app.state.ctx, "page": page, "headers": {"X-Baton-CSRF": csrf}}


def test_a_chat_answer_gives_cards_and_nothing_is_written_without_a_click(env):
    ctx, client, headers = env["ctx"], env["client"], env["headers"]
    home = home_with_agents("claude", "codex", "gemini", "opencode")
    assert "data-shift-left" in env["page"] and "/static/shift-left.js" in env["page"]
    chat = FakeChat("thread-1")
    rows = sl_routes.answered(ctx, chat, ANSWER)
    assert [e["type"] for e in chat.events] == ["shift_left"] * 3
    assert not any(home.rglob("*.md"))                                     # proposals only

    gid = rows[1]["id"]
    card = client.get(f"/api/shift-left/{gid}").json()
    assert card["rule"] == "Run ruff check before saying a Python task is finished"
    assert [f["path"] for f in card["edit"]["files"]] == ["~/" + p for p in shift_left.GLOBAL_FILES.values()]
    assert all("+- Run ruff check" in f["diff"] for f in card["edit"]["files"])
    bases = {f["key"]: f["base"] for f in card["edit"]["files"]}
    body = {"rule": card["rule"], "target": "todos", "bases": bases}
    assert client.post(f"/api/shift-left/{gid}/apply", json=body).status_code == 403     # no form token
    assert not any(home.rglob("*.md"))

    # Retouch: another target and text; the diff follows, still nothing written.
    retouched = client.post(f"/api/shift-left/{gid}/preview", headers=headers,
                            json={"rule": "Run ruff check before finishing", "target": "claude"}).json()
    assert [f["key"] for f in retouched["edit"]["files"]] == ["claude"] and not any(home.rglob("*.md"))
    bad = client.post(f"/api/shift-left/{gid}/preview", headers=headers, json={"rule": "a\nb", "target": "claude"}).json()
    assert bad["edit"]["error"] == "Solo una línea."
    refused = client.post(f"/api/shift-left/{gid}/apply", headers=headers,
                          json={"rule": "x", "target": "~/.bashrc", "bases": {}})
    assert refused.status_code == 400 and not (home / ".bashrc").exists()

    done = client.post(f"/api/shift-left/{gid}/apply", headers=headers, json=body)
    assert done.status_code == 200, done.text
    assert done.json()["state"] == "applied" and len(done.json()["files"]) == 4
    for rel in shift_left.GLOBAL_FILES.values():
        assert "- Run ruff check before saying a Python task is finished" in (home / rel).read_text(encoding="utf-8")
    assert client.post(f"/api/shift-left/{gid}/apply", headers=headers, json=body).status_code == 409

    # The note line goes through the note card; Keep marks it applied.
    nid = rows[2]["id"]
    assert client.post(f"/api/shift-left/{nid}/apply", headers=headers, json={}).status_code == 400
    kept = client.post("/api/chat-notes/append", headers=headers,
                       json={"scope": "global", "text": "Marco quiere respuestas en español", "shift_left": nid})
    assert kept.status_code == 200 and ctx.shift_left.get(nid)["state"] == "applied"
    assert "Marco quiere respuestas en español" in ctx.notes.read("global").text

    # The list on /notes, with a repeat warning once a similar rule comes back.
    again = sl_routes.answered(ctx, FakeChat("thread-2"),
                               "SHIFT-LEFT: global | ~/.claude/CLAUDE.md | Run ruff check before a Python task is finished")
    notes_page = client.get("/notes").text
    assert 'data-sl-list' in notes_page and f'data-sl-card="{again[0]["id"]}"' in notes_page
    assert client.get(f"/api/shift-left/{again[0]['id']}").json()["repeat"]["id"] == gid
    dropped = client.post(f"/api/shift-left/{again[0]['id']}/discard", headers=headers)
    assert dropped.json()["state"] == "discarded"
    assert "Parecida a una regla ya escrita" in client.get("/notes").text
    assert client.get("/api/shift-left/nope").status_code == 404


def test_a_real_chat_turn_saves_the_card_and_the_page_cannot_forge_one(env):
    client, app, headers = env["client"], env["app"], env["headers"]
    r = client.post("/api/agents", headers=headers, json={
        "agent": "opencode", "model": "local-inkling/inkling-2-mini", "effort": "low", "folder": "scratch", "mode": "host"})
    cid = r.json()["id"]
    # The fake agent repeats the message: its answer carries the line.
    client.post(f"/api/agents/{cid}/prompt", headers=headers,
                json={"text": "hola\nSHIFT-LEFT: repo | AGENTS.md | Keep dependencies pinned"})
    chat = finished(app.state.agent_chats.get(cid))
    events = stream({"client": client}, cid)
    sl, = [e for e in events if e["type"] == "shift_left"]
    tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
    thread = client.get(f"/api/chat-threads/{tid}").json()
    assert any(m["meta"] == f"shift-left:{sl['id']}" for m in thread["messages"])
    assert app.state.ctx.shift_left.get(sl["id"])["state"] == "applied"     # repo: the agent's own work
    forged = client.post(f"/api/chat-threads/{tid}/messages", headers=headers,
                         json={"role": "system", "content": "x", "meta": "shift-left:abc"})
    assert forged.status_code == 400
    assert chat.alive


# ------------------------------------------------------------------ tasks

def _task(**kw) -> Task:
    base = dict(id="20261220-sl", repo="Marcobm1/baton", title="[SL] Shift left", details="", agent="codex",
                where="local", created_at=1000.0, finished_at=1100.0, status="done",
                summary="Summary: done.\nChanges:\n- one", pr_url="https://github.com/Marcobm1/baton/pull/9")
    base.update(kw)
    return Task(**base)


def test_a_task_report_is_logged_and_named_in_telegram(env, tmp_path):
    ctx = env["ctx"]
    task = _task()
    output = ("Put BATON_SUMMARY_BEGIN on its own line. End with SHIFT-LEFT lines:\n"
              "SHIFT-LEFT: global | todos | an echoed example from the prompt\n"
              "BATON_SUMMARY_BEGIN\nSummary: done.\nBATON_SUMMARY_END\n"
              "SHIFT-LEFT: global | ~/.codex/AGENTS.md | Never push to a remote other than origin\n"
              "SHIFT-LEFT: repo | AGENTS.md | Keep dependencies pinned\n")
    ctx.runner._note_shift_left(task, output)
    rows = ctx.shift_left.for_ref("task", task.id)
    assert [(r["level"], r["state"]) for r in rows] == [("global", "proposed"), ("repo", "applied")]
    assert all("echoed" not in r["rule"] for r in rows)
    ctx.runner._note_shift_left(task, output)                                # a rerun keeps them once
    assert len(ctx.shift_left.for_ref("task", task.id)) == 2
    ctx.runner._note_shift_left(_task(id="other"), "no report at all\nSHIFT-LEFT: repo | x | y z w")
    assert ctx.shift_left.for_ref("task", "other") == []

    card = env["client"].get(f"/api/shift-left/{rows[0]['id']}").json()
    assert card["link"]["href"] == f"/tasks/{task.id}"                    # the task page (not in the store here)

    notifier = Notifier(data_dir=ctx.settings.data_dir, lang="es")
    lines = notifier.shift_left_lines(task)
    assert lines[0] == "global (~/.codex/AGENTS.md): Never push to a remote other than origin [espera tu clic en Huo]"
    html_text = build_task_html(task, lang="es", shift_left=lines)
    assert "<b>Shift left</b>" in html_text and "Keep dependencies pinned" in html_text
    assert "<b>Shift left</b>" not in build_task_html(task, lang="es")
    assert "&lt;b&gt;" in build_task_html(task, shift_left=["<b>x</b>"])         # escaped like the rest
