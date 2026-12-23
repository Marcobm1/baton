"""TL-01: a failed action stays in the app.

A browser that meets a refusal gets a page of Huo's (error.html: the message,
Back and Reload, the right status); programs keep FastAPI's JSON. Forms marked
data-async post with fetch (static/forms.js): a failure is a toast and the page
stays; a success that lands elsewhere still goes there."""

from __future__ import annotations

import html as html_lib
import os
import re
import time

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.i18n import strings

import test_chat_browser as visual
from test_gn160_merge_now import OTHER_SHA, SHA, FakeGitHub, pr, _app as merge_app
from test_gn226_quota_hold import _app as hold_app, stopped
from test_queue_edits_browser import _serve

HTML = {"accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}


def _csrf(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page)[1]


# ------------------------------------------------------------------ the error page

@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_bad_form_token_is_a_page_with_a_notice_and_403(tmp_path, monkeypatch, lang):
    t = strings(lang)
    client, _ = merge_app(tmp_path, monkeypatch, FakeGitHub(pr()), lang)
    r = client.post("/tasks/t1/merge", data={"csrf": "bad", "sha": SHA},
                    headers=HTML | {"referer": "http://testserver/tasks/t1"})
    assert r.status_code == 403 and r.headers["content-type"].startswith("text/html")
    page = html_lib.unescape(r.text)
    assert 'class="notice notice-bad' in page and 'role="alert"' in page
    assert t["err_token"] in page
    assert f'data-error-message="{t["err_token"]}"' in page
    assert f">{t['err_back']}</a>" in page and f">{t['err_reload']}</a>" in page
    # After a POST, Back and Reload both go to the page the form was on (never the POST again).
    assert page.count('href="/tasks/t1"') == 2
    assert t["err_status"].format(code=403) in page
    # The page may reach someone not signed in: never the form token, never the sidebar.
    assert 'name="huo-csrf"' not in page and client.app.state.ctx.csrf_token not in page
    assert 'class="sidebar' not in page


def test_programs_and_scripts_keep_json(tmp_path, monkeypatch):
    client, _ = merge_app(tmp_path, monkeypatch, FakeGitHub(pr()))
    r = client.post("/tasks/t1/merge", data={"csrf": "bad", "sha": SHA})     # Accept */*: a script, a test
    assert r.status_code == 403 and r.json() == {"detail": "Invalid form token; reload the page."}
    r = client.post("/tasks/t1/merge", data={"csrf": "bad", "sha": SHA}, headers=HTML | {"x-huo-async": "1"})
    assert r.status_code == 403 and r.json()["detail"].startswith("Invalid form token")
    r = client.post("/api/tasks", headers=HTML)                              # /api/ is always JSON
    assert r.status_code == 405 and r.headers["content-type"].startswith("application/json")


def test_an_address_with_nothing_says_so_and_offers_the_way_out(tmp_path, monkeypatch):
    client, _ = merge_app(tmp_path, monkeypatch, FakeGitHub(pr()))
    r = client.get("/tasks/nope", headers=HTML | {"referer": "https://evil.example/tasks"})
    assert r.status_code == 404
    page = html_lib.unescape(r.text)
    assert "Unknown task" not in page and "<h1>There is nothing here</h1>" in page          # HX-102: what a route says of it is for programs
    assert 'href="/" data-history-back' in page                 # Back: home, not the other site
    assert 'href="/">Projects</a>' in page and ">Reload<" not in page                      # asking again does not help
    assert "evil.example" not in page


def test_an_incomplete_form_is_a_page_too(tmp_path):
    t = strings("en")
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang="en")))
    r = client.post("/notes/save", data={"scope": "nowhere"}, headers=HTML)
    assert r.status_code == 422 and t["err_form_incomplete"] in html_lib.unescape(r.text)
    r = client.post("/notes/save", data={"scope": "nowhere"})
    assert r.status_code == 422 and r.headers["content-type"].startswith("application/json")


# ------------------------------------------------------------------ the forms

def test_the_actions_are_marked_and_the_script_is_on_every_page(tmp_path, monkeypatch):
    t = strings("en")
    client, _ = merge_app(tmp_path, monkeypatch, FakeGitHub(pr()))
    page = client.get("/tasks/t1").text
    assert re.search(r'<form [^>]*action="/tasks/t1/merge"[^>]*data-async[ >]', page)
    assert '<script src="/static/forms.js' in page
    assert f'data-reload="{t["err_reload"]}"' in page

    client, store = hold_app(tmp_path / "hold", monkeypatch)
    store.save(stopped(resets_at=time.time() + 3600))
    page = client.get("/tasks").text
    assert f'action="/tasks/stopped/retry" class="inline-form" data-async="{t["async_retried"]}"' in page
    assert f'action="/tasks/queue/resume" class="inline-form" data-async="{t["async_resumed"]}"' in page
    detail = client.get("/tasks/stopped").text
    assert f'class="limit-retry-form" data-async="{t["async_retried"]}"' in detail


def test_merge_now_says_its_result_to_the_script(tmp_path, monkeypatch):
    t = strings("en")
    gh = FakeGitHub(pr())
    client, _ = merge_app(tmp_path, monkeypatch, gh)
    csrf = _csrf(client.get("/tasks/t1").text)
    gh.live = pr(head_sha=OTHER_SHA)
    r = client.post("/tasks/t1/merge", data={"csrf": csrf, "sha": SHA})   # follows the redirect, as fetch does
    page = html_lib.unescape(r.text)
    assert f'<span data-async-result="warn" hidden>{t["merge_now_changed"]}</span>' in page


# ------------------------------------------------------------------ in a browser (opt-in)

browser_only = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


def _open(chromium, app):
    browser, expect = chromium
    server, worker, sock = _serve(app)
    context = browser.new_context(viewport={"width": 390, "height": 800})
    page = context.new_page()
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"

    def close():
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
    return page, expect, base, close


def _two_taps(page, form):
    go = page.locator(f"{form} [data-step-go]")
    go.click()
    page.wait_for_timeout(450)    # task-live.js ignores a second tap in the first 400 ms
    go.click()


@browser_only
def test_a_failed_merge_now_leaves_the_page_in_place_with_a_toast(chromium, tmp_path, monkeypatch):
    t = strings("en")
    gh = FakeGitHub(pr())
    client, store = merge_app(tmp_path, monkeypatch, gh)
    page, expect, base, close = _open(chromium, client.app)
    try:
        page.goto(f"{base}/tasks/t1")
        page.evaluate("window.__still = true")              # gone if the page reloads
        gh.live = pr(head_sha=OTHER_SHA)                    # someone pushed: GitHub would refuse
        _two_taps(page, ".merge-now-form")
        toast = page.locator("[data-notify]")
        expect(toast).to_contain_text(t["merge_now_changed"])
        expect(toast).to_have_attribute("role", "alert")
        assert page.url == f"{base}/tasks/t1" and page.evaluate("window.__still === true")
        expect(page.locator(".merge-now-form [data-step-go]")).to_be_enabled()
        assert gh.merged == [] and not store.get("t1").merged

        # A refusal with a status (a stale form token) is a toast too, with the server's words.
        page.evaluate("document.querySelector('.merge-now-form [name=csrf]').value = 'bad'")
        _two_taps(page, ".merge-now-form")
        toast = toast.last                                  # beside the first, which stays until he closes it
        expect(toast).to_contain_text("Invalid form token")
        assert page.evaluate("window.__still === true") and gh.merged == []
        # The toast keeps a readable width on a phone, Reload and the close button included.
        page.wait_for_timeout(300)   # after its slide-in
        assert toast.bounding_box()["width"] > 300
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / "tl01-merge-refused-toast.png")
    finally:
        close()


@browser_only
def test_retry_still_lands_on_the_new_task(chromium, tmp_path, monkeypatch):
    t = strings("en")
    client, store = hold_app(tmp_path, monkeypatch)
    store.save(stopped(resets_at=time.time() + 3600))
    page, expect, base, close = _open(chromium, client.app)
    try:
        page.goto(f"{base}/tasks/stopped")
        page.locator(".limit-retry-form button[type=submit]").click()
        page.wait_for_url(re.compile(r"/tasks/(?!stopped$)[^/?#]+$"))
        new_id = page.url.rsplit("/", 1)[1]
        assert store.get(new_id).status == "queued"
        expect(page.locator("[data-notify]")).to_contain_text(t["async_retried"])

        # Retrying the same stop again is refused (409): the page stays, with a red toast.
        page.go_back()
        page.wait_for_url(f"{base}/tasks/stopped")
        page.evaluate("window.__still = true")
        page.locator(".limit-retry-form button[type=submit]").click()
        toast = page.locator("[data-notify]")
        expect(toast).to_have_attribute("role", "alert")
        expect(toast).to_contain_text("can be retried here")
        assert page.url == f"{base}/tasks/stopped" and page.evaluate("window.__still === true")
    finally:
        close()


@browser_only
def test_without_scripts_a_refusal_is_huos_page_with_back_and_reload(chromium, tmp_path, monkeypatch):
    t = strings("en")
    gh = FakeGitHub(pr())
    client, _ = merge_app(tmp_path, monkeypatch, gh)
    browser, expect = chromium
    server, worker, sock = _serve(client.app)
    context = browser.new_context(viewport={"width": 390, "height": 800}, java_script_enabled=False)
    try:
        page = context.new_page()
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        page.goto(f"{base}/tasks/t1")
        client.app.state.ctx.csrf_token = "rotated"      # the page's form token is now stale
        page.locator(".merge-now-form [data-step-go]").click()   # no scripts: it posts at once
        expect(page.locator(".notice-bad")).to_contain_text("Invalid form token")
        assert page.url == f"{base}/tasks/t1/merge"
        expect(page.get_by_role("link", name=t["err_back"])).to_have_attribute("href", "/tasks/t1")
        expect(page.get_by_role("link", name=t["err_reload"])).to_have_attribute("href", "/tasks/t1")
        assert gh.merged == []
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / "tl01-error-page.png")
        page.get_by_role("link", name=t["err_reload"]).click()
        expect(page.locator(".merge-now-form")).to_be_visible()  # back on the task, nothing sent again
        assert gh.merged == []
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
