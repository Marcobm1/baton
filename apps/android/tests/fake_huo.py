"""A small Huo for the emulator: the health answer, one page that talks with the app, and the feed of docs/apps.md.

Standard library only. The tests change it with POST /_test/... A second port plays the rest of the internet: a foreign
page, and the release of the app. Usage: fake_huo.py <port> <foreign port> [<newer.apk>]
"""

from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

COOKIE = "baton_session=fake"


class World:
    """What this Huo knows. One lock for all: the feed waits on it."""

    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.reset()

    def reset(self) -> None:
        self.notices: list[dict] = []
        self.waiting = 0
        self.signed = True          # whether the cookie it gave still counts
        self.down = False           # as a proxy whose Huo is not running
        self.asked: list[str] = []  # the feed's questions
        self.fetched: list[dict] = []
        self.last = 100

    def state(self) -> str:
        return f"w{self.waiting}"


WORLD = World()

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Fake Huo</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<style>body { font: 18px/1.5 system-ui; margin: 0; padding: 16px 16px 90px; background: #171614; color: #ede8dd } a, button { display: block; margin: 14px 0; color: #e08a66; font: inherit }
textarea { position: fixed; left: 12px; right: 12px; bottom: 12px; height: 56px; font: inherit }</style></head>
<body><h1>Fake Huo</h1><p id="where"></p><p id="shell">no shell</p>
<a href="/chat?thread=two">Another page</a><a href="__FOREIGN__/there">Foreign page</a><a href="/file">Get the file</a><a href="/other">Goes elsewhere</a>
<a id="made" download="table.csv">Save the table</a><button id="ask">Options</button>
<input type="file" id="files" multiple accept="image/*,.md" aria-label="Choose files">
<textarea id="box" aria-label="Message"></textarea>
<script>
  window.said = []; window.got = [];
  document.getElementById("where").textContent = location.pathname + location.search;
  document.getElementById("made").href = URL.createObjectURL(new Blob(["a,b\\n1,2\\n"], { type: "text/csv" }));
  document.getElementById("files").addEventListener("change", (e) => { for (const f of e.target.files) got.push(f.name + ":" + f.size); });
  if (window.HuoShell) {
    HuoShell.addEventListener("message", (event) => {
      const state = JSON.parse(event.data);
      said.push(state);
      document.getElementById("shell").textContent = state.shell + " " + state.version + " " + state.update.state;
    });
    const tell = (what) => HuoShell.postMessage(JSON.stringify(what));
    tell({ do: "hello" });
    tell({ do: "look", dark: true, bar: "#123456", ink: "#ffffff", high: 44 });
    tell({ do: "viewing", link: location.pathname + location.search });
    tell({ do: "nonsense" });
    document.getElementById("ask").onclick = () => tell({ do: "options" });
  }
</script></body></html>"""


class Huo(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def answer(self, status: int, body: bytes | str, kind: str = "text/html; charset=utf-8", own: bool = True, **headers: str) -> None:
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if own:
            self.send_header("X-Huo", "1")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(data)

    def json(self, what: object, status: int = 200) -> None:
        self.answer(status, json.dumps(what), "application/json")

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        signed = COOKIE in (self.headers.get("Cookie") or "") and WORLD.signed
        if url.path == "/_test/world":
            return self.json({"asked": WORLD.asked, "fetched": WORLD.fetched})
        if WORLD.down:
            return self.answer(502, "Bad gateway", own=False)
        if url.path == "/healthz":
            return self.json({"ok": True})
        if url.path == "/api/app/feed":
            return self.feed(parse_qs(url.query), signed)
        if url.path == "/enter":
            WORLD.signed = True
            return self.answer(303, "", Location="/chat", Set_Cookie=f"{COOKIE}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400")
        if url.path == "/other":
            return self.answer(303, "", Location=f"{self.server.foreign}/there")
        if not signed and url.path != "/login":
            return self.answer(303, "", Location="/login")
        if url.path == "/login":
            return self.answer(200, "<!doctype html><meta name=viewport content='width=device-width'><h1>Sign in</h1><a href='/enter'>Enter</a>")
        if url.path == "/file":
            WORLD.fetched.append({"agent": self.headers.get("User-Agent"), "signed": signed})
            return self.answer(200, b"the file of Huo", "application/octet-stream", Content_Disposition='attachment; filename="from-huo.bin"')
        self.answer(200, PAGE.replace("__FOREIGN__", self.server.foreign))

    def feed(self, query: dict[str, list[str]], signed: bool) -> None:
        said = {name: values[0] for name, values in query.items()}
        with WORLD.changed:
            WORLD.asked.append(self.path + " " + (self.headers.get("User-Agent") or ""))
            if not signed:
                return self.json({"detail": "Sign in"}, 401)
            after = said.get("after")
            until = time.monotonic() + min(50.0, float(said.get("wait", "0")))
            while after is not None and WORLD.signed and not WORLD.down:
                new = [n for n in WORLD.notices if n["id"] > int(after)]
                left = until - time.monotonic()
                if new or said.get("state") != WORLD.state() or left <= 0:
                    break
                WORLD.changed.wait(left)
            if not WORLD.signed:
                return self.json({"detail": "Sign in"}, 401)
            new = [] if after is None else [n for n in WORLD.notices if n["id"] > int(after)]
            self.json({"last": str(WORLD.last), "state": WORLD.state(), "notices": new, "waiting": WORLD.waiting,
                       "update": {"state": "current"}, "build": "fake"})

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self.path.startswith("/_test/"):
            return self.answer(405, "")
        said = json.loads(body or b"{}")
        with WORLD.changed:
            what = self.path.removeprefix("/_test/")
            if what == "reset":
                WORLD.reset()
            elif what == "notice":
                WORLD.last += 1
                WORLD.notices.append({"id": WORLD.last, "at": time.time(), "title": "", "body": "", "link": "/", "tag": "", "asks": False,
                                      "short": False, "silent": False, "again": False} | said)
            elif what == "set":
                for name, value in said.items():
                    setattr(WORLD, name, value)
            WORLD.changed.notify_all()
        self.json({"last": WORLD.last})


class Outside(BaseHTTPRequestHandler):
    """The rest of the internet. It must never see Huo's cookie."""

    protocol_version = "HTTP/1.1"
    apk: Path | None = None

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        apk = self.apk.read_bytes() if self.apk else b"not an apk"
        good = self.path.startswith("/release/")
        name = self.path.rsplit("/", 1)[-1]
        if name == "latest.json":
            body = json.dumps({"version": "0.1.2", "code": 2, "apk": "huo-0.1.2.apk", "size": len(apk), "notes": "What is new",
                               "sha256": hashlib.sha256(apk).hexdigest() if good else "0" * 64}).encode()
        elif name.endswith(".apk"):
            body = apk
        else:
            body = b"<h1>Foreign page</h1>"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    port, foreign = int(sys.argv[1]), int(sys.argv[2])
    Outside.apk = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    other = ThreadingHTTPServer(("127.0.0.1", foreign), Outside)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", port), Huo)
    server.foreign = f"http://localhost:{foreign}"
    print(f"fake Huo on {port}, the rest on {foreign}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
