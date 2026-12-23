"""GN-118: the "Can't reach Huo" page (service worker) and the Android share target.
The browser check is in test_offline_browser.py (opt-in); these run anywhere."""
import html
import json
import re

import pytest
from fastapi.testclient import TestClient

from baton import github, pwa
from baton.config import Settings
from baton.web import create_app


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)

    def make(**settings):
        settings.setdefault("self_update", False)
        return TestClient(create_app(Settings(data_dir=tmp_path, **settings)), follow_redirects=False)

    return make


# --- what another app shared becomes a draft ---------------------------------

def test_shared_page_keeps_title_and_adds_the_address():
    title, details = pwa.shared_draft("A bug report", "It crashes on save", "https://x.test/1")
    assert title == "A bug report"
    assert details == "It crashes on save\n\nhttps://x.test/1"


def test_android_often_puts_the_address_in_text_and_it_is_not_repeated():
    title, details = pwa.shared_draft("Page", "https://x.test/1", "https://x.test/1")
    assert (title, details) == ("Page", "https://x.test/1")


def test_without_a_title_the_first_line_names_the_task():
    title, details = pwa.shared_draft("", "\n  Fix the   login redirect \nmore", "")
    assert title == "Fix the login redirect"
    assert details.endswith("more")
    assert pwa.shared_draft("", " Fix the  login ", "") == ("Fix the login", "")          # HX-102: all of it is in the title
    long_title, _ = pwa.shared_draft("", "x" * 300, "")
    assert len(long_title) == pwa.FALLBACK_TITLE and long_title.endswith("…")


def test_a_title_that_only_repeats_the_text_is_not_duplicated():
    assert pwa.shared_draft("Same", "Same", "") == ("Same", "")


def test_limits_and_control_characters():
    title, details = pwa.shared_draft("t" * 500, "a\x00b" + "c" * 9000, "")
    assert len(title) == pwa.TITLE_LIMIT and len(details) == pwa.DETAILS_LIMIT
    assert "\x00" not in details and details.startswith("abc")
    assert pwa.shared_draft("", "", "") == ("", "")


# --- the manifest names the share target -------------------------------------

def test_manifest_takes_words_and_files(make_client):
    target = make_client().get("/manifest.webmanifest").json()["share_target"]
    files = target["params"].pop("files")
    assert target == {"action": "/share", "method": "POST", "enctype": "multipart/form-data",
                      "params": {"title": "title", "text": "text", "url": "url"}}
    assert [f["name"] for f in files] == ["files"] and {"image/*", "text/*", "application/*"} <= set(files[0]["accept"])


# --- /share fills New task and starts nothing --------------------------------

def test_share_opens_new_task_prefilled_with_a_note(make_client):
    client = make_client(lang="en")
    r = client.get("/share", params={"title": "Crash <b>on</b> save", "text": "Steps: 1 & 2",
                                     "url": "https://x.test/9"})
    assert r.status_code == 200
    assert 'class="task-form"' in r.text and 'action="/tasks"' in r.text
    assert 'value="Crash &lt;b&gt;on&lt;/b&gt; save"' in r.text          # escaped, not markup
    assert "Steps: 1 &amp; 2\n\nhttps://x.test/9" in r.text
    assert "Shared from another app" in r.text
    assert client.get("/tasks").text.count("Crash") == 0                  # nothing was created


def test_share_with_nothing_shows_a_plain_form_without_the_note(make_client):
    r = make_client(lang="en").get("/share")
    assert r.status_code == 200 and "Shared from another app" not in r.text
    assert "Shared from another app" not in make_client(lang="en").get("/tasks/new").text


def test_share_survives_the_login_and_needs_a_session(make_client):
    client = make_client(access_key="secret-k")
    r = client.get("/share?title=Hello&text=a%26b")
    assert r.status_code == 303
    location = r.headers["location"]
    assert location.startswith("/login?next=")
    assert "share" in location and "Hello" in location
    assert client.get("/tasks/new").status_code == 303


# --- the service worker ------------------------------------------------------

def test_service_worker_is_served_from_the_root_and_without_a_session(make_client):
    client = make_client(access_key="secret-k", title="HuoLab", lang="en")
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["service-worker-allowed"] == "/" and r.headers["cache-control"] == "no-cache"
    assert "x-huo" in r.headers
    # HEAD works too (the browser may check the script that way); POST does not pass the gate.
    assert client.post("/sw.js").status_code in (401, 405)


def test_service_worker_never_stores_anything(make_client):
    js = make_client(lang="en").get("/sw.js").text
    assert "addRoutes" in js          # only pages go through it: a closing page can still send
    page = _embedded_page(js)
    worker = js.replace(json.dumps(page), "")
    # It may delete caches (clean-up), never open or fill one.
    for forbidden in ("caches.open", "caches.match", ".put(", ".add(", ".addAll(", "localStorage", "indexedDB"):
        assert forbidden not in worker, forbidden
    # The offline page only reads the mode he chose (DS-02): it writes nothing anywhere.
    assert re.findall(r"localStorage\.\w+", page) == ["localStorage.getItem"]
    for forbidden in ("caches.", "indexedDB", "sessionStorage", "document.cookie", "setItem"):
        assert forbidden not in page, forbidden
    assert 'request.mode !== "navigate"' in js and 'request.method !== "GET"' in js
    assert "x-huo" in js


def _embedded_page(js: str) -> str:
    return json.loads(re.search(r"const OFFLINE_PAGE = (\".*\");\n", js).group(1))


@pytest.mark.parametrize("lang,heading", [("en", "Can&#x27;t reach HuoLab"), ("es", "No se puede llegar a HuoLab")])
def test_offline_page_is_localised_self_contained_and_escaped(make_client, lang, heading):
    page = _embedded_page(make_client(lang=lang, title="HuoLab").get("/sw.js").text)
    assert heading in page
    assert "<script src" not in page and "<link" not in page and "stylesheet" not in page
    assert 'id="retry"' in page and 'fetch("/healthz"' in page
    assert html.unescape(heading) in html.unescape(page)


def test_a_title_with_markup_cannot_break_the_offline_page(make_client):
    js = make_client(lang="en", title='</script><img src=x onerror=alert(1)>').get("/sw.js").text
    page = _embedded_page(js)
    assert "<img" not in page and "&lt;img" in page


def test_every_answer_is_marked_as_coming_from_huo(make_client):
    client = make_client()
    for path in ("/healthz", "/", "/static/sw-register.js", "/nope"):
        assert client.get(path).headers.get("x-huo") == "1", path


def test_pages_register_the_worker(make_client):
    for html_page in (make_client().get("/").text, make_client(access_key="k").get("/login").text):
        assert '<script src="/static/sw-register.js?v=' in html_page
    js = make_client().get("/static/sw-register.js").text
    assert 'register("/sw.js", { scope: "/" })' in js and "serviceWorker" in js


def test_both_languages_have_the_new_strings():
    from baton.i18n import STRINGS
    keys = ("offline_title", "offline_text", "offline_retry", "offline_auto", "share_note")
    for lang in ("en", "es"):
        assert not [k for k in keys if not STRINGS[lang].get(k)], lang
