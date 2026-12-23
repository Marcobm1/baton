"""What using a chat costs in a slow browser: python -m scripts.bench_use [--wide]

The other half of `bench_open`: the chat is open already, with 60 messages. Milliseconds the page is
busy for each letter he writes, for each piece of an answer that arrives and for each second of doing
nothing, with the processor slowed down four times. Needs the `dev` packages and Chromium.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "tests"))

WORDS = "Look at the form and tell me what is wrong with it. "
PIECES = """async piece => {
  const box = document.createElement('div'), text = piece.repeat(20), last = [...document.querySelectorAll('.msg-assistant')].pop();
  last.append(box);
  for (let at = 80; at < text.length; at += 80) {
    BatonChat.drawMd(box, text.slice(0, at), true);
    await new Promise(requestAnimationFrame);
  }
  box.remove();
  return Math.ceil(text.length / 80) - 1;
}"""


def main() -> None:
    asked = argparse.ArgumentParser()
    asked.add_argument("--wide", action="store_true", help="a computer's window, not a phone's")
    options = asked.parse_args()
    import pytest
    from fastapi.testclient import TestClient
    from playwright.sync_api import sync_playwright
    from test_agents_phase2 import _make_app
    from test_chat_layout_browser import chat_site

    from scripts.bench_open import ANSWER, history

    patch = pytest.MonkeyPatch()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        app, scratch = _make_app(Path(folder), patch)
        scratch.mkdir()
        with TestClient(app), chat_site(app) as base, sync_playwright() as play:
            browser = play.chromium.launch()
            context = browser.new_context(viewport={"width": 1440 if options.wide else 390, "height": 860}, service_workers="block")
            page = context.new_page()
            wire = context.new_cdp_session(page)
            wire.send("Performance.enable")
            page.goto(f"{base}/chat?agent=claude-code&thread={history(app)}", wait_until="load")
            page.wait_for_timeout(2500)
            page.locator("[data-text]").first.click()
            wire.send("Emulation.setCPUThrottlingRate", {"rate": 4})

            def cost(what: str, do) -> None:
                def now() -> dict:
                    return {one["name"]: one["value"] * 1000 for one in wire.send("Performance.getMetrics")["metrics"]}
                before = now()
                times = do()
                after = now()
                parts = [(after[key] - before[key]) / times for key in ("TaskDuration", "RecalcStyleDuration", "LayoutDuration", "ScriptDuration")]
                print(f"{what:22}" + "".join(f"{one:8.1f}" for one in parts))

            print(f"{'ms for each':22}{'busy':>8}{'style':>8}{'layout':>8}{'script':>8}")
            cost("letter he writes", lambda: page.keyboard.type(WORDS * 2, delay=60) or len(WORDS * 2))
            cost("piece of an answer", lambda: page.evaluate(PIECES, ANSWER))
            cost("second, doing nothing", lambda: page.wait_for_timeout(10_000) or 10)
            browser.close()
    patch.undo()


if __name__ == "__main__":
    main()
