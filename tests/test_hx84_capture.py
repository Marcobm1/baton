"""HX-84: "/capture", a picture of a window of the computer he is at in the message."""

from __future__ import annotations

import re

from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401

# What the browser does when he chooses a window: a stream with one picture. `window.how` says how it goes.
WINDOWS = """
window.how = "given"; window.asked = [];
navigator.mediaDevices.getDisplayMedia = async options => {
  asked.push(options);
  if (how === "cancel") throw new DOMException("no", "NotAllowedError");
  if (how === "broken") throw new DOMException("no", "NotReadableError");
  const canvas = Object.assign(document.createElement("canvas"), {width: 640, height: 400}), pen = canvas.getContext("2d");
  const paint = () => { pen.fillStyle = "rgb(200, 40, 40)"; pen.fillRect(0, 0, 640, 400); };
  paint(); setInterval(paint, 40);
  window.stream = canvas.captureStream(25);
  return stream;
};
"""


@browser_only
def test_a_window_goes_in_the_message(chromium, huo):  # noqa: F811
    browser, expect = chromium
    _start(huo, "claude-code")
    with chat_site(huo[0]) as base:
        page = browser.new_page(viewport={"width": 1280, "height": 820})
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.add_init_script(WINDOWS)
        try:
            page.goto(base + "/chat?agent=claude-code")
            box, bar, toast = page.locator("[data-text]"), page.locator("[data-attach-bar] img"), page.locator(".notify-bad")
            box.fill("Look at ")
            def capture(how):
                page.evaluate(f"how = '{how}'")
                box.fill("/capt")
                expect(page.get_by_role("listbox").get_by_role("option")).to_contain_text(["/capture"])
                page.keyboard.press("Enter")
            capture("given")
            expect(bar).to_have_count(1)
            assert bar.evaluate("i => i.decode().then(() => [i.naturalWidth, i.naturalHeight])") == [640, 400]
            seen = bar.evaluate("""i => { const c = document.createElement("canvas"), p = c.getContext("2d"); p.drawImage(i, 0, 0); return [...p.getImageData(20, 20, 1, 1).data]; }""")
            assert seen[0] > 180 and seen[1] < 70                                              # it is that window
            assert page.evaluate("stream.getTracks().every(t => t.readyState === 'ended')")    # and it is let go
            assert page.evaluate("asked[0].audio") is False and page.evaluate("asked[0].selfBrowserSurface") == "exclude"
            expect(box).to_be_focused()
            assert box.input_value() == ""
            capture("cancel")                                                                  # his own Cancel says nothing
            page.wait_for_function("asked.length === 2")
            capture("broken")
            expect(toast).to_have_count(1)
            expect(toast).to_contain_text(re.compile("gave no picture"))
            expect(bar).to_have_count(1)
            assert errors == []
        finally:
            page.close()


@browser_only
def test_a_phone_is_not_offered_it(chromium, huo):  # noqa: F811
    browser, expect = chromium
    _start(huo, "claude-code")
    with chat_site(huo[0]) as base:
        page = browser.new_page(viewport={"width": 390, "height": 820})
        page.add_init_script("delete MediaDevices.prototype.getDisplayMedia")
        try:
            page.goto(base + "/chat?agent=claude-code")
            page.locator("[data-text]").fill("/c")
            expect(page.get_by_role("listbox").get_by_role("option").first).to_be_visible()
            expect(page.get_by_role("listbox")).not_to_contain_text("/capture")
        finally:
            page.close()
