"""HX-24: a page of this computer (a dev server, usually) seen and used from any of his devices.

`http://localhost:5173` on the phone is the phone, not the PC. So the PC opens the page in its own
browser (Edge, Chrome or Chromium, without a window) and Huo sends the picture of it and returns
the taps and the keys, as T3 Code does. Nothing is proxied: cookies, web sockets and absolute
addresses of the page work because it is really open on the PC.

The browser is driven through a pair of pipes only Huo holds (`--remote-debugging-pipe`), never a
port that another program of the computer could use. It has its own empty profile, deleted when it
ends: none of his sessions. It ends when nobody has looked for some minutes.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import psutil

from .ping import _NO_WINDOW, agent_env
from .sse import Bell

log = logging.getLogger(__name__)

MAX_PAGES = 4
IDLE = 300.0                 # seconds without anybody looking
CALL = 15.0
START = 60.0                 # the first answer: a browser that is not in memory is slow to come
QUALITY = 70
SIZE = (240, 2560)
MAX_TEXT = 5000
KEYS = {"Enter": (13, "\r"), "Tab": (9, "\t"), "Backspace": (8, ""), "Delete": (46, ""), "Escape": (27, ""),
        "ArrowLeft": (37, ""), "ArrowUp": (38, ""), "ArrowRight": (39, ""), "ArrowDown": (40, ""),
        "Home": (36, ""), "End": (35, ""), "PageUp": (33, ""), "PageDown": (34, "")}
MODIFIERS = {"alt": 1, "ctrl": 2, "meta": 4, "shift": 8}
# Programs that serve pages while someone develops; the rest of what listens is not his business here.
SERVERS = re.compile(r"^(node|bun|deno|python[\d.]*w?|py|uvicorn|gunicorn|flask|ruby|php|java|dotnet|go|air|hugo|caddy|nginx|vite"
                     r"|esbuild|cargo|trunk|beam\.smp|npm|pnpm|yarn)(\.exe)?$", re.IGNORECASE)


class WebError(Exception):
    """`key` names the page's text (`wb_err_<key>`)."""

    def __init__(self, key: str, status: int = 409):
        super().__init__(key)
        self.key, self.status = key, status


def find_browser() -> str:
    """The browser of this computer. Edge comes with Windows."""
    chosen = os.environ.get("BATON_BROWSER_BIN", "").strip().strip('"')
    if chosen:
        return chosen if Path(chosen).is_file() else ""
    if os.name == "nt":
        for base in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            for rest in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                path = Path(os.environ.get(base) or "C:/none") / rest
                if path.is_file():
                    return str(path)
        return ""
    names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")
    return next((p for n in names if (p := shutil.which(n))), "")


def address(text: Any) -> str:
    """What he wrote as an http(s) address: "5173" and "localhost:5173/x" are enough."""
    text = str(text or "").strip()
    if len(text) > 2000 or re.search(r"[\s\x00-\x1f]", text) or not text:
        raise WebError("web_address", 400)
    if text.isdigit():
        text = f"localhost:{text}"
    if "://" not in text:
        host = re.split(r"[:/?#]", text, maxsplit=1)[0].lower()
        near = host in ("localhost", "") or host.endswith(".localhost") or re.fullmatch(r"[\d.]+", host)
        text = ("http://" if near else "https://") + text
    try:
        parts = urlsplit(text)
        ok = parts.scheme in ("http", "https") and parts.hostname and (parts.port is None or parts.port > 0)
    except ValueError:
        ok = False
    if not ok or "@" in urlsplit(text).netloc:
        raise WebError("web_address", 400)
    return text


# ------------------------------------------------------------------ the pipes

class PosixProcess:
    """The browser with its two pipes as the descriptors it expects, 3 and 4."""

    def __init__(self, argv: list[str], env: dict[str, str]):
        import fcntl

        def high(fd: int) -> int:                # out of the way of 3 and 4
            up = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 20)
            os.close(fd)
            return up

        theirs_r, ours_w = map(high, os.pipe())
        ours_r, theirs_w = map(high, os.pipe())
        null = os.open(os.devnull, os.O_RDWR)
        try:
            actions = [(os.POSIX_SPAWN_DUP2, null, n) for n in (0, 1, 2)]
            actions += [(os.POSIX_SPAWN_DUP2, theirs_r, 3), (os.POSIX_SPAWN_DUP2, theirs_w, 4)]
            self.pid = os.posix_spawn(argv[0], argv, env, file_actions=actions, setpgroup=0)
        except OSError:
            os.close(ours_r)
            os.close(ours_w)
            raise
        finally:
            for fd in (theirs_r, theirs_w, null):
                os.close(fd)
        self.read, self.write = ours_r, ours_w

    def wait(self) -> None:
        try:
            os.waitpid(self.pid, 0)
        except ChildProcessError:
            log.debug("Web view: the browser was collected already")


class WindowsProcess:
    """The browser with its two pipes as inheritable handles, named in its command line."""

    def __init__(self, argv: list[str], env: dict[str, str]):
        import msvcrt

        theirs_r, self.write = os.pipe()
        self.read, theirs_w = os.pipe()
        try:
            handles = [msvcrt.get_osfhandle(fd) for fd in (theirs_r, theirs_w)]
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            info = subprocess.STARTUPINFO(lpAttributeList={"handle_list": handles})
            self.proc = subprocess.Popen(
                [*argv, f"--remote-debugging-io-pipes={handles[0]},{handles[1]}"], env=env, startupinfo=info,
                close_fds=True, **_NO_WINDOW)
        except OSError:
            os.close(self.read)
            os.close(self.write)
            raise
        finally:
            os.close(theirs_r)
            os.close(theirs_w)
        self.pid = self.proc.pid

    def wait(self) -> None:
        self.proc.wait()


def arguments(browser: str, profile: Path) -> list[str]:
    argv = [browser, "--headless=new", "--remote-debugging-pipe", f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-component-update",
            "--disable-background-networking", "--disable-default-apps", "--mute-audio", "--hide-scrollbars",
            "--disable-features=Translate,msEdgeSidebarV2", "--window-size=1280,800",
            "--force-device-scale-factor=2"]    # else the pictures come at one dot per pixel, blurred on a phone
    if os.name != "nt" and os.geteuid() == 0:
        argv.append("--no-sandbox")              # Chromium refuses root otherwise (a container, the CI)
    return [*argv, "about:blank"]


class Browser:
    """One browser process: calls with their answers, and events to whoever has the page."""

    def __init__(self, on_end: Callable[[], None]):
        found = find_browser()
        if not found:
            raise WebError("web_missing", 501)
        self.profile = Path(tempfile.mkdtemp(prefix="huo-web-"))
        self._lock, self._next = threading.Lock(), 0
        self._waiting: dict[int, dict[str, Any]] = {}
        self.listeners: dict[str, Callable[[str, dict[str, Any]], None]] = {}
        self.alive, self._on_end = True, on_end
        start = WindowsProcess if os.name == "nt" else PosixProcess
        try:
            self.proc = start(arguments(found, self.profile), agent_env())
        except OSError as exc:
            shutil.rmtree(self.profile, ignore_errors=True)
            log.warning("Web view: the browser did not start (%s)", type(exc).__name__)
            raise WebError("web_start", 502) from exc
        threading.Thread(target=self._listen, name="web-view", daemon=True).start()
        try:
            self.call("Browser.setDownloadBehavior", {"behavior": "deny"}, wait=START)
        except WebError:
            self.close()
            raise

    def _listen(self) -> None:
        rest = b""
        while True:
            try:
                data = os.read(self.proc.read, 1 << 20)
            except OSError:
                data = b""
            if not data:
                break
            *whole, rest = (rest + data).split(b"\0")
            for raw in whole:
                self._message(json.loads(raw))
        self.alive = False
        with self._lock:
            waiting = list(self._waiting.values())
        for slot in waiting:
            slot["done"].set()
        self._on_end()
        self.proc.wait()
        for _ in range(20):                      # Windows frees its files a moment later
            shutil.rmtree(self.profile, ignore_errors=True)
            if not self.profile.exists():
                break
            time.sleep(.25)

    def _message(self, msg: dict[str, Any]) -> None:
        if "id" in msg:
            with self._lock:
                slot = self._waiting.pop(msg["id"], None)
            if slot:
                slot.update(result=msg.get("result"), error=msg.get("error"))
                slot["done"].set()
        elif listener := self.listeners.get(msg.get("sessionId", "")):
            listener(msg.get("method", ""), msg.get("params") or {})

    def send(self, method: str, params: dict[str, Any] | None = None, session: str = "",
             slot: dict[str, Any] | None = None) -> int:
        with self._lock:
            if not self.alive:
                raise WebError("web_ended", 410)
            self._next += 1
            if slot is not None:
                self._waiting[self._next] = slot
            msg = {"id": self._next, "method": method, "params": params or {}, **({"sessionId": session} if session else {})}
            try:
                data = memoryview(json.dumps(msg).encode() + b"\0")
                while data:
                    data = data[os.write(self.proc.write, data):]
            except OSError as exc:
                raise WebError("web_ended", 410) from exc
            return self._next

    def call(self, method: str, params: dict[str, Any] | None = None, session: str = "", wait: float = 0) -> dict[str, Any]:
        slot: dict[str, Any] = {"done": threading.Event()}
        number = self.send(method, params, session, slot)
        if not slot["done"].wait(wait or CALL):
            with self._lock:
                self._waiting.pop(number, None)
            log.warning("Web view: %s had no answer", method)
            raise WebError("web_slow", 504)
        if slot.get("error"):
            log.info("Web view: %s was refused (%s)", method, str(slot["error"].get("message"))[:200])
            raise WebError("web_failed", 502)
        if slot.get("result") is None:
            raise WebError("web_ended", 410)
        return slot["result"]

    def close(self) -> None:
        try:
            root = psutil.Process(self.proc.pid)
            found = [*root.children(recursive=True), root]
        except psutil.NoSuchProcess:
            found = []
        for p in found:
            try:
                p.kill()
            except psutil.Error as exc:
                log.debug("Web view: a process of the browser had ended (%s)", type(exc).__name__)
        with self._lock:
            if self.alive:
                self.alive = False
                os.close(self.proc.write)


class Page:
    """One open page: its last picture, its address, and what he does on it."""

    def __init__(self, browser: Browser, url: str, width: int, height: int, scale: float, mobile: bool):
        self.id, self.browser = secrets.token_urlsafe(12), browser
        self.seen_at = time.monotonic()
        self.url, self.title, self.loading, self.failed, self.note = url, "", True, "", ""
        self.frame, self.drawn, self.turn, self._ack = "", 0, 0, None
        self.closed = False
        self._size: tuple[Any, ...] = ()
        self._more, self.bell = threading.Condition(), Bell()
        self.target = browser.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.session = browser.call("Target.attachToTarget", {"targetId": self.target, "flatten": True})["sessionId"]
        browser.listeners[self.session] = self._event
        self._call("Page.enable")
        self.resize(width, height, scale, mobile)
        # A link to a new window opens here: there is only this one.
        self._call("Page.addScriptToEvaluateOnNewDocument", {"source": (
            "window.open=(u)=>{if(u)location.href=u;return null};addEventListener('click',e=>{"
            "const a=e.target.closest&&e.target.closest('a[target]');if(a)a.removeAttribute('target')},true)")})
        self.go(url)

    def _call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.browser.call(method, params, self.session)

    def _send(self, method: str, params: dict[str, Any]) -> None:
        self.browser.send(method, params, self.session)

    def _event(self, method: str, params: dict[str, Any]) -> None:
        with self._more:
            if method == "Page.screencastFrame":
                self.frame, self._ack, self.drawn = params["data"], params["sessionId"], self.turn + 1
            elif method == "Page.frameNavigated" and not params["frame"].get("parentId"):
                frame = params["frame"]
                if frame.get("unreachableUrl"):
                    self.url, self.failed = frame["unreachableUrl"], "web_unreachable"
                else:
                    self.url, self.failed = frame["url"] + frame.get("urlFragment", ""), ""
            elif method == "Page.navigatedWithinDocument":
                self.url = params["url"]
            elif method in ("Page.frameStartedLoading", "Page.frameStoppedLoading"):
                self.loading = method == "Page.frameStartedLoading"
            elif method == "Page.javascriptDialogOpening":
                # Nobody can press it there: a question gets "no", a notice is said on the page.
                self.note = str(params.get("message") or "")[:300]
                self._send("Page.handleJavaScriptDialog", {"accept": params.get("type") in ("alert", "beforeunload")})
            else:
                return
            self._changed()

    def _changed(self) -> None:
        self.turn += 1
        self._more.notify_all()
        self.bell.ring()

    # ---------------------------------------------------------------- looking
    def next(self, turn: int, wait: float) -> tuple[int, dict[str, Any]]:
        """What changed since `turn`. The browser draws the next picture only when this one is taken."""
        with self._more:
            self.seen_at = time.monotonic()
            if self.turn == turn and not self.closed:
                self._more.wait(wait)
            ack, self._ack = self._ack, None
            data = {"url": self.url, "loading": self.loading, "failed": self.failed, "note": self.note, "closed": self.closed}
            if self.frame and self.drawn > turn:
                data["frame"] = self.frame
            self.note = ""
            now = self.turn
        if ack is not None and not self.closed:
            try:
                self._send("Page.screencastFrameAck", {"sessionId": ack})
            except WebError:
                log.debug("Web view: the browser ended")
        return now, data

    def resize(self, width: Any, height: Any, scale: Any, mobile: Any) -> None:
        if not all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in (width, height, scale)):
            raise WebError("web_input", 400)
        w, h = (int(max(SIZE[0], min(n, SIZE[1]))) for n in (width, height))
        size = (w, h, round(max(1.0, min(float(scale), 2.0)), 2), bool(mobile))
        if size == self._size:
            return
        self._size = size
        self._call("Emulation.setDeviceMetricsOverride", {
            "width": w, "height": h, "deviceScaleFactor": size[2], "mobile": size[3]})
        self._call("Emulation.setTouchEmulationEnabled", {"enabled": size[3]})
        self._call("Page.stopScreencast")
        self._call("Page.startScreencast", {"format": "jpeg", "quality": QUALITY,
                                            "maxWidth": int(w * size[2]), "maxHeight": int(h * size[2])})

    # ------------------------------------------------------------------ using
    def go(self, url: str) -> None:
        with self._more:
            self.url, self.loading, self.failed = url, True, ""
            self._changed()
        # The answer comes when the server answers; the page is told by its events, not by this.
        self._send("Page.navigate", {"url": url})

    def step(self, by: int) -> None:
        history = self._call("Page.getNavigationHistory")
        at = history["currentIndex"] + by
        entries = history["entries"]
        if 0 <= at < len(entries) and entries[at]["url"] != "about:blank":
            self._call("Page.navigateToHistoryEntry", {"entryId": entries[at]["id"]})

    def act(self, event: Any) -> dict[str, Any]:
        """One thing he did: {"do": tap | move | down | up | wheel | text | key | back | forward | reload}."""
        self.seen_at = time.monotonic()
        if not isinstance(event, dict):
            raise WebError("web_input", 400)
        do = event.get("do")
        if do in ("tap", "move", "down", "up", "wheel"):
            x, y, dx, dy = (event.get(k, 0) for k in ("x", "y", "dx", "dy"))
            if not all(isinstance(n, (int, float)) and abs(n) < 1e5 for n in (x, y, dx, dy)):
                raise WebError("web_input", 400)
            flags = self._flags(event)
            mouse = {"x": x, "y": y, "modifiers": flags}
            if do == "wheel":
                self._send("Input.dispatchMouseEvent", {**mouse, "type": "mouseWheel", "deltaX": dx, "deltaY": dy})
                return {}
            if do == "move":
                self._send("Input.dispatchMouseEvent", {**mouse, "type": "mouseMoved", "buttons": int(bool(event.get("held"))),
                                                        "button": "left" if event.get("held") else "none"})
                return {}
            press = {**mouse, "button": "left", "clickCount": 2 if event.get("twice") else 1}
            if do != "up":
                self._send("Input.dispatchMouseEvent", {**mouse, "type": "mouseMoved"})
                self._send("Input.dispatchMouseEvent", {**press, "type": "mousePressed", "buttons": 1})
            if do == "down":
                return {}
            try:
                # Answered once the page has dealt with it, so what follows is asked after it.
                self._call("Input.dispatchMouseEvent", {**press, "type": "mouseReleased"})
                return {"typing": self._typing()}
            except WebError as exc:
                if exc.key != "web_failed":
                    raise
                return {"typing": False}         # what he pressed led to another page, and this one is gone
        if do == "text":
            text = event.get("text")
            if not isinstance(text, str) or len(text) > MAX_TEXT:
                raise WebError("web_input", 400)
            self._send("Input.insertText", {"text": text})
        elif do == "key":
            self._key(event)
        elif do in ("back", "forward"):
            self.step(-1 if do == "back" else 1)
        elif do == "reload":
            self._send("Page.reload", {})
        else:
            raise WebError("web_input", 400)
        return {}

    @staticmethod
    def _flags(event: dict[str, Any]) -> int:
        return sum(bit for name, bit in MODIFIERS.items() if event.get(name) is True)

    def _key(self, event: dict[str, Any]) -> None:
        name, flags = event.get("key"), self._flags(event)
        if name in KEYS:
            code, text = KEYS[name]
        elif isinstance(name, str) and len(name) == 1 and flags & 6 and name.isascii() and name.isalnum():
            code, text = ord(name.upper()), ""   # Ctrl+A and its like; a letter alone is text
        else:
            raise WebError("web_input", 400)
        base = {"key": name, "code": name if len(name) > 1 else ("Key" if name.isalpha() else "Digit") + name.upper(),
                "windowsVirtualKeyCode": code, "modifiers": flags}
        command = {"a": "selectAll", "z": "undo"}.get(name.lower()) if flags & 6 else None
        self._send("Input.dispatchKeyEvent", {**base, "type": "keyDown" if text else "rawKeyDown", "text": text,
                                              **({"commands": [command]} if command else {})})
        self._send("Input.dispatchKeyEvent", {**base, "type": "keyUp"})

    def _typing(self) -> bool:
        """Whether what he touched takes text, so the phone shows its keyboard."""
        got = self._call("Runtime.evaluate", {"returnByValue": True, "timeout": 500, "expression": (
            "(()=>{let e=document.activeElement;while(e&&e.shadowRoot&&e.shadowRoot.activeElement)e=e.shadowRoot.activeElement;"
            "return !!e&&(e.isContentEditable||e.tagName==='TEXTAREA'||(e.tagName==='INPUT'&&"
            "!/^(button|checkbox|radio|submit|reset|file|range|color|image)$/.test(e.type)))})()")})
        return (got.get("result") or {}).get("value") is True

    def ended(self) -> None:
        with self._more:
            self.closed = True
            self._changed()

    def close(self) -> None:
        self.browser.listeners.pop(self.session, None)
        self.ended()
        try:
            self.browser.send("Target.closeTarget", {"targetId": self.target})
        except WebError:
            log.debug("Web view: the browser had ended")


class WebViews:
    """The open pages and the browser behind them, started with the first and ended after the last."""

    def __init__(self) -> None:
        self._pages: dict[str, Page] = {}
        self._browser: Browser | None = None
        self._lock = threading.Lock()

    def _over(self) -> None:
        for page in list(self._pages.values()):
            page.ended()

    def open(self, url: str, width: Any, height: Any, scale: Any, mobile: Any) -> Page:
        url = address(url)
        with self._lock:
            self._pages = {k: p for k, p in self._pages.items() if not p.closed}
            if len(self._pages) >= MAX_PAGES:
                oldest = min(self._pages.values(), key=lambda p: p.seen_at)
                self._pages.pop(oldest.id).close()
            if self._browser is None or not self._browser.alive:
                self._browser = Browser(self._over)
                threading.Thread(target=self._idle, args=(self._browser,), name="web-view-idle", daemon=True).start()
            page = Page(self._browser, url, width, height, scale, mobile)
            self._pages[page.id] = page
            return page

    def get(self, id_: str) -> Page:
        page = self._pages.get(id_)
        if page is None or page.closed:
            raise WebError("web_ended", 410)
        return page

    def close(self, id_: str) -> None:
        with self._lock:
            page = self._pages.pop(id_, None)
        if page is not None:
            page.close()

    def tidy(self) -> bool:
        """Close what nobody looks at; True when nothing is left."""
        for page in [p for p in list(self._pages.values()) if p.closed or time.monotonic() - p.seen_at > IDLE]:
            self.close(page.id)
        return not self._pages

    def _idle(self, browser: Browser) -> None:
        empty = 0
        while browser.alive:
            time.sleep(5)
            empty = empty + 1 if self.tidy() else 0
            if empty < 6:
                continue
            with self._lock:
                if not self._pages:
                    browser.close()

    def close_all(self) -> None:
        with self._lock:
            browser, self._browser = self._browser, None
            self._over()
            self._pages.clear()
        if browser is not None:
            browser.close()


# ------------------------------------------------------------------ what serves pages here

def servers(folder: Path | None = None, *, connections: Callable[[], Any] | None = None) -> list[dict[str, Any]]:
    """The development servers listening on this computer, the ones started in `folder` first."""
    listen = connections or (lambda: psutil.net_connections(kind="tcp"))
    found: dict[int, dict[str, Any]] = {}
    try:
        all_ = listen()
    except psutil.Error as exc:
        log.info("Web view: the listening ports could not be read (%s)", type(exc).__name__)
        return []
    root = os.path.normcase(os.path.realpath(folder)) if folder else ""
    for c in all_:
        if c.status != psutil.CONN_LISTEN or not c.pid or c.pid == os.getpid() or c.laddr.port in found:
            continue
        if c.laddr.ip not in ("127.0.0.1", "0.0.0.0", "::", "::1", "::ffff:127.0.0.1"):
            continue
        try:
            process = psutil.Process(c.pid)
            name = process.name()
            if not SERVERS.match(name):
                continue
            where = os.path.normcase(os.path.realpath(process.cwd()))
        except psutil.AccessDenied:
            where = ""
        except (psutil.Error, OSError):          # it ended meanwhile
            continue
        here = bool(root) and (where == root or where.startswith(root + os.sep))
        found[c.laddr.port] = {"port": c.laddr.port, "name": Path(name).stem, "here": here}
    return sorted(found.values(), key=lambda s: (not s["here"], s["port"]))[:20]
