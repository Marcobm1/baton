"""GN-116: a usage limit in an agent chat becomes a card with the reset time, "send at reset"
and "switch agent". The browser check is in test_usage_limit_browser.py (opt-in); these run anywhere."""
import time
from pathlib import Path
from types import SimpleNamespace

from baton import chat_limit, quotas, web
from baton.agent_chat import AgentChat
from baton.chat_limit import LimitError
from baton.i18n import strings
from baton.routes.chat import _chat_strings
from baton.task_report import is_quota_error
from test_agents_chat import create, env, finished, say, stream, wait  # noqa: F401

STATIC = Path(web.__file__).parent / "static"
NOW = 1_800_000_000.0


def window(provider, kind, left_s, used=40.0):
    resets_at = NOW + left_s if left_s is not None else None
    return {"provider": provider, "kind": kind, "used": used, "left": 100 - used, "resets_at": resets_at,
            "resets_in_s": left_s, "verdict": "ok"}


# ------------------------------------------------------------------ detection

def test_a_chat_error_that_names_a_usage_limit_is_marked(tmp_path):
    chat = AgentChat(id="c", folder=tmp_path, folder_label="f", model="m", effort="low", agent="opencode")
    for line in ("Claude AI usage limit reached|1800003600", "You've hit your weekly limit",
                 "429 Too Many Requests", "Quota exceeded for this account"):
        assert is_quota_error(line), line
        chat._emit_error(line)
        assert {k: v for k, v in chat.events[-1].items() if k != "ts"} == {
            "seq": len(chat.events) - 1, "type": "error", "text": line, "limit": True}
    chat._emit_error("The process crashed")
    assert "limit" not in chat.events[-1]
    assert not is_quota_error("The process crashed") and not is_quota_error("")


def test_only_the_last_turn_counts_and_only_an_owner_message_can_be_sent_again():
    events = [{"type": "user", "text": "<notes>\n\nfix it", "note": "fix it"},
              {"type": "error", "text": "usage limit reached", "limit": True}]
    chat = SimpleNamespace(events=events)
    assert chat_limit.last_limit_text(chat) == "usage limit reached"
    assert chat_limit.last_message(chat) == ("<notes>\n\nfix it", "fix it")
    events.append({"type": "user", "text": "try again", "note": "try again"})
    assert chat_limit.last_limit_text(chat) is None                  # the owner moved on
    events.append({"type": "error", "text": "boom"})                  # a plain error is no limit
    assert chat_limit.last_limit_text(chat) is None
    # A goal's message and the answer to a step are not plain messages: nothing to send again.
    for flags in ({"goal": "start"}, {"step": "done"}):
        assert chat_limit.last_message(SimpleNamespace(events=[{"type": "user", "text": "x", **flags}])) is None
    assert chat_limit.last_message(SimpleNamespace(events=[])) is None


# ----------------------------------------------------------------- reset time

def test_the_reset_time_comes_from_the_cli_then_the_named_window_then_the_next_reset():
    windows = [window("claude", "5h", 3600), window("claude", "week", 4 * 86400),
               window("codex", "5h", 600)]
    # The CLI's own line, when it carries the time.
    assert chat_limit.reset_time("claude-code", "Claude AI usage limit reached|1800000900", windows, NOW) == {
        "resets_at": 1_800_000_900.0, "source": "cli"}
    # The window the line names.
    week = chat_limit.reset_time("claude-code", "You've hit your weekly limit", windows, NOW)
    assert week == {"resets_at": NOW + 4 * 86400, "source": "quotas"}
    session = chat_limit.reset_time("claude-code", "You've hit your session limit", windows, NOW)
    assert session["resets_at"] == NOW + 3600
    # Nothing named: the provider's next reset, and only that provider's.
    assert chat_limit.reset_time("claude-code", "usage limit", windows, NOW)["resets_at"] == NOW + 3600
    assert chat_limit.reset_time("codex", "usage limit", windows, NOW)["resets_at"] == NOW + 600


def test_no_reading_or_an_old_one_means_no_time():
    assert chat_limit.reset_time("claude-code", "usage limit", [], NOW) is None
    # A reading whose reset has passed carries no time (`resets_in_s` is None), and the other provider's does not help.
    stale = [window("claude", "5h", None), window("codex", "5h", 600)]
    assert chat_limit.reset_time("claude-code", "usage limit", stale, NOW) is None
    # An epoch in the past, or a year away, is not a reset time.
    for at in (NOW - 5, NOW + 400 * 86400):
        assert chat_limit.reset_time("claude-code", f"limit reached|{int(at)}", [], NOW) is None


def test_the_card_says_where_else_to_go_most_quota_left_first():
    windows = [window("claude", "5h", 3600, used=100.0) | {"verdict": "exhausted", "left": 0.0},
               window("codex", "5h", 600, used=70.0), window("gemini", "5h", 600, used=20.0)]
    available = {"claude-code": "", "codex": "", "gemini": "", "opencode": "missing"}
    card = chat_limit.card("claude-code", "usage limit", windows, available, NOW)
    assert card["label"] == "Claude Code" and card["resets_in_s"] == 3600
    assert [o["agent"] for o in card["others"]] == ["gemini", "codex"]            # opencode is not installed
    assert card["others"][0] == {"agent": "gemini", "label": "Gemini", "left": 80.0}
    assert chat_limit.card("claude-code", "usage limit", [], {}, NOW)["resets_at"] is None


# --------------------------------------------------------------- send at reset

class FakeTimer:
    """Stands in for threading.Timer: remembers the delay and runs only when told to."""
    made: list = []

    def __init__(self, delay, function, args=()):
        self.delay, self.function, self.args, self.daemon, self.started, self.cancelled = delay, function, args, False, False, False
        FakeTimer.made.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def run(self):
        self.function(*self.args)


class FakeChat:
    def __init__(self, events=None):
        self.events = events if events is not None else [{"type": "user", "text": "fix it", "note": "fix it"},
                                                           {"type": "error", "text": "usage limit", "limit": True}]
        self.alive, self.busy, self.queue = True, False, []

    def queue_state(self):
        return {"items": list(self.queue), "held": False}

    def emit(self, kind, /, **data):
        self.events.append({"type": kind, **data})


def resend(chat, sent, at=NOW + 3600):
    FakeTimer.made = []
    chat_limit.schedule(chat, at, lambda text, note: sent.append((text, note)), now=NOW, timer=FakeTimer)
    return FakeTimer.made[-1]


def test_a_scheduled_send_waits_for_the_reset_plus_a_margin_and_sends_once():
    chat, sent = FakeChat(), []
    timer = resend(chat, sent)
    assert timer.started and timer.daemon and timer.delay == 3600 + chat_limit.SEND_MARGIN_S
    assert chat.resend_at == NOW + 3600                              # the idle reaper leaves it alone
    assert chat_limit.pending(chat) == {"at": NOW + 3600, "note": "fix it"}
    timer.run()
    assert sent == [("fix it", "fix it")] and chat.resend_at is None and chat_limit.pending(chat) is None
    assert chat.events[-1] == {"type": "resend", "state": "sent"}
    timer.run()                                                       # a timer fires once
    assert len(sent) == 1


def test_cancelling_or_replacing_a_send_stops_the_old_timer():
    chat, sent = FakeChat(), []
    first = resend(chat, sent)
    second = resend(chat, sent, at=NOW + 7200)
    assert first.cancelled and not second.cancelled
    first.run()                                                       # a stale timer does nothing
    assert sent == []
    assert chat_limit.cancel(chat) is True and second.cancelled and chat.resend_at is None
    assert chat.events[-1] == {"type": "resend", "state": "cancelled"} and chat_limit.cancel(chat) is False
    second.run()
    assert sent == []


def test_the_message_is_not_sent_if_the_owner_moved_on_or_the_chat_is_busy_or_gone():
    for change, why in ((lambda c: c.events.append({"type": "user", "text": "other", "note": "other"}), "wrote"),
                        (lambda c: setattr(c, "busy", True), "busy"),
                        (lambda c: c.queue.append({"id": "q"}), "queued"),
                        (lambda c: setattr(c, "alive", False), "closed")):
        chat, sent = FakeChat(), []
        timer = resend(chat, sent)
        change(chat)
        timer.run()
        assert sent == [] and chat.events[-1] == {"type": "resend", "state": "skipped"}, why
    # What the owner wrote after the schedule also ends the card it belonged to.
    chat = FakeChat()
    resend(chat, [])
    chat.events.append({"type": "user", "text": "other", "note": "other"})
    assert chat_limit.pending(chat) is None


def test_a_send_that_fails_says_so_and_the_timer_thread_survives(caplog):
    chat = FakeChat()
    FakeTimer.made = []

    def broken(text, note):
        raise RuntimeError("secret detail")

    chat_limit.schedule(chat, NOW + 10, broken, now=NOW, timer=FakeTimer)
    FakeTimer.made[-1].run()
    assert chat.events[-1] == {"type": "resend", "state": "failed"}
    assert "RuntimeError" in caplog.text and "secret detail" not in caplog.text


def test_nothing_to_send_or_no_sane_time_is_refused():
    try:
        chat_limit.schedule(FakeChat(events=[]), NOW + 60, lambda *_: None, now=NOW, timer=FakeTimer)
    except LimitError as exc:
        assert exc.key == "limit_err_nothing"
    else:
        raise AssertionError("an empty conversation has nothing to send")
    for at in (NOW - 1, NOW + 9 * 86400):
        try:
            chat_limit.schedule(FakeChat(), at, lambda *_: None, now=NOW, timer=FakeTimer)
        except LimitError as exc:
            assert exc.key == "limit_err_time"
        else:
            raise AssertionError(f"{at} is not a reset time")


# ---------------------------------------------------------- through the real app

def _hit_the_limit(app_env, seconds=3600):
    cid = create(app_env, agent="opencode").json()["id"]
    at = int(time.time()) + seconds
    chat = say(app_env, cid, f"hit the limit {at}")
    finished(chat)
    return cid, chat, at


def test_a_turn_stopped_by_the_limit_shows_a_card_and_is_saved_for_a_reload(env):  # noqa: F811
    cid, chat, at = _hit_the_limit(env)
    events = stream(env, cid)
    error = next(e for e in events if e["type"] == "error")
    assert error["limit"] is True and f"limit reached|{at}" in error["text"]
    tid = env["client"].get(f"/api/agents/{cid}").json()["thread_id"]
    thread = env["client"].get(f"/api/chat-threads/{tid}").json()
    saved = [m for m in thread["messages"] if m["meta"] == "usage-limit"]
    assert len(saved) == 1 and saved[0]["role"] == "system" and saved[0]["content"].endswith(f"|{at}")
    assert thread["messages"][-1]["meta"] == "usage-limit"          # the page draws the card only for the last message

    card = env["client"].get(f"/api/chat-limit?agent=opencode&chat={cid}").json()
    assert card["resets_at"] == at and card["can_resend"] is True and card["scheduled"] is None
    assert card["label"] == "OpenCode"
    # Without the live conversation (closed) the card can still say when, but not send.
    closed = env["client"].get(f"/api/chat-limit?agent=opencode&text=limit%20reached|{at}").json()
    assert closed["resets_at"] == at and closed["can_resend"] is False


def test_send_at_reset_sends_the_last_message_again_once_and_it_is_saved(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chat_limit, "SEND_MARGIN_S", 0.0)
    # The reset must stay in the future while the checks below run: int() in _hit_the_limit can cut
    # the wait to just under (seconds - 1), and a slow runner (GN-183) let the timer fire before
    # `scheduled == at` was read. 6 s leaves at least 5 s; the timer thread still sends on its own.
    cid, chat, at = _hit_the_limit(env, seconds=6)
    client, headers = env["client"], env["headers"]
    assert client.post(f"/api/agents/{cid}/resend").status_code == 403          # needs the page's token
    r = client.post(f"/api/agents/{cid}/resend", headers=headers)
    assert r.status_code == 202 and r.json()["scheduled"] == at
    assert client.get(f"/api/chat-limit?agent=opencode&chat={cid}").json()["scheduled"] == at
    wait(lambda: any(e.get("state") == "sent" for e in chat.events if e["type"] == "resend"))
    finished(chat)
    users = [e for e in chat.events if e["type"] == "user"]
    assert [u["note"] for u in users] == [f"hit the limit {at}"] * 2 and users[1]["resent"] is True
    assert "turn 1: hit the limit" in "".join(e["text"] for e in chat.events if e["type"] == "text")
    assert chat.resend_at is None
    tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
    texts = [m["content"] for m in client.get(f"/api/chat-threads/{tid}").json()["messages"] if m["role"] == "user"]
    assert texts == [f"hit the limit {at}"] * 2


def test_cancel_stops_the_send_and_the_conversation_stays_open_while_it_waits(env):  # noqa: F811
    cid, chat, at = _hit_the_limit(env)
    client, headers, chats = env["client"], env["headers"], env["chats"]
    assert client.post(f"/api/agents/{cid}/resend", headers=headers).status_code == 202
    chats.idle_seconds = -1                                     # everything idle would be closed now...
    assert chats.reap_idle() == 0 and chats.get(cid) is chat    # ...but this one waits for the reset
    assert client.post(f"/api/agents/{cid}/resend/cancel", headers=headers).json() == {"cancelled": True}
    assert client.post(f"/api/agents/{cid}/resend/cancel", headers=headers).json() == {"cancelled": False}
    assert chat.resend_at is None and {k: v for k, v in chat.events[-1].items() if k != "ts"} == {
        "seq": len(chat.events) - 1, "type": "resend", "state": "cancelled"}
    assert client.get(f"/api/chat-limit?agent=opencode&chat={cid}").json()["scheduled"] is None
    assert chats.reap_idle() == 1                               # now it is idle like any other


def test_send_at_reset_is_refused_without_a_limit_or_without_a_time(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [])
    client, headers = env["client"], env["headers"]
    cid = create(env, agent="opencode").json()["id"]
    finished(say(env, cid, "hello"))
    r = client.post(f"/api/agents/{cid}/resend", headers=headers)
    assert r.status_code == 409 and "límite de uso" in r.json()["detail"]
    assert client.post("/api/agents/nope/resend", headers=headers).status_code == 404
    # A limit with no time anywhere (no epoch in the line, no readings): switching is all there is.
    chat = env["chats"].get(cid)
    chat.emit("error", text="You've hit your limit", limit=True)
    r = client.post(f"/api/agents/{cid}/resend", headers=headers)
    assert r.status_code == 409 and "cuándo se restablece" in r.json()["detail"]


def test_the_card_knows_the_quota_readings_and_which_other_agents_this_computer_has(env, monkeypatch):  # noqa: F811
    cid = create(env, agent="opencode").json()["id"]
    finished(say(env, cid, "hello"))
    chat = env["chats"].get(cid)
    chat.emit("error", text="You've hit your usage limit", limit=True)
    soon = time.time() + 5400
    view = {"provider": "opencode", "kind": "5h", "used": 90.0, "left": 10.0, "resets_at": soon,
            "resets_in_s": 5400, "verdict": "ok"}
    codex = {"provider": "codex", "kind": "5h", "used": 30.0, "left": 70.0, "resets_at": soon, "resets_in_s": 5400,
             "verdict": "ok"}
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [view, codex])
    ctx = env["client"].app.state.ctx
    # The same on every computer: which agent programs exist is decided here, not by the host.
    for name in ("find_claude_fn", "find_codex_fn", "find_agy_fn", "find_opencode_fn"):
        monkeypatch.setattr(ctx, name, lambda: None)
    card = env["client"].get(f"/api/chat-limit?agent=opencode&chat={cid}").json()
    assert card["resets_at"] == soon and card["source"] == "quotas" and card["others"] == []
    monkeypatch.setattr(ctx, "find_codex_fn", lambda: "codex")
    card = env["client"].get(f"/api/chat-limit?agent=opencode&chat={cid}").json()
    assert card["others"] == [{"agent": "codex", "label": "Codex", "left": 70.0}]


# -------------------------------------------------------------------- the page

def test_the_chat_page_gets_the_card_strings_in_both_languages():
    for lang in ("en", "es"):
        t = strings(lang)
        agent_strings = _chat_strings(t, lang, "claude-code")
        keys = [k for k in agent_strings if k.startswith("limit_")]
        assert len(keys) >= 13 and all(agent_strings[k] for k in keys), lang
        assert "{time}" in agent_strings["limit_resets"] and "{left}" in agent_strings["limit_resets"]
        assert "{time}" in agent_strings["limit_send"] and "{agent}" in agent_strings["limit_switch"]
        assert "{app}" not in agent_strings["limit_unknown"]               # the product name is filled in
        for key in ("limit_err_nothing", "limit_err_time", "limit_err_not_limit"):
            assert t[key]
    assert not [k for k in _chat_strings(strings("en"), "en", "local") if k.startswith("limit_")]


def test_the_page_ships_the_card_code_and_wires_it_to_the_events():
    common = (STATIC / "chat-common.js").read_text(encoding="utf-8")
    for needle in ("createLimitCard", "limit-card", "limit-send", "limit-switch", "BatonDrafts.stash"):
        assert needle in common or needle.replace("BatonDrafts.stash", "stash") in common, needle
    assert "stash:" in (STATIC / "drafts.js").read_text(encoding="utf-8")
    agents = (STATIC / "agents-chat.js").read_text(encoding="utf-8")
    for needle in ('ev.limit', 'ev.type === "resend"', "usage-limit", "/api/chat-limit", "/resend/cancel", "ev.resent"):
        assert needle in agents, needle
    assert ".limit-card" in (STATIC / "chat.css").read_text(encoding="utf-8")
