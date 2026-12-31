"""Cross the complete workspace in one session, including the two client entries."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import pytest

from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import options
from test_hf41_contract import check_reference, features, register
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture(scope="module")
def combined(tmp_path_factory, released):  # noqa: F811
    app, preview = rehearsal(
        tmp_path_factory.mktemp("combined"), files=True, review=True, git=True, pulls=True,
        terminal=True, browser=True, projects=True, inbox=True, tasks=True, helpers=True,
        schedules=True, automations=True, learning=True, access=True, usage=True, machines=True,
    )
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


@pytest.mark.parametrize("entry", ["portable", "signed"])
@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_all_destinations_in_one_document(chromium, combined, entry, width, theme):  # noqa: F811
    base, ctx = combined
    browser, expect = chromium
    dist = Path(os.environ["HF04_DIST"]).resolve()
    probes = json.loads((dist.parent / "parity.json").read_text(encoding="utf-8"))
    errors, unexpected, documents = [], [], []

    def record(request):
        url = urlsplit(request.url)
        if url.scheme in ("http", "https"):
            if entry == "portable" or url.netloc != urlsplit(base).netloc:
                unexpected.append("network")
            if request.method != "GET" and url.path != "/login" and not url.path.startswith("/pilot/api/"):
                unexpected.append("write outside rehearsal")
        if request.resource_type == "document" and request.frame == page.main_frame:
            documents.append(url.path)

    with closing(browser.new_context(**options(width, theme, "es-ES"))) as context:
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(e.name))
        page.on("request", record)
        if entry == "signed":
            signed_in(page, base, ctx)
        else:
            page.goto((dist / "Huo.html").as_uri() + "#chat/pilot-a")
        loaded = len(documents)
        for probe in probes:
            view = probe["view"]
            page.evaluate("path => { location.hash = path }", probe["path"])
            target = page.locator(probe["selector"]).first
            expect(target, view).to_be_visible()
            # The portable file embeds required licence notices in hidden markup.
            # Check rendered text, UI labels and the title, including body portals.
            copy = page.evaluate("""() => [
              document.title, document.body.innerText,
              ...[...document.querySelectorAll('[title],[aria-label],[placeholder],[alt]')].flatMap(
                item => ['title','aria-label','placeholder','alt'].map(name=>item.getAttribute(name))
              )
            ].join('\\n')""")
            assert not re.search(r"\bt3[. -]?(?:code|codes|tools)\b", copy, re.I), view
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), view
            assert not errors and not unexpected and len(documents) == loaded, (view, errors, unexpected, documents)
            if folder := os.environ.get("HF04_OUTPUT"):
                path = Path(folder)
                path.mkdir(exist_ok=True, parents=True)
                page.screenshot(path=path / f"{width}-{theme}-{entry}-{view}.png", animations="disabled")
        page.evaluate("location.hash='missing'")
        expect(page.locator("main .notice")).to_be_visible()
        page.go_back()
        expect(page.locator(probes[-1]["selector"]).first).to_be_visible()
        assert len(documents) == loaded and not errors and not unexpected


def test_feature_references_in_pinned_checkout():
    fork = Path(os.environ["HF04_DIST"]).resolve().parent
    probes = json.loads((fork / "parity.json").read_text(encoding="utf-8"))
    views = {probe["view"] for probe in probes}
    for _, _, destination, _, _ in register("hf41-web.csv")[1:]:
        if destination.startswith("#"):
            assert destination[1:].split("/")[0] in views, destination
    for letter in "abcde":
        for _, _, _, source, test, _ in features(letter):
            check_reference(source, fork=fork)
            check_reference(test, test=True, fork=fork)
