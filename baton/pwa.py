"""Pieces of the installed app (GN-118): the offline page and what other apps share (HX-85).

Standard library only. See docs/offline-and-share.md.
"""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from pathlib import Path

TOKENS_CSS = Path(__file__).resolve().parent / "static" / "paper-night.css"

TITLE_LIMIT = 200
DETAILS_LIMIT = 5000      # the New task form's default limit for the details box
FALLBACK_TITLE = 80       # a title made from the first line of a shared text


def _clean(value: str) -> str:
    """Drop NUL and other control characters (keep tabs and line breaks)."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value or "").strip()


# HX-85: what the share sheet offers Huo for. Chrome lists the app only for these; what the
# composer cannot take it says there, file by file.
SHARED_TYPES = ["image/*", "video/*", "audio/*", "text/*", "application/*",
                ".md", ".log", ".csv", ".json", ".yaml", ".yml", ".toml", ".py", ".js", ".ts", ".ipynb"]


def shared_words(title: str, text: str, url: str) -> str:
    """What another app shared, as he would have written it in the chat: the title, the text and the
    address, each once."""
    said: list[str] = []
    for part in (_clean(title), _clean(text), _clean(url)):
        if part and not any(part in one for one in said):
            said.append(part)
    return "\n\n".join(said)


def shared_draft(title: str, text: str, url: str) -> tuple[str, str]:
    """Turn what another app shared into a (title, details) draft for New task.

    Android puts the shared page's title in `title`, the selected text (often the
    page address too) in `text` and sometimes the address in `url`. The result only
    fills the form; the owner still reads it and presses send.
    """
    title, text, url = _clean(title), _clean(text), _clean(url)
    details = text
    if url and url not in details:
        details = f"{details}\n\n{url}".strip()
    if details == title:
        details = ""
    if not title:
        first = next((line.strip() for line in details.splitlines() if line.strip()), "")
        first = " ".join(first.split())
        title = first if len(first) <= FALLBACK_TITLE else first[: FALLBACK_TITLE - 1].rstrip() + "…"
        if details.split() == title.split():        # HX-102: one short line is all of it, not a title and the same again
            details = ""
    return title[:TITLE_LIMIT], details[:DETAILS_LIMIT]


@lru_cache(maxsize=1)
def mode_colours() -> dict[str, dict[str, str]]:
    """Paper and Night's colours by role ({"light": {...}, "dark": {...}}), read from
    static/paper-night.css, the one file that holds colours (DS-02). The pieces that
    cannot load a stylesheet use it: the theme-color tags, the manifest and the
    offline page, which the service worker serves without asking Huo for anything."""
    css = TOKENS_CSS.read_text(encoding="utf-8")

    def block(selector: str) -> dict[str, str]:
        start = css.index(selector + " {")
        body = css[start:css.index("}", start)]
        return dict(re.findall(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6})\b", body))

    return {"light": block("\n:root.paper-night"), "dark": block(':root.paper-night[data-theme="dark"]')}


def theme_colours() -> dict[str, str]:
    """The browser bar's colour in each mode: Paper's and Night's bar."""
    colours = mode_colours()
    return {"light": colours["light"]["bar"], "dark": colours["dark"]["bar"]}


def offline_document(t: dict, title: str, lang: str) -> str:
    """The page shown when Huo cannot be reached. Self-contained: no request is made for it.

    Paper and Night with the values of paper-night.css, the mode he chose in Huo (the same
    "baton-theme" key, read before the first paint), and the system's fonts: the page
    cannot fetch Lora or Poppins while Huo is away."""
    e = html.escape
    paper, night = mode_colours()["light"], mode_colours()["dark"]

    def roles(c: dict[str, str]) -> str:
        return (f"--bg: {c['ground']}; --fg: {c['text']}; --muted: {c['text-muted']}; "
                f"--accent: {c['accent']}; --on-accent: {c['on-accent']};")
    return f"""<!doctype html>
<html lang="{e(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>{e(t["offline_title"] % title)}</title>
<script>
  try {{ var m = localStorage.getItem("baton-theme"); if (m === "light" || m === "dark") document.documentElement.dataset.theme = m; }}
  catch (err) {{}}
</script>
<style>
  :root {{ color-scheme: light; {roles(paper)} }}
  @media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ color-scheme: dark; {roles(night)} }} }}
  :root[data-theme="dark"] {{ color-scheme: dark; {roles(night)} }}
  html, body {{ margin: 0; height: 100%; background: var(--bg); color: var(--fg);
    font: 16px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
  main {{ min-height: 100%; box-sizing: border-box; display: flex; flex-direction: column; align-items: center;
    justify-content: center; text-align: center; gap: .75rem; padding: 2rem 1.5rem; }}
  h1 {{ font: 600 1.5rem/1.25 Georgia, Cambria, "Times New Roman", serif; margin: 0; }}
  p {{ margin: 0; max-width: 28rem; }}
  .muted {{ color: var(--muted); font-size: .9rem; }}
  button {{ margin-top: .5rem; min-height: 44px; padding: 0 1.5rem; border: 0; border-radius: 12px;
    background: var(--accent); color: var(--on-accent); font: inherit; font-weight: 600; cursor: pointer; }}
</style>
</head>
<body>
<main>
  <h1>{e(t["offline_title"] % title)}</h1>
  <p>{e(t["offline_text"] % title)}</p>
  <button type="button" id="retry">{e(t["offline_retry"])}</button>
  <p class="muted" id="status" role="status">{e(t["offline_auto"])}</p>
</main>
<script>
  var retry = document.getElementById("retry");
  retry.addEventListener("click", function () {{ location.reload(); }});
  // /healthz is public and tiny. Huo marks its own answers with X-Huo, so a gateway
  // error from a proxy in front of it does not count as "back".
  function check() {{
    fetch("/healthz", {{ cache: "no-store" }}).then(function (r) {{
      if (r.ok && r.headers.has("x-huo")) location.reload();
    }}).catch(function () {{}});
  }}
  setInterval(function () {{ if (!document.hidden) check(); }}, 8000);
  document.addEventListener("visibilitychange", function () {{ if (!document.hidden) check(); }});
  window.addEventListener("online", check);
</script>
</body>
</html>
"""


SERVICE_WORKER = """\
// Huo service worker (GN-118). When opening a page fails because Huo cannot be reached, it
// shows a "Can't reach Huo" page instead of the browser's error. HX-85: what another app
// shares comes here first, waits in memory, and the chat's page asks for it.
// It never stores a page, an API answer or a file: no Cache API, no offline copy of
// anything that belongs to the owner. Everything else goes straight to the network.
const OFFLINE_PAGE = __PAGE__;
const GATEWAY = [502, 503, 504];

function offline() {
  return new Response(OFFLINE_PAGE, {
    status: 503,
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
  });
}

self.addEventListener("install", (event) => {
  // Only pages need this worker. Without this, every request goes through it, and one sent
  // while a page closes (the last delete, a draft) dies with the page. Chrome and Edge know
  // addRoutes; elsewhere it changes nothing.
  if (event.addRoutes) {
    event.waitUntil(event.addRoutes({
      condition: { not: { requestMode: "navigate" } }, source: "network",
    }).catch(() => {}));
  }
  self.skipWaiting();
});
self.addEventListener("activate", (event) => {
  // Clear anything a cache might hold (this worker never writes one).
  event.waitUntil(
    caches.keys().then((names) => Promise.all(names.map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

// HX-85: a share is a POST that the browser sends by itself, with no token of Huo's, so it never
// gets to Huo: the page takes it from here and sends it as anything else he attaches. One at a
// time, and only while this worker lives (a few minutes; signing in fits in them).
let shared = null;
async function receive(event) {
  let end = () => {};
  event.waitUntil(new Promise((resolve) => { end = resolve; setTimeout(resolve, 240000); }));
  try {
    const form = await event.request.formData();
    const words = (name) => String(form.get(name) || "").slice(0, 100000);
    if (shared) shared.end();
    shared = { title: words("title"), text: words("text"), url: words("url"),
      files: form.getAll("files").filter((one) => one instanceof File && one.size), end };
  } catch (error) { end(); }       // the page says that nothing came
  return Response.redirect("/chat?shared=1", 303);
}
self.addEventListener("message", (event) => {
  if (!event.data || event.data.type !== "huo-shared" || !event.ports[0]) return;
  const { end, ...rest } = shared || { end() {} };
  event.ports[0].postMessage(shared ? rest : null);
  shared = null;
  end();
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.mode === "navigate" && request.method === "POST" && new URL(request.url).pathname === "/share") {
    event.respondWith(receive(event));
    return;
  }
  if (request.mode !== "navigate" || request.method !== "GET") return;   // pages only
  event.respondWith(
    fetch(request).then(
      // 502/503/504 without Huo's own X-Huo header come from a proxy whose backend is down.
      (response) => (GATEWAY.includes(response.status) && !response.headers.has("x-huo")
        ? offline() : response),
      offline,
    ),
  );
});

// HX-59: Huo's own notices. What arrives was encrypted by Huo for this browser alone. With Huo in
// front of him the page says it instead; Apple asks for a system notice each time, so there always.
self.addEventListener("push", (event) => {
  let notice = {};
  try { notice = event.data ? event.data.json() : {}; } catch (error) { notice = {}; }
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const front = pages.find((page) => page.focused && page.visibilityState === "visible");
    const own = await self.registration.pushManager.getSubscription().catch(() => null);
    if (front && !notice.shown && !/\\.push\\.apple\\.com\\//.test(own ? own.endpoint : "")) {
      front.postMessage({ type: "huo-notice", notice });
      return;
    }
    if (self.navigator.setAppBadge) self.navigator.setAppBadge().catch(() => {});
    await self.registration.showNotification(String(notice.title || APP_NAME), {
      body: String(notice.body || ""), icon: "/static/huo-icon-192.png", badge: "/static/huo-badge-96.png",
      tag: notice.tag || undefined, renotify: !!(notice.tag && notice.again && !notice.silent), silent: !!notice.silent,
      data: { link: String(notice.link || "/") },
    });
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const wanted = new URL((event.notification.data || {}).link || "/", self.location.origin);
  const link = wanted.origin === self.location.origin ? wanted.href : self.location.origin + "/";
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const there = pages.find((page) => page.url.split("#")[0] === link.split("#")[0]);
    if (there) return there.focus();
    const any = pages.find((page) => new URL(page.url).origin === self.location.origin && page.navigate);
    if (any) {
      const moved = await any.navigate(link).catch(() => null);
      if (moved) return moved.focus();
    }
    return self.clients.openWindow(link);
  })());
});

// The browser changed this device's address by itself: Huo gets the new one.
self.addEventListener("pushsubscriptionchange", (event) => {
  event.waitUntil(self.clients.matchAll({ type: "window" }).then((pages) => pages.forEach((page) => page.postMessage({ type: "huo-again" }))));
});
"""


def service_worker_js(t: dict, title: str, lang: str) -> str:
    # json.dumps makes a valid JS string; "</" cannot matter in a .js file.
    return SERVICE_WORKER.replace("__PAGE__", json.dumps(offline_document(t, title, lang))).replace("APP_NAME", json.dumps(title))
