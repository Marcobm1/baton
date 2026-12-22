"""HX-76: a conversation goes on after Huo stops in the middle of it, after a usage limit, and
compacts by itself if he asked for it.

Each test builds the app, leaves a turn under way, ends the app (as an update does, or as a power cut
does: without its goodbye) and builds a second one on the same data folder."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from baton import chat_kept, chat_limit, chat_revive, db, own_settings, restart_continue
from test_agents_phase2 import _make_app, _wait

BODY = {"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low", "folder": "scratch", "mode": "host"}


class Huo:
    """The app while it runs. `cut()` leaves the data as a power cut would."""

    def __init__(self, tmp_path, monkeypatch):
        self.app, scratch = _make_app(tmp_path, monkeypatch)
        scratch.mkdir(parents=True, exist_ok=True)
        self.ctx, self.keeper = self.app.state.ctx, self.app.state.ctx.chat_keeper
        self.client = TestClient(self.app)
        self.headers = {"X-Baton-CSRF": self.ctx.csrf_token}

    def __enter__(self):
        self.client.__enter__()
        return self

    def __exit__(self, *exc):
        self.client.__exit__(*exc)

    def post(self, path, **body):
        answer = self.client.post(path, headers=self.headers, json=body)
        assert answer.status_code < 400, answer.text
        return answer.json()

    def new(self, **more):
        made = self.post("/api/agents", **(BODY | more))
        return self.ctx.agent_chats.get(made["id"]), made["thread_id"]

    def say(self, chat, text, **more):
        return self.post(f"/api/agents/{chat.id}/prompt", text=text, **more)

    def saved(self, tid):
        return [(m["role"], m["meta"], m["content"]) for m in self.ctx.chat_history.get_thread(tid)["messages"]]

    def kept(self, tid):
        return json.loads(db.chat_midway(self.ctx.settings.data_dir, tid).get(tid, "{}"))

    def quiet(self, tid, seconds=20):
        """Wait until its conversation is open and has nothing under way. Returns it."""
        _wait(lambda: (c := self.ctx.agent_chats.for_thread(tid)) is not None and not c.busy and c._marks.count, seconds)
        return self.ctx.agent_chats.for_thread(tid)


def _cut(huo, monkeypatch):
    """What a power cut leaves: nobody says goodbye."""
    monkeypatch.setattr(huo.keeper, "closing", lambda: setattr(huo.keeper, "_over", True))


def test_an_answer_is_saved_when_its_turn_ends_with_no_page_open(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "hello")
        _wait(lambda: len(huo.saved(tid)) == 2)
        assert huo.saved(tid) == [("user", "", "hello"), ("assistant", "end_turn", "Echo: hello")] or \
            [m[0] for m in huo.saved(tid)] == ["user", "assistant"]
        _wait(lambda: huo.kept(tid) == {})


def test_an_answer_never_goes_in_front_of_his_message(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        save, gate = huo.ctx.chat_history.append_message, threading.Event()

        def slow(thread_id, role, *a, **kw):
            if role == "user":
                assert gate.wait(10)
            return save(thread_id, role, *a, **kw)

        monkeypatch.setattr(huo.ctx.chat_history, "append_message", slow)
        sending = threading.Thread(target=huo.say, args=(chat, "hello"))
        sending.start()
        _wait(lambda: any(e["type"] == "done" for e in chat.events))
        time.sleep(0.3)                         # the keeper has looked, and has let it be
        huo.keeper.look()
        assert huo.saved(tid) == []
        gate.set()
        sending.join()
        _wait(lambda: len(huo.saved(tid)) == 2)
        assert [m[0] for m in huo.saved(tid)] == ["user", "assistant"]


@pytest.mark.parametrize("how", ["update", "power cut"])
def test_a_turn_cut_by_a_restart_goes_on_with_what_waited_behind_it(tmp_path, monkeypatch, how):
    monkeypatch.setattr(chat_kept, "SAID_EVERY", 0.0)
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "hello")
        _wait(lambda: not chat.busy)
        huo.say(chat, "slow build")
        huo.say(chat, "and then this")
        _wait(lambda: any(e["type"] == "tool" for e in chat.events) and huo.kept(tid).get("queue"))
        huo.keeper.look()
        assert huo.kept(tid)["turn"]["note"] == "slow build"
        session = chat.session_id
        if how == "power cut":
            _wait(lambda: huo.keeper.look() or huo.kept(tid).get("said"))
            assert huo.kept(tid)["said"]["tools"]
            _cut(huo, monkeypatch)
    with Huo(tmp_path, monkeypatch) as huo:
        chat = huo.quiet(tid)
        assert chat.resume_id == session
        _wait(lambda: huo.kept(tid) == {})
        said = huo.saved(tid)
        # His message, what it had done, that it goes on, its answer to that, and what waited with its own.
        assert [(m[0], m[1] if m[0] == "system" else "") for m in said] == [
            ("user", ""), ("assistant", ""), ("user", ""), ("assistant", ""), ("system", "went-on"), ("assistant", ""),
            ("user", ""), ("assistant", "")]
        assert said[2][2] == "slow build" and said[4][2] == "restart" and said[6][2] == "and then this"
        cut = huo.ctx.chat_history.get_thread(tid)["messages"][3]
        assert [t["status"] for t in cut["tools"]] == ["failed"]                # the command it was running, which is not any more
        sent = [e for e in chat.events if e["type"] == "user"]
        assert sent[0]["after"] == "restart" and sent[0]["text"] == chat_kept.AFTER_RESTART and sent[0]["note"] == "slow build"
        assert huo.client.get(f"/api/chat-threads/{tid}").json()["title"] == "hello"


def test_what_is_kept_of_a_turn_stands_until_its_answer_is_saved(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "hello")
        _wait(lambda: huo.kept(tid) == {} and len(huo.saved(tid)) == 2)
        monkeypatch.setattr(huo.keeper, "_stop", threading.Event())
        save = huo.keeper._save

        def ends_after(chat, partial=False):
            """The turn ends between the save and the look at what is under way."""
            save(chat, partial)
            chat._marks.turn, chat._marks.over = None, True

        with huo.keeper._lock:
            chat._marks.turn, chat._marks.over = {"text": "x", "note": "x", "did": True}, True
            huo.keeper._put(tid, {"turn": chat._marks.turn})
            monkeypatch.setattr(huo.keeper, "_save", ends_after)
            huo.keeper._one(chat, False)
            assert huo.kept(tid)["turn"]["note"] == "x"
            monkeypatch.setattr(huo.keeper, "_save", save)
            huo.keeper._one(chat, False)
            assert huo.kept(tid) == {}


def test_a_first_message_cut_before_its_agent_answered_goes_again(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        with db.connect(huo.ctx.settings.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET session_id = '' WHERE id = ?", (tid,))
        huo.ctx.chat_history.append_message(tid, "user", "hello")
        _cut(huo, monkeypatch)
        huo.ctx.agent_chats.close(chat.id)
        time.sleep(0.2)
        db.keep_chat_midway(huo.ctx.settings.data_dir, tid, json.dumps({"turn": {"text": "<notes>\n\nhello", "note": "hello", "did": False}}))
    with Huo(tmp_path, monkeypatch) as huo:
        chat = huo.quiet(tid)
        assert [e["text"] for e in chat.events if e["type"] == "user"] == ["<notes>\n\nhello"]
        _wait(lambda: len(huo.saved(tid)) == 3)
        assert [m[:2] for m in huo.saved(tid)][:2] == [("user", ""), ("system", "went-on")]


def test_a_goal_goes_on_where_it_was(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "slow build", goal=3)
        _wait(lambda: any(e["type"] == "tool" for e in chat.events))
        with chat.cond:
            chat.goal["used"] = 1
        huo.keeper.look()
        assert huo.kept(tid)["goal"]["used"] == 1
    with Huo(tmp_path, monkeypatch) as huo:
        _wait(lambda: huo.ctx.agent_chats.for_thread(tid) is not None)
        chat = huo.ctx.agent_chats.for_thread(tid)
        _wait(lambda: chat.goal and chat.goal["state"] == "ended", 30)
        assert (chat.goal["used"], chat.goal["max"], chat.goal["reason"]) == (3, 3, "cap")


@pytest.mark.parametrize("why", ["off", "often", "session", "folder"])
def test_one_that_cannot_go_on_by_itself_waits_for_him(tmp_path, monkeypatch, why):
    told = []
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "slow build")
        huo.say(chat, "and then this")
        _wait(lambda: any(e["type"] == "tool" for e in chat.events) and huo.kept(tid).get("queue"))
        if why == "often":
            chat._marks.again = [time.time() - 60, time.time() - 5]
        if why == "off":
            restart_continue.set_enabled(huo.ctx.store.dir, False)
    if why in ("session", "folder"):
        with db.connect(huo.ctx.settings.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET " + ("session_id = 'gone'" if why == "session" else "folder_key = 'gone'") + " WHERE id = ?", (tid,))
    huo = Huo(tmp_path, monkeypatch)
    huo.ctx.agent_chats.on_chat_event = told.append
    with huo:
        _wait(lambda: told)
        assert huo.saved(tid)[-1] == ("system", "cut", why)
        assert huo.ctx.agent_chats.for_thread(tid) is None
        assert told[0]["kind"] == "cut" and told[0]["thread_id"] == tid
        one = next(t for t in huo.client.get("/api/chat-threads").json()["threads"] if t["id"] == tid)
        assert one["state"] == "failed"
        thread = huo.client.get(f"/api/chat-threads/{tid}").json()
        assert [w["text"] for w in thread["waiting"]] == ["and then this"] and thread["going_on"] is False
        if why != "off":
            return
        # He presses "Go on": what waited is held, so it goes only when he says.
        chat, same = huo.new(thread_id=tid)
        assert same == tid and chat.resume_id and [q["note"] for q in chat.queue] == ["and then this"] and chat.queue_held
        huo.post(f"/api/agents/{chat.id}/go-on")
        _wait(lambda: not chat.busy)
        assert huo.client.post(f"/api/agents/{chat.id}/go-on", headers=huo.headers).status_code == 409
        assert ("system", "went-on", "restart") in huo.saved(tid)
        assert not huo.ctx.chat_history.get_thread(tid)["failed"]


def test_a_container_that_is_still_starting_is_waited_for(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "slow build")
        _wait(lambda: any(e["type"] == "tool" for e in chat.events))
    ready, real = [], chat_revive.revive

    def not_yet(*a, **kw):
        if not ready:
            raise chat_revive.CannotRevive("container", soon=True)
        return real(*a, **kw)

    monkeypatch.setattr(chat_kept, "revive", not_yet)
    with Huo(tmp_path, monkeypatch) as huo:
        _wait(lambda: huo.keeper.going_on(tid))
        assert huo.client.get(f"/api/chat-threads/{tid}").json()["going_on"] is True
        assert huo.saved(tid)[-1][0] == "assistant"                 # nothing is said while it waits
        ready.append(1)
        huo.keeper.look()
        huo.quiet(tid)
        assert not huo.keeper.going_on(tid)


def test_an_idle_conversation_keeps_its_session_and_what_waited_in_it(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "slow build")
        huo.say(chat, "and then this")
        _wait(lambda: any(e["type"] == "tool" for e in chat.events))
        huo.post(f"/api/agents/{chat.id}/cancel")
        _wait(lambda: not chat.busy)
        assert chat.queue_held
        session = chat.session_id
        chat.last_active = 0
        assert huo.ctx.agent_chats.reap_idle() == 1
        _wait(lambda: huo.kept(tid) and "turn" not in huo.kept(tid))
        # The page knows nothing of its session: it used to begin another, with the messages as text.
        again, same = huo.new(thread_id=tid)
        assert same == tid and again.resume_id == session
        assert [q["note"] for q in again.queue] == ["and then this"] and again.queue_held
        huo.post(f"/api/agents/{again.id}/queue/{again.queue[0]['id']}/remove")
        _wait(lambda: huo.kept(tid) == {})


def test_what_waited_is_kept_though_it_closes_before_the_keeper_looks(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "slow build")
        _wait(lambda: any(e["type"] == "tool" for e in chat.events))
        with huo.keeper._lock:                  # it cannot look until all of this has happened
            huo.say(chat, "and then this")
            huo.say(chat, "and this one")
            huo.post(f"/api/agents/{chat.id}/queue/{chat.queue[1]['id']}/remove")
            assert huo.ctx.agent_chats.close(chat.id)
        _wait(lambda: [q["note"] for q in huo.kept(tid).get("queue", [])] == ["and then this"])


def test_his_agent_can_be_started_again_by_hand(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "slow build")
        _wait(lambda: any(e["type"] == "tool" for e in chat.events))
        huo.post(f"/api/agents/{chat.id}/restart")
        _wait(lambda: huo.kept(tid) == {})
        assert not chat.alive and [m[0] for m in huo.saved(tid)] == ["user", "assistant"]
        again, _ = huo.new(thread_id=tid)
        assert again.resume_id == chat.session_id


def test_an_update_waits_for_a_chat_at_work_and_starts_when_it_ends(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        woken = []
        huo.keeper.on_quiet = lambda: woken.append(1)
        chat, _ = huo.new()
        huo.say(chat, "slow build")
        _wait(lambda: huo.keeper._working and any(e["type"] == "tool" for e in chat.events))
        assert huo.ctx.runner.reserve_update() is False
        huo.post(f"/api/agents/{chat.id}/cancel")
        _wait(lambda: woken)
        assert huo.ctx.runner.reserve_update() is True
        huo.ctx.runner.release_update()


def test_a_restart_gives_a_turn_that_began_during_the_tests_a_moment(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        left = [True, True, False]
        monkeypatch.setattr("baton.self_update.time.sleep", lambda s: None)
        huo.ctx.updater.at_work = lambda: left.pop(0)
        huo.ctx.updater.settle()
        assert left == []


# ------------------------------------------------------------------- limits
@pytest.mark.parametrize("did", [True, False])
def test_one_stopped_by_a_limit_goes_on_when_it_resets_if_he_asked_for_it(tmp_path, monkeypatch, did):
    monkeypatch.setattr(chat_limit, "SEND_MARGIN_S", 0.0)
    with Huo(tmp_path, monkeypatch) as huo:
        own_settings.put(huo.ctx.settings.data_dir, "chat_limit", "on")
        chat, tid = huo.new()
        huo.say(chat, "hello")
        _wait(lambda: not chat.busy and len(huo.saved(tid)) == 2)
        if not did:                             # the limit stopped it before it said a word
            chat.emit("user", text="<notes>\n\nfix it", note="fix it")
            huo.ctx.chat_history.append_message(tid, "user", "fix it")
        kept, emit = [], chat.emit

        def watched(kind, **more):
            if kind == "resend" and more.get("state") == "scheduled":
                kept.append(len(db.list_chat_resends(huo.ctx.settings.data_dir)))
            return emit(kind, **more)

        monkeypatch.setattr(chat, "emit", watched)
        chat.emit("error", text=f"Claude AI usage limit reached|{int(time.time()) + 5}", limit=True)
        _wait(lambda: any(e["type"] == "resend" and e["state"] == "sent" for e in chat.events))
        assert kept == [1] and db.list_chat_resends(huo.ctx.settings.data_dir) == []       # kept before it could go off, and forgotten once
        _wait(lambda: not chat.busy and huo.saved(tid)[-1][0] == "assistant")
        last = [e for e in chat.events if e["type"] == "user"][-1]
        if did:
            assert last["text"] == chat_limit.AFTER_LIMIT and last["after"] == "limit"
            assert huo.saved(tid)[-2] == ("system", "went-on", "limit")
        else:
            assert last["text"] == "<notes>\n\nfix it" and "after" not in last
            assert huo.saved(tid)[-2] == ("user", "", "fix it")


def test_without_asking_for_it_the_limit_waits_for_him(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, tid = huo.new()
        huo.say(chat, "hello")
        _wait(lambda: not chat.busy)
        chat.emit("error", text=f"Claude AI usage limit reached|{int(time.time()) + 3600}", limit=True)
        _wait(lambda: huo.saved(tid)[-1][1] == "usage-limit")
        huo.keeper.look()
        assert chat_limit.pending(chat) is None


# --------------------------------------------------------------- compacting
def test_it_compacts_by_itself_from_the_share_he_chose_and_only_once(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, _ = huo.new()
        huo.say(chat, "big")
        _wait(lambda: not chat.busy)
        assert not any(e["type"] == "compact" for e in chat.events)         # never, unless he asks
        own_settings.put(huo.ctx.settings.data_dir, "chat_compact", "80")
        huo.say(chat, "remember nocompact")
        _wait(lambda: not chat.busy)
        huo.say(chat, "big")
        _wait(lambda: any(e["type"] == "compact" for e in chat.events) and not chat.busy)
        kinds = [e["type"] for e in chat.events if e["type"] in ("compact", "compacted", "notice")]
        assert kinds == ["compact", "notice"]                              # it freed nothing: said, and not tried again
        time.sleep(0.2)
        assert not chat.busy


def test_what_waits_goes_before_an_automatic_compaction(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        own_settings.put(huo.ctx.settings.data_dir, "chat_compact", "80")
        chat, _ = huo.new()
        chat.set_context(170000, 200000)
        with chat.cond:
            chat.queue.append({"id": "a", "text": "hello", "note": "hello", "attachments": 0, "at": 0})
        huo.say(chat, "big")
        _wait(lambda: not chat.busy and not chat.queue)
        kinds = [e["type"] for e in chat.events if e["type"] in ("user", "compact")]
        assert kinds == ["user", "user"]        # "hello" says it holds 20k: nothing to compact any more


def test_a_long_one_compacts_before_its_cache_goes_cold(tmp_path, monkeypatch):
    with Huo(tmp_path, monkeypatch) as huo:
        chat, _ = huo.new()
        huo.say(chat, "huge")
        _wait(lambda: not chat.busy)
        chat.answered_at -= 27 * 60
        huo.keeper.look()
        assert not chat.compacting and not chat.busy
        chat.answered_at -= 90                  # its program closes at half an hour: this is the last moment
        huo.keeper.look()
        assert not any(e["type"] == "compact" for e in chat.events)
        own_settings.put(huo.ctx.settings.data_dir, "chat_compact_idle", "on")
        huo.keeper.look()
        _wait(lambda: any(e["type"] == "compacted" for e in chat.events) and not chat.busy)
        huo.keeper.look()
        assert sum(e["type"] == "compact" for e in chat.events) == 1
