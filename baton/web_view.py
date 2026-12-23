"""HX-24: a page of this computer (a dev server, usually) seen and used from any of his devices.

`http://localhost:5173` on the phone is the phone, not the PC. So the PC opens the page in its own
browser (Edge, Chrome or Chromium, without a window) and Huo sends the picture of it and returns
the taps and the keys, as T3 Code does. Nothing is proxied: cookies, web sockets and absolute
addresses of the page work because it is really open on the PC.

The browser is driven through a pair of pipes only Huo holds (`--remote-debugging-pipe`), never a
port that another program of the computer could use. It has its own empty profile, deleted when it
ends: none of his sessions. It ends when nobody has looked for some minutes. If Huo is ended at once,
nobody deletes it: the next Huo does as it starts (`sweep`, HX-119).

HX-70: he goes where he likes, but never to Huo's own page; while an agent uses the page, it opens only
addresses of this computer (`outside()`), wherever the address comes from: what is written, a link, a
redirect or a window the page opens. Each page has cookies and storage of its own. What the page says (console, failed requests, the element he points at) stays in memory, cut
and without what looks like a key (`web_log.py`); `static/web-inside.js` is what reads it there.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import socket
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
from .web_log import PageLog, one_line, tidy

log = logging.getLogger(__name__)

MAX_PAGES = 4
IDLE = 300.0                 # seconds without anybody looking
CALL = 15.0
DEALT = 2.0                  # what a key waits, at most, for the page to have dealt with it
START = 60.0                 # the first answer: a browser that is not in memory is slow to come
QUALITY = 70
SIZE = (120, 5120)            # of the page: at 50 % of zoom it has twice the pixels of the screen
SCALE = (.5, 4.0)
MAX_ORIGINS = 50
PROFILE = re.compile(r"huo-web-(?:(\d{1,9})-)?[a-z0-9_]{8}")       # and the Huo that made it (HX-119)
DAY = 86400.0
INSIDE = Path(__file__).with_name("static") / "web-inside.js"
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
    """What he wrote as an http(s) address: "5173", "5173/x" and "localhost:5173/x" are enough."""
    text = str(text or "").strip()
    if len(text) > 2000 or re.search(r"[\s\x00-\x1f]", text) or not text:
        raise WebError("web_address", 400)
    if re.match(r"\d{1,5}([/?#]|$)", text):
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


def own_addresses() -> frozenset[str]:
    """The network addresses of this computer: a dev server says its own too (`Network: http://192.168.…`)."""
    try:
        return frozenset(a.address.split("%")[0] for every in psutil.net_if_addrs().values() for a in every
                         if a.family in (socket.AF_INET, socket.AF_INET6))
    except (psutil.Error, OSError) as exc:
        log.info("Web view: the addresses of this computer could not be read (%s)", type(exc).__name__)
        return frozenset()


def outside(url: str, addresses: frozenset[str] = frozenset(), huo: frozenset[int] = frozenset(), held: bool = True) -> str:
    """Why this address is not opened, or "". Never Huo's own page: whoever has it would be pressing the
    buttons of Huo. With the page `held` by an agent, only this computer's: what a page of the internet
    says is somebody else's words, and an address is a way to send things out."""
    refused = "web_outside" if held else "web_address"
    try:
        parts = urlsplit(url)
        host, port = (parts.hostname or "").rstrip("."), parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return refused
    here = host == "localhost" or host.endswith(".localhost") or host in addresses
    if not here:
        try:
            ip = ipaddress.ip_address(host)
            ip = getattr(ip, "ipv4_mapped", None) or ip
            here = ip.is_loopback or ip.is_unspecified or str(ip) in addresses
        except ValueError:
            here = False
    if parts.scheme not in ("http", "https"):
        return refused
    if not here:
        return refused if held else ""
    return "web_self" if port in huo else ""


# What Chromium says when a page does not come, as one of the few things that can be done about it.
_WHY = (("refused", r"CONNECTION_REFUSED"), ("certificate", r"CERT_|SSL_(?!PROTOCOL)"), ("not_https", r"SSL_PROTOCOL_ERROR"),
        ("slow", r"TIMED_OUT"), ("name", r"NAME_NOT_RESOLVED|NAME_RESOLUTION"), ("loop", r"TOO_MANY_REDIRECTS"),
        ("empty", r"EMPTY_RESPONSE|CONNECTION_(RESET|CLOSED)|INVALID_HTTP_RESPONSE|HTTP_RESPONSE_CODE_FAILURE|INCOMPLETE"))


def why(code: str) -> str:
    return next((name for name, pattern in _WHY if re.search(pattern, code)), "other")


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
            "--disable-features=Translate,msEdgeSidebarV2,Prerender2,HttpsUpgrades,HttpsFirstBalancedModeAutoEnable", "--window-size=1280,800",
            "--force-device-scale-factor=2"]    # else the pictures come at one dot per pixel, blurred on a phone
    if os.name != "nt" and os.geteuid() == 0:
        argv.append("--no-sandbox")              # Chromium refuses root otherwise (a container, the CI)
    return [*argv, "about:blank"]


def _in_use(folder: Path, huo: str) -> bool:
    """Whether the Huo that made this profile is still running. Those of before HX-119 do not say which: after a day, no."""
    made = folder.stat().st_mtime
    if not huo:
        return time.time() - made < DAY
    try:
        return psutil.Process(int(huo)).create_time() <= made + 1      # its number may be of another program by now
    except psutil.Error:                         # silent: it is not there any more
        return False


def sweep(where: Path | None = None) -> int:
    """HX-119: delete the profiles of browsers whose Huo was ended before it could (an update, the power)."""
    gone = 0
    for one in (where or Path(tempfile.gettempdir())).glob("huo-web-*"):
        name = PROFILE.fullmatch(one.name)
        try:
            if not name or one.is_symlink() or not one.is_dir() or _in_use(one, name[1] or ""):
                continue
        except OSError as exc:
            log.debug("Web view: %s could not be looked at (%s)", one.name, type(exc).__name__)
            continue
        shutil.rmtree(one, ignore_errors=True)
        gone += not one.exists()
    if gone:
        log.info("Web view: deleted what %d earlier browsers had left", gone)
    return gone


class Browser:
    """One browser process: calls with their answers, and events to whoever has the page."""

    def __init__(self, on_end: Callable[[], None]):
        found = find_browser()
        if not found:
            raise WebError("web_missing", 501)
        self.profile = Path(tempfile.mkdtemp(prefix=f"huo-web-{os.getpid()}-"))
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
            self.call("Target.setDiscoverTargets", {"discover": True})      # a window that a page opens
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
                try:
                    self._message(json.loads(raw))
                except WebError as exc:          # an event that was on its way when it was closed
                    log.debug("Web view: an event after the end (%s)", exc.key)
                except Exception as exc:         # HX-119: this thread also deletes the visit: one odd event does not end it
                    log.warning("Web view: an event was not dealt with (%s)", type(exc).__name__)
        with self._lock:
            waiting = list(self._waiting.values())
            if self.alive:                       # it ended by itself
                self.alive = False
                os.close(self.proc.write)
        os.close(self.proc.read)
        for slot in waiting:
            if "done" in slot:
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
            if slot and "then" in slot:          # asked from this same thread, which cannot wait for the answer
                if msg.get("result") is not None:
                    slot["then"](msg["result"])
            elif slot:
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
    """One open page: its last picture, its address, what it says, and what he does on it."""

    def __init__(self, browser: Browser, url: str, width: int, height: int, scale: float, mobile: bool,
                 refuse: Callable[[str, bool], str], scheme: Any = ""):
        self.id, self.browser, self._refuse = secrets.token_urlsafe(12), browser, refuse
        self.seen_at = time.monotonic()
        self.url, self.title, self.loading, self.failed, self.note = url, "", True, "", ""
        self.code, self.answered, self.back, self.forward = "", False, False, False
        self.tell: dict[str, str] | None = None        # something to say once: an address that was not opened
        self.frame, self.drawn, self.turn, self._ack = "", 0, 0, None
        self.closed = False
        self.scale = 1.0         # a page wider than a phone is drawn smaller there, and a press goes in the page's own pixels
        self.log = PageLog()
        self.driver: Any = None                        # the agent he lets use it (web_agent.py)
        self._trusts = False                           # a certificate made at home, for this computer's pages
        self._at, self._before, self._document, self._world, self._popups = "", ("", ""), "", 0, set()
        self._going = False                            # to a page that has not come yet
        self._origins: list[str] = []
        self._size: tuple[Any, ...] = ()
        self._more, self.bell = threading.Condition(), Bell()
        # Its own cookies and storage: what one conversation signs in to is not there for another.
        self.context = browser.call("Target.createBrowserContext", {"disposeOnDetach": True})["browserContextId"]
        browser.call("Browser.setDownloadBehavior", {"behavior": "deny", "browserContextId": self.context, "eventsEnabled": True})
        self.target = browser.call("Target.createTarget", {"url": "about:blank", "browserContextId": self.context})["targetId"]
        self.session = browser.call("Target.attachToTarget", {"targetId": self.target, "flatten": True})["sessionId"]
        browser.listeners[self.session] = self._event
        self._call("Page.enable")
        # Each document asks first, redirects included: `_document_asked` lets it go on or stops it.
        self._call("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document", "requestStage": "Request"}]})
        for domain in ("Network", "Log", "Runtime"):
            self._call(domain + ".enable")
        self.resize(width, height, scale, mobile)
        self.dress(scheme)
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
            elif method == "Fetch.requestPaused":
                self._document_asked(params)
                return
            elif method == "Page.frameNavigated":
                frame = params["frame"]
                origin = str(frame.get("securityOrigin") or "")
                if origin.startswith("http") and origin not in self._origins:
                    self._origins = [*self._origins, origin][-MAX_ORIGINS:]
                if frame.get("parentId"):
                    return
                self._world = 0
                if frame.get("unreachableUrl"):
                    self.url, self.failed = frame["unreachableUrl"], "web_unreachable"
                else:
                    self.url, self.failed, self.code = frame["url"] + frame.get("urlFragment", ""), "", ""
                self._at, self.log.origin, self._going = self.url, origin, False
                if self.driver is not None and not self.failed and not self.here(self.url):
                    self.let_go()                # one he had asked for before giving it, or kept from before
                self._history()
            elif method == "Page.navigatedWithinDocument":
                if params.get("frameId") != self.target:
                    return
                self.url = self._at = params["url"]
                self._history()
            elif method in ("Page.frameStartedLoading", "Page.frameStoppedLoading"):
                if params.get("frameId") != self.target:
                    return
                self.loading = method == "Page.frameStartedLoading"
                if not self.loading:
                    if self._going and self._at:     # stopped, refused or a file: he is still where he was
                        self.url, (self.failed, self.code) = self._at, self._before
                    elif self._going:
                        self.failed = self.failed or "web_stopped"
                    self._going = False
                    self._history()              # its title is known by now
            elif method == "Page.javascriptDialogOpening":
                # Nobody can press it there: a question gets "no", a notice is said on the page.
                self.note = tidy(self.log.hidden(str(params.get("message") or "")[:1200]), 300)
                self._send("Page.handleJavaScriptDialog", {"accept": params.get("type") in ("alert", "beforeunload")})
            elif method == "Network.requestWillBeSent" and params.get("type") == "Document" and params.get("frameId") == self.target:
                if params.get("requestId") != self._document:
                    if not self._going:
                        self._going, self._before = True, (self.failed, self.code)
                    self._document, self.answered = params["requestId"], False
                    self.log.clear()             # as a browser's console: each page starts its own
                self.log.event(method, params)
            elif method in ("Network.responseReceived", "Network.loadingFailed") and params.get("requestId") == self._document:
                self.answered = self.answered or method == "Network.responseReceived"
                if method == "Network.loadingFailed" and not params.get("canceled"):
                    self.code = str(params.get("errorText") or "")[:80]
                self.log.event(method, params)
            elif not self.log.event(method, params):
                return
            self._changed()

    def _document_asked(self, params: dict[str, Any]) -> None:
        url = str((params.get("request") or {}).get("url") or "")
        main = params.get("frameId") == self.target                  # a frame inside is part of the page
        refused = self._refused(url) if main else ""
        if not refused:
            if main and self._trusts and not self.here(url):
                self._trusts = False
                self._send("Security.setIgnoreCertificateErrors", {"ignore": False})
            self._send("Fetch.continueRequest", {"requestId": params["requestId"]})
            return
        self._send("Fetch.failRequest", {"requestId": params["requestId"], "errorReason": "Aborted"})
        self.said(refused, url)

    def here(self, url: str) -> bool:
        return not self._refuse(url, True)

    def _refused(self, url: str) -> str:
        return self._refuse(url, self.driver is not None)

    def let_go(self) -> None:
        """The agent has it no more; its program is told apart, because it answers when it can."""
        driver, self.driver = self.driver, None
        if driver is not None:
            threading.Thread(target=driver.over, name="web-agent-over", daemon=True).start()

    def said(self, key: str, url: str = "") -> None:
        """Say one thing once. With nothing open yet, it is what is on the page instead."""
        with self._more:
            if not self._at:
                self.failed, self.url, self.loading = key, self.url if key == "web_file" else url, False
            else:
                self.tell = {"key": key, "url": url[:2000] if key == "web_outside" else one_line(url)}
            self._changed()

    def _history(self) -> None:
        def then(got: dict[str, Any]) -> None:
            at, entries = got.get("currentIndex", 0), got.get("entries") or []
            with self._more:
                self.back = 0 < at <= len(entries) and entries[at - 1].get("url") != "about:blank"
                self.forward = at + 1 < len(entries)
                self.title = one_line(self.log.hidden(str(entries[at].get("title") or "")[:500]), 120) if at < len(entries) else ""
                self._changed()
        self.browser.send("Page.getNavigationHistory", {}, self.session, {"then": then})

    # What the browser tells of all its windows: `WebViews` passes what is about this one.
    def target_event(self, method: str, params: dict[str, Any]) -> None:
        about = params.get("targetInfo") or {}
        if method == "Browser.downloadWillBegin":
            self.said("web_file", str(params.get("suggestedFilename") or params.get("url") or ""))
        elif about.get("openerId") == self.target and about.get("type") == "page":
            url, popup = str(about.get("url") or ""), about.get("targetId")
            if popup not in self._popups and url.startswith(("http://", "https://")):
                self._popups.add(popup)
                self.browser.send("Target.closeTarget", {"targetId": popup})
                if refused := self._refused(url):
                    self.said(refused, url)
                else:
                    self.go(url)

    def _why(self) -> str:
        found = why(self.code)
        return "untrusted" if found == "certificate" and not self.here(self.url) else found

    def redraw(self) -> None:
        with self._more:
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
            data = {"url": self.url, "loading": self.loading, "failed": self.failed, "note": self.note, "closed": self.closed,
                    "title": self.title, "back": self.back, "forward": self.forward, "answered": self.answered,
                    "why": self._why() if self.failed == "web_unreachable" else "", "code": self.code.removeprefix("net::"),
                    "tell": self.tell, "said": self.log.counts(), "agent": self.driver.said if self.driver else None}
            if self.frame and self.drawn > turn:
                data["frame"] = self.frame
            self.note, self.tell = "", None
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
        size = (w, h, round(max(SCALE[0], min(float(scale), SCALE[1])), 3), bool(mobile))
        if size == self._size:
            return
        self._size = size
        self._call("Emulation.setDeviceMetricsOverride", {
            "width": w, "height": h, "deviceScaleFactor": size[2], "mobile": size[3]})
        self._call("Emulation.setTouchEmulationEnabled", {"enabled": size[3]})
        self._call("Page.stopScreencast")
        self._call("Page.startScreencast", {"format": "jpeg", "quality": QUALITY,
                                            "maxWidth": int(w * size[2]), "maxHeight": int(h * size[2])})

    def dress(self, scheme: Any) -> None:
        """Light or dark, for the pages that have both. This browser has no system to follow, so
        "as the system" is what his device says, which is who asks."""
        if scheme not in ("", "light", "dark"):
            raise WebError("web_input", 400)
        self._call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})

    # ------------------------------------------------------------------ using
    def go(self, url: str) -> None:
        if refused := self._refused(url):
            raise WebError(refused, 400)
        with self._more:
            if not self._going:
                self._going, self._before = True, (self.failed, self.code)
            self.url, self.loading, self.failed, self.code, self.answered = url, True, "", "", False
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
        """One thing he did: {"do": tap | move | down | up | wheel | text | key | back | forward | reload | fresh | stop
        | trust | empty | clear}."""
        self.seen_at = time.monotonic()
        if not isinstance(event, dict):
            raise WebError("web_input", 400)
        do = event.get("do")
        if do in ("tap", "move", "down", "up", "wheel"):
            x, y, dx, dy = (event.get(k, 0) for k in ("x", "y", "dx", "dy"))
            if not all(isinstance(n, (int, float)) and abs(n) < 1e5 for n in (x, y, dx, dy)):
                raise WebError("web_input", 400)
            if do in ("tap", "down"):
                self.zoomed()
            x, y, dx, dy = (n / self.scale for n in (x, y, dx, dy))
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
            self._typed(text, lambda send: send("Input.insertText", {"text": text}))
        elif do == "key":
            self._typed("", lambda send: self._key(event, send))
        elif do in ("back", "forward"):
            self.step(-1 if do == "back" else 1)
        elif do in ("reload", "fresh"):
            if self.failed:
                self.go(self.url)
            else:
                self._send("Page.reload", {"ignoreCache": do == "fresh"})
        elif do == "stop":
            self._send("Page.stopLoading", {})
        elif do == "trust":
            # A certificate made at home: only for a page of this computer, and until it is closed or he leaves for another.
            if not self.here(self.url):
                raise WebError("web_input", 400)
            self._trusts = True
            self._call("Security.setIgnoreCertificateErrors", {"ignore": True})
            self.go(self.url)
        elif do == "empty":
            self.empty()
        elif do == "clear":
            with self._more:
                self.log.clear()
                self._changed()
        else:
            raise WebError("web_input", 400)
        return {}

    def zoomed(self) -> float:
        try:
            self.scale = float(self.inside("view")[0]) or 1.0
        except WebError as exc:
            if exc.key != "web_failed":
                raise
            self.scale = 1.0                     # between two pages
        return self.scale

    @staticmethod
    def _flags(event: dict[str, Any]) -> int:
        return sum(bit for name, bit in MODIFIERS.items() if event.get(name) is True)

    def _key(self, event: dict[str, Any], send: Callable[[str, dict[str, Any]], None]) -> None:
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
        send("Input.dispatchKeyEvent", {**base, "type": "keyUp"})

    # ------------------------------------------------------------------ inside
    def inside(self, name: str, *args: Any) -> Any:
        """Ask something of `web-inside.js`, which lives in the page apart from the page's own scripts."""
        for again in (False, True):
            if not self._world:
                world = self._call("Page.createIsolatedWorld", {"frameId": self.target, "worldName": "huo"})["executionContextId"]
                self._call("Runtime.evaluate", {"expression": INSIDE.read_text("utf-8"), "contextId": world, "silent": True})
                self._world = world
            try:
                got = self._call("Runtime.callFunctionOn", {
                    "functionDeclaration": "function(name,...args){return huo[name](...args)}", "executionContextId": self._world,
                    "arguments": [{"value": a} for a in (name, *args)], "returnByValue": True, "silent": True})
                break
            except WebError as exc:
                self._world = 0                  # another page took its place meanwhile
                if exc.key != "web_failed" or again:
                    raise
        if got.get("exceptionDetails"):
            log.info("Web view: %s failed inside the page", name)
            raise WebError("web_failed", 502)
        return (got.get("result") or {}).get("value")

    def _typing(self) -> bool:
        """Whether what he touched takes text, so the phone shows its keyboard."""
        about = self.inside("typing")
        if not about["secret"]:
            with self._more:
                self.log.leave_field()
        return about["typing"] is True

    def _dealt(self, method: str, params: dict[str, Any]) -> None:
        """Send it and wait until the page has dealt with it, but not for long: one can keep its answer."""
        try:
            self.browser.call(method, params, self.session, wait=DEALT)
        except WebError as exc:
            if exc.key == "web_ended":
                raise

    def _typed(self, text: str, write: Callable[[Callable[[str, dict[str, Any]], None]], None]) -> None:
        """Write, and when it goes in a password field, let nothing that the page says repeat it."""
        def look() -> dict[str, Any]:
            try:
                return self.inside("typing")
            except WebError as exc:
                if exc.key == "web_ended":
                    raise
                return {"secret": True, "value": ""}         # in doubt, it is one
        before = look()
        if before["secret"]:
            with self._more:
                self.log.typing(text, before["value"] + text)
        # In a password, what it holds is asked after each key: asked before the page had the last one, a piece of it would be missing here.
        write(self._dealt if before["secret"] else self._send)
        if before["secret"]:
            after = look()
            with self._more:
                self.log.typing("", after["value"] if after["secret"] and after["value"] else before["value"] + text)

    def point(self, asked: dict[str, Any]) -> dict[str, Any]:
        """What is at a point, beside it or in an area, for him to say something about it. All that comes
        back was written by the page: each piece is one line, cut and without what looks like a key."""
        do = asked.get("do")
        numbers = [asked.get(k) for k in ("x", "y", "width", "height")[:{"at": 2, "pick": 2, "area": 4}.get(str(do), 0)]]
        if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and abs(n) < 1e5 for n in numbers):
            raise WebError("web_input", 400)
        self.seen_at = time.monotonic()
        if do == "walk" and asked.get("way") in ("up", "down", "next", "previous"):
            got = self.inside("walk", asked["way"])
        elif do in ("at", "pick", "area", "take"):
            got = self.inside(do, *numbers)
        elif do == "hide":
            return {"hide": self.inside("hide")}
        else:
            raise WebError("web_input", 400)
        if not isinstance(got, dict):
            raise WebError("web_nothing", 404)
        with self._more:
            clean = {k: one_line(self.log.hidden(str(got.get(k) or "")[:4000]), most) for k, most in
                     (("label", 80), ("selector", 400), ("tag", 500), ("name", 200), ("text", 300), ("url", 300), ("title", 120)) if k in got}
        return {**clean, "box": got.get("box"), **({"hide": got["hide"]} if "hide" in got else {})}

    def find(self, text: Any, step: Any) -> dict[str, int]:
        if not isinstance(text, str) or len(text) > 200 or step not in (-1, 0, 1):
            raise WebError("web_input", 400)
        got = self.inside("find", text, step)
        return {"at": int(got["at"]), "all": int(got["all"])}

    def picture(self) -> str:
        """What is on the screen, for an agent (a JPEG, base64). A password that the page shows goes covered."""
        self.inside("cover", True)
        try:
            return self._call("Page.captureScreenshot", {"format": "jpeg", "quality": QUALITY, "captureBeyondViewport": False})["data"]
        finally:
            self.inside("cover", False)

    def listed(self) -> dict[str, Any]:
        with self._more:
            return {**self.log.listed(), "url": one_line(self.log.hidden(self.url), 300)}

    def empty(self) -> None:
        """As if the page had never been opened: its cookies, what was kept for it and what it stored."""
        self._call("Network.clearBrowserCookies")
        self._call("Network.clearBrowserCache")
        for origin in list(self._origins):
            self._call("Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "all"})
        self.inside("forget")
        self._send("Page.reload", {"ignoreCache": True})

    def ended(self) -> None:
        with self._more:
            self.closed = True
            self._changed()

    def close(self) -> None:
        self.browser.listeners.pop(self.session, None)
        self.let_go()
        self.ended()
        try:
            self.browser.send("Target.disposeBrowserContext", {"browserContextId": self.context})      # and all it had
        except WebError:
            log.debug("Web view: the browser had ended")


class WebViews:
    """The open pages and the browser behind them, started with the first and ended after the last."""

    def __init__(self) -> None:
        self._pages: dict[str, Page] = {}
        self._browser: Browser | None = None
        self._lock = threading.Lock()
        self._addresses: frozenset[str] = frozenset()
        self._huo: frozenset[int] = frozenset()

    def _over(self) -> None:
        for page in list(self._pages.values()):
            page.ended()

    def refuse(self, url: str, held: bool) -> str:
        return outside(url, self._addresses, self._huo, held)

    def _told(self, method: str, params: dict[str, Any]) -> None:
        about = params.get("targetInfo") or {}
        whose = {params.get("frameId"), about.get("openerId")}
        for page in list(self._pages.values()):
            if page.target in whose:
                page.target_event(method, params)

    def open(self, url: str, width: Any, height: Any, scale: Any, mobile: Any, scheme: Any = "", huo: int = 0) -> Page:
        """`huo` is the port Huo itself answers on, which is never opened here."""
        url = address(url)
        with self._lock:
            self._huo = self._huo | {huo} if huo else self._huo
            self._addresses = own_addresses()
            if refused := self.refuse(url, False):
                raise WebError(refused, 400)
            self._pages = {k: p for k, p in self._pages.items() if not p.closed}
            if len(self._pages) >= MAX_PAGES:
                oldest = min(self._pages.values(), key=lambda p: p.seen_at)
                self._pages.pop(oldest.id).close()
            if self._browser is None or not self._browser.alive:
                self._browser = Browser(self._over)
                self._browser.listeners[""] = self._told
                threading.Thread(target=self._idle, args=(self._browser,), name="web-view-idle", daemon=True).start()
            page = Page(self._browser, url, width, height, scale, mobile, self.refuse, scheme)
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
