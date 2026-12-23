"""How long a page takes to open in a slow browser: python -m scripts.bench_open [--runs 5] [--only chat]

A throwaway Huo with invented conversations and the agents of the tests, in Chromium with its processor
slowed down four times and the network of a phone (40 ms, 20 Mbit/s). Each page is opened with nothing
kept (cold) and once more (warm). Medians, in milliseconds. Needs the `dev` packages and Chromium.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parents[1] / "tests"))

ANSWER = """### What changed

- **The form** keeps what he wrote when the server says no.
- The `retry` waits 1, 2 and 4 seconds.

```python
def retry(call, times=3):
    for n in range(times):
        try:
            return call()
        except OSError:
            time.sleep(2 ** n)
```

| Test | Before | After |
|---|---|---|
| `test_form` | fails | passes |

All the tests pass. See [the docs](https://example.com/docs).
"""
WATCH = """
  window.seen = { long: 0 };
  new PerformanceObserver(l => { for (const e of l.getEntries()) seen.long += Math.max(0, e.duration - 50); }).observe({ type: 'longtask', buffered: true });
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') seen.paint = e.startTime; }).observe({ type: 'paint', buffered: true });
  const look = () => { if (document.querySelector(WHAT)) seen.there = performance.now(); else requestAnimationFrame(look); };
  requestAnimationFrame(look);
"""


def history(app) -> str:
    kept, last = app.state.ctx.chat_history, ""
    for n in range(40):
        last = kept.create_thread(agent="claude-code" if n % 2 else "codex", model="claude-sonnet-5-6", effort="high",
                                  folder_key="scratch", folder_label="scratch", title=f"Conversation {n} about the form")["id"]
        for turn in range(30 if n == 39 else 1):
            kept.append_message(last, "user", f"Question {turn}: what is wrong with the form?")
            kept.append_message(last, "assistant", ANSWER)
    return last


def main() -> None:
    asked = argparse.ArgumentParser()
    asked.add_argument("--runs", type=int, default=5)
    asked.add_argument("--only", default="")
    asked.add_argument("--list", action="store_true", help="each file of the first cold visit")
    options = asked.parse_args()
    import pytest
    from fastapi.testclient import TestClient
    from playwright.sync_api import sync_playwright
    from test_agents_phase2 import _make_app
    from test_chat_layout_browser import chat_site

    patch = pytest.MonkeyPatch()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        app, scratch = _make_app(Path(folder), patch)
        scratch.mkdir()
        with TestClient(app), chat_site(app) as base, sync_playwright() as play:
            pages = [("chat", f"/chat?agent=claude-code&thread={history(app)}", ".msg-assistant .answer pre, .msg-assistant pre"),
                     ("new chat", "/chat?agent=claude-code", "[data-text]:not([disabled])"),
                     ("tasks", "/tasks", "main h1, main h2"), ("settings", "/settings", ".set-row"), ("projects", "/", "main")]
            browser = play.chromium.launch()
            print(f"{'page':10} {'':5} {'files':>5} {'KB':>6} {'paint':>6} {'there':>6} {'ready':>6} {'load':>6} {'blocked':>7}")
            for name, path, what in pages:
                if options.only and options.only != name:
                    continue
                found: dict[str, list] = {"cold": [], "warm": []}
                for run in range(options.runs):
                    context = browser.new_context(viewport={"width": 390, "height": 820}, is_mobile=True, has_touch=True, service_workers="block")
                    page = context.new_page()
                    page.add_init_script(WATCH.replace("WHAT", repr(what)))
                    wire = context.new_cdp_session(page)
                    wire.send("Network.enable")
                    wire.send("Network.emulateNetworkConditions", {"offline": False, "latency": 40, "downloadThroughput": 2_500_000, "uploadThroughput": 1_000_000})
                    wire.send("Emulation.setCPUThrottlingRate", {"rate": 4})
                    got: list = []
                    wire.on("Network.loadingFinished", lambda e, got=got: got.append(e["encodedDataLength"]))
                    for kind in ("cold", "warm"):
                        got.clear()
                        page.goto(base + path, wait_until="load")
                        page.wait_for_function("window.seen && seen.there && seen.paint")
                        page.wait_for_timeout(700)
                        said = page.evaluate("""() => { const n = performance.getEntriesByType('navigation')[0];
                            return { files: performance.getEntriesByType('resource').length + 1, ready: n.domContentLoadedEventEnd, load: n.loadEventEnd, ...seen } }""")
                        found[kind].append(said | {"kb": sum(got) / 1024})
                        if options.list and not run and kind == "cold":
                            for one in page.evaluate("performance.getEntriesByType('resource').map(e => [Math.round(e.startTime), Math.round(e.responseEnd), e.encodedBodySize, e.name.replace(location.origin, '').split('?')[0]])"):
                                print("   ", *one)
                    context.close()
                for kind, all_of in found.items():
                    mid = {key: median(one[key] for one in all_of) for key in ("files", "kb", "paint", "there", "ready", "load", "long")}
                    print(f"{name:10} {kind:5} {mid['files']:5.0f} {mid['kb']:6.0f} {mid['paint']:6.0f} {mid['there']:6.0f} {mid['ready']:6.0f} {mid['load']:6.0f} {mid['long']:7.0f}")
            browser.close()
    patch.undo()


if __name__ == "__main__":
    main()
