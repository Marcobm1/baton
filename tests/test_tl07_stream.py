"""TL-07: one stream helper with a silence watchdog.

`static/stream.js` (`BatonStream`) is the one way a page opens a live stream: it keeps the
last event id and reopens with it, backs off after a refused open, and with no frame for
40 s (the servers send `event: ping` every 15 s), or on coming back to the page or the
network after 20 s of silence, it closes and reopens. A chat page hidden for 20 s lets its
stream go, so only a page that can be seen counts as watching (`chat.viewers`).

The helper is tested with Node (a fake clock and a fake EventSource), the chat stream with
the real server in Chromium (skipped where missing), and the routes with TestClient."""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

from baton.sse import PING
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "baton" / "static"
SCRIPT = STATIC / "stream.js"

HELPER = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(process.argv[1], "utf8");

function world() {
  let now = 1000, nextId = 1;
  const timers = new Map();
  const listeners = {document: {}, window: {}};
  const on = where => (name, fn) => { (listeners[where][name] ||= []).push(fn); };
  const off = where => (name, fn) => {
    listeners[where][name] = (listeners[where][name] || []).filter(f => f !== fn);
  };
  const streams = [];
  class FakeES {
    constructor(url) { this.url = url; this.readyState = 0; this.handlers = {}; streams.push(this); }
    addEventListener(name, fn) { (this.handlers[name] ||= []).push(fn); }
    close() { this.readyState = 2; }
    fire(name, extra) {
      const e = Object.assign({type: name, target: this, data: "", lastEventId: ""}, extra || {});
      if (name === "open") this.readyState = 1;
      (this.handlers[name] || []).forEach(fn => fn(e));
    }
  }
  FakeES.CONNECTING = 0; FakeES.OPEN = 1; FakeES.CLOSED = 2;
  const document = {hidden: false, addEventListener: on("document"), removeEventListener: off("document")};
  const window = {
    EventSource: FakeES, addEventListener: on("window"), removeEventListener: off("window"),
  };
  const ctx = {
    window, document, URL, location: {href: "http://huo.test/chat", origin: "http://huo.test"},
    Date: {now: () => now},
    setTimeout: (fn, ms) => { const id = nextId++; timers.set(id, {at: now + (ms || 0), fn}); return id; },
    clearTimeout: id => { timers.delete(id); },
  };
  vm.createContext(ctx);
  vm.runInContext(source, ctx);
  function advance(ms) {
    const end = now + ms;
    for (;;) {
      let due = null;
      for (const [id, t] of timers) if (t.at <= end && (!due || t.at < due[1].at)) due = [id, t];
      if (!due) break;
      timers.delete(due[0]);
      now = due[1].at;
      due[1].fn();
    }
    now = end;
  }
  function emit(where, name, extra) {
    (listeners[where][name] || []).slice().forEach(fn => fn(Object.assign({type: name}, extra || {})));
  }
  function setHidden(hidden) { document.hidden = hidden; emit("document", "visibilitychange"); }
  const open = () => streams.filter(s => s.readyState !== 2);
  return {BatonStream: window.BatonStream, streams, advance, emit, setHidden, open, listeners};
}

// 1. Silent for 45 s: the watchdog closes and reopens with the right cursor.
{
  const w = world();
  let after = 0;
  const got = [];
  const s = new w.BatonStream("/api/agents/c1/events", {
    events: ["idle"], resumeParam: "after", cursor: () => after, hiddenClose: true,
    onEvent: e => { if (e.type === "message") { const ev = JSON.parse(e.data); after = ev.seq + 1; got.push(ev.seq); } },
  });
  assert.equal(w.streams[0].url, "/api/agents/c1/events?after=0");
  w.streams[0].fire("open");
  for (const seq of [0, 1, 2]) w.streams[0].fire("message", {data: JSON.stringify({seq}), lastEventId: String(seq)});
  assert.deepEqual(got, [0, 1, 2]);
  assert.equal(s.lastId(), "2");
  w.advance(39000);
  assert.equal(w.streams.length, 1, "39 s of silence is not yet dead");
  w.advance(6000);
  assert.equal(w.streams.length, 2, "45 s of silence reopens");
  assert.equal(w.streams[0].readyState, 2, "the dead socket is closed");
  assert.equal(w.streams[1].url, "/api/agents/c1/events?after=3");
  // A ping is a frame: it keeps a quiet stream alive.
  w.streams[1].fire("open");
  for (let i = 0; i < 5; i++) { w.advance(15000); w.streams[1].fire("ping", {data: "{}"}); }
  assert.equal(w.streams.length, 2, "pings every 15 s keep the stream");
  assert.deepEqual(got, [0, 1, 2], "a ping never reaches onEvent");

  // 2. Hidden for 20 s: the chat stream is let go; visible again: it comes back from `after`.
  w.setHidden(true);
  w.advance(19000);
  assert.equal(w.open().length, 1);
  w.advance(1000);
  assert.equal(w.open().length, 0, "a page hidden 20 s is not watching");
  assert.equal(s.paused(), true);
  w.advance(120000);
  assert.equal(w.streams.length, 2, "nothing reopens while hidden");
  w.setHidden(false);
  assert.equal(w.streams.length, 3);
  assert.equal(w.streams[2].url, "/api/agents/c1/events?after=3");

  // 3. close() is for good: no watchdog, no visibility, no network.
  s.close();
  w.advance(100000);
  w.setHidden(true); w.setHidden(false); w.emit("window", "online");
  assert.equal(w.streams.length, 3);
  assert.equal(w.open().length, 0);
  assert.equal((w.listeners.document.visibilitychange || []).length, 0, "close() removes its listeners");
}

// 4. Back to the page or the network after 20 s of silence: reopen at once; sooner: keep it.
{
  const w = world();
  new w.BatonStream("/api/tasks/t/events?x=1", {resumeParam: "after"});
  assert.equal(w.streams[0].url, "/api/tasks/t/events?x=1", "no cursor yet: the address as given");
  w.streams[0].fire("open");
  w.streams[0].fire("message", {data: "a", lastEventId: "7"});
  w.setHidden(true);
  w.advance(10000);
  w.setHidden(false);
  assert.equal(w.streams.length, 1, "10 s of silence: the stream is fine");
  w.advance(11000);
  w.emit("window", "online");
  assert.equal(w.streams.length, 2, "online after 21 s of silence reopens");
  assert.equal(w.streams[1].url, "/api/tasks/t/events?x=1&after=7", "the last id is the default cursor");
  w.advance(20000);
  w.setHidden(true);
  assert.equal(w.open().length, 1, "without hiddenClose a hidden page keeps its stream");
  w.setHidden(false);
  assert.equal(w.streams.length, 3, "visible after 20 s of silence reopens");
}

// 5. A refused stream (CLOSED) backs off 1 s, 2 s, 4 s … up to maxDelay; an open resets it.
{
  const w = world();
  const errors = [];
  new w.BatonStream("/s", {maxDelay: 4000, onError: () => errors.push(w.streams.length)});
  const refuse = () => { const s = w.streams[w.streams.length - 1]; s.readyState = 2; s.fire("error"); };
  refuse();
  w.advance(999); assert.equal(w.streams.length, 1);
  w.advance(1); assert.equal(w.streams.length, 2);
  refuse();
  w.advance(1999); assert.equal(w.streams.length, 2);
  w.advance(1); assert.equal(w.streams.length, 3);
  refuse(); w.advance(4000); assert.equal(w.streams.length, 4);
  refuse(); w.advance(4000); assert.equal(w.streams.length, 5, "capped at maxDelay");
  w.streams[4].fire("open");
  refuse(); w.advance(1000); assert.equal(w.streams.length, 6, "an open resets the back-off");
  assert.equal(errors.length, 5);
  // A dropped one the browser retries itself (still CONNECTING) is left to the browser.
  w.streams[5].fire("open");
  w.streams[5].readyState = 0; w.streams[5].fire("error");
  w.advance(5000);
  assert.equal(w.streams.length, 6);
}

// 6. closeOnError and beforeReopen (town hall: ask whether the session ended first).
{
  const w = world();
  const asked = [];
  new w.BatonStream("/th/events", {
    closeOnError: true, resumeParam: "after", cursor: () => 4,
    beforeReopen: go => asked.push(go),
  });
  w.streams[0].fire("open");
  w.streams[0].readyState = 0; w.streams[0].fire("error");
  assert.equal(w.streams[0].readyState, 2, "closeOnError closes even a stream the browser would retry");
  w.advance(1000);
  assert.equal(asked.length, 1);
  assert.equal(w.streams.length, 1, "nothing opens until beforeReopen says so");
  asked[0]();
  assert.equal(w.streams[1].url, "/th/events?after=4");
}

// 7. reopenOnVisibility (the task page asks the server to poll slower while hidden).
{
  const w = world();
  const s = new w.BatonStream(() => "/t" + (w.streams.length ? "?n=" + w.streams.length : ""), {
    reopenOnVisibility: true, events: ["update"],
  });
  w.setHidden(true);
  w.setHidden(false);
  assert.deepEqual(w.streams.map(x => x.url), ["/t", "/t?n=1", "/t?n=2"]);
  assert.equal(w.open().length, 1);
  // Leaving the page lets the stream go; the back-forward cache brings it back.
  w.emit("window", "pagehide");
  assert.equal(w.open().length, 0);
  w.emit("window", "pageshow", {persisted: true});
  assert.equal(w.open().length, 1);
  s.close();
}
"""


def test_the_helper_reopens_with_the_cursor_backs_off_and_lets_a_hidden_chat_go():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the stream helper test")
    # node can take over 10 s to start on a busy Windows runner
    subprocess.run([node, "-e", HELPER, str(SCRIPT)], check=True, timeout=60)


def test_every_page_opens_its_stream_through_the_helper():
    users = []
    for path in sorted(STATIC.glob("*.js")):
        text = path.read_text(encoding="utf-8")
        if path.name in ("stream.js", "live.js"):
            continue        # the helper itself, and live.js which only watches streams
        assert "new EventSource" not in text, path.name
        if "BatonStream(" in text:
            users.append(path.name)
    assert users == ["agents-chat.js", "orchestration.js", "task-live.js", "task-map.js",
                     "townhall.js",
                      "workbench-terminal.js", "workbench-web.js", "workbench-work.js", "workspace-events.js"]
    base = (ROOT / "baton" / "templates" / "base.html").read_text(encoding="utf-8")
    # After live.js (which wraps EventSource to show the connection dot), before the pages' scripts.
    assert base.index("/static/live.js") < base.index("/static/stream.js") < base.index("/static/workspace-events.js")
    chat = (STATIC / "agents-chat.js").read_text(encoding="utf-8")
    assert chat.count("hiddenClose: true") == 2      # the conversation and the side question
    helper = SCRIPT.read_text(encoding="utf-8")
    for constant in ("SILENCE_MS = 40000", "STALE_MS = 20000", "HIDDEN_MS = 20000"):
        assert constant in helper


def test_stream_routes_send_a_ping_the_page_can_see():
    assert PING == "event: ping\ndata: {}\n\n"
    for name in ("chat.py", "tasks.py", "projects.py", "orchestration.py", "townhall.py"):
        text = (ROOT / "baton" / "routes" / name).read_text(encoding="utf-8")
        assert "yield PING" in text, name
        assert not re.search(r'yield ": (keepalive|still working)', text), name


class FakeChat:
    """Just what `/api/agents/{id}/events` reads: events, wait() and the viewer count."""

    def __init__(self, chat_id: str, events: int = 0, idle_after: int | None = None):
        self.id = chat_id
        self.events = [{"seq": i, "type": "text", "text": f"part {i}"} for i in range(events)]
        self.viewers = 0
        self.waits = 0
        self.idle_after = idle_after
        self.stop = threading.Event()

    def close(self) -> None:        # the app closes every chat when it stops
        self.stop.set()

    def wait(self, position: int, timeout: float):
        self.waits += 1
        if position < len(self.events):
            return self.events[position:], True
        if self.idle_after is not None and self.waits > self.idle_after:
            return [], False
        self.stop.wait(min(timeout, 0.2) if self.idle_after is not None else timeout)
        return [], True


def _app(tmp_path):
    from baton import web
    from baton.config import Settings

    return web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en"))


def test_the_chat_stream_pings_while_a_turn_is_quiet(tmp_path):
    from fastapi.testclient import TestClient

    app = _app(tmp_path)
    chat = FakeChat("quiet", events=1, idle_after=2)
    app.state.ctx.agent_chats._chats[chat.id] = chat
    with TestClient(app) as client:
        body = client.get("/api/agents/quiet/events?after=0").text
    frames = body.strip().split("\n\n")
    assert frames[0].startswith("id: 0\ndata: ")
    assert PING.strip() in frames
    assert frames[-1] == "event: idle\ndata: {}"
    assert chat.viewers == 0


def test_the_task_stream_pings(tmp_path, monkeypatch):
    from test_queue import _task, _web

    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    ctx = c.app.state.ctx
    ctx.task_sse_keepalive = 0
    ctx.task_sse_poll = 0.02
    runner = ctx.runner
    runner.set_overheated(True)                  # nothing starts: it stays queued
    task = _task("waits")
    runner.store.save(task)

    def finish():
        time.sleep(2)                            # a slow computer takes a while to open the stream
        task.status = "failed"
        runner.store.save(task)

    threading.Thread(target=finish, daemon=True).start()
    body = c.get("/api/tasks/waits/events").text
    assert "event: update\n" in body
    assert PING in body
    assert body.rstrip().endswith('event: done\ndata: {"status": "failed"}')


def _serve(app):
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    listener = socket.create_server(("127.0.0.1", 0))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    return server, worker, listener


PAGE = """<!doctype html><meta charset="utf-8"><title>TL-07</title>
<script src="/static/stream.js"></script>
<script>
  window.after = 0; window.got = [];
  window.stream = new BatonStream("/api/agents/watched/events", {
    events: ["idle"], resumeParam: "after", cursor: function () { return window.after; }, hiddenClose: true,
    onEvent: function (e) {
      if (e.type !== "message") return;
      var ev = JSON.parse(e.data); window.after = ev.seq + 1; window.got.push(ev.seq);
    }
  });
</script>"""

HIDE = """(hidden) => {
  Object.defineProperty(document, "hidden", {configurable: true, get: () => hidden});
  Object.defineProperty(document, "visibilityState", {configurable: true, get: () => hidden ? "hidden" : "visible"});
  document.dispatchEvent(new Event("visibilitychange"));
}"""


def _until(page, check, what, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        # Playwright's sync API hands over events (such as "request") only during its own
        # calls: a bare sleep would never see the reopen.
        page.evaluate("0")
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def test_in_chromium_a_silent_chat_reopens_with_its_cursor_and_a_hidden_one_stops_watching(tmp_path, chromium):  # noqa: F811
    from fastapi.responses import HTMLResponse

    browser, _expect = chromium
    app = _app(tmp_path)
    app.add_api_route("/tl07", lambda: HTMLResponse(PAGE))
    chat = FakeChat("watched", events=3)
    app.state.ctx.agent_chats._chats[chat.id] = chat
    server, worker, listener = _serve(app)
    base = f"http://127.0.0.1:{listener.getsockname()[1]}"
    context = browser.new_context()
    try:
        page = context.new_page()
        asked = []
        page.on("request", lambda r: asked.append(r.url) if "/events" in r.url else None)
        page.clock.install()
        page.goto(base + "/tl07")
        _until(page, lambda: page.evaluate("window.got.length") == 3, "the first three events")
        _until(page, lambda: chat.viewers == 1, "the page to watch")
        assert asked[-1].endswith("/api/agents/watched/events?after=0")

        # No frame for 45 s (the fake chat never pings): the watchdog reopens from after=3.
        page.clock.run_for(45_000)
        _until(page, lambda: any(u.endswith("events?after=3") for u in asked), "a reopen with the cursor")
        _until(page, lambda: chat.viewers == 1, "one viewer after the reopen")
        assert page.evaluate("window.got") == [0, 1, 2], "nothing is delivered twice"

        # Hidden for 20 s: the stream closes and the server counts nobody watching.
        page.evaluate(HIDE, True)
        page.clock.run_for(19_000)
        page.wait_for_timeout(300)
        assert chat.viewers == 1, "19 s hidden: still watching"
        page.clock.run_for(1_000)
        _until(page, lambda: chat.viewers == 0, "chat.viewers to drop to 0")

        # Visible again: back from the same cursor.
        before = len(asked)
        page.evaluate(HIDE, False)
        _until(page, lambda: len(asked) > before and asked[-1].endswith("events?after=3"), "a reopen when visible")
        _until(page, lambda: chat.viewers == 1, "a viewer again")
    finally:
        context.close()
        chat.stop.set()
        server.should_exit = True
        worker.join(timeout=10)
        listener.close()

