"""Pieces of the installed app (GN-118): the offline page and the Android share target.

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
// Huo service worker (GN-118). It has one job: when opening a page fails because Huo
// cannot be reached, show a "Can't reach Huo" page instead of the browser's error.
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

self.addEventListener("fetch", (event) => {
  const request = event.request;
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
"""


def service_worker_js(t: dict, title: str, lang: str) -> str:
    # json.dumps makes a valid JS string; "</" cannot matter in a .js file.
    return SERVICE_WORKER.replace("__PAGE__", json.dumps(offline_document(t, title, lang)))
