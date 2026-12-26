"""TC-10/11/12: render the real form with an offline catalog and no agent calls."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_chat_browser import chromium as chromium
from test_townhall import _make_app

from baton import quotas


@pytest.mark.parametrize("language,width", [("en", 1280), ("es", 390), ("es", 320)])
def test_team_navigation_steps_and_recommendations(chromium, tmp_path, monkeypatch, language, width):
    app = _make_app(tmp_path, monkeypatch, lang=language)
    ctx = app.state.ctx
    ctx.runner.agents_available = lambda: {"codex": "", "gemini": "", "claude-code": "", "opencode": "missing"}
    readings = [
        dict(provider=provider, kind="5h", left=left, age_s=age, source="local")
        for provider, left, age in [("gemini", 80, 60), ("codex", 70, 60), ("claude", 100, 3600),
                                    ("opencode", 100, 60)]
    ]
    monkeypatch.setattr(quotas, "all_windows", lambda *args: readings)
    client = TestClient(app)
    browser, expect = chromium
    page = browser.new_page(viewport={"width": width, "height": 844})
    try:
        # Keep the actual CSS, markup and composer script without background requests.
        page.route("**/*", lambda route: route.abort())
        page.set_content(client.get("/townhall").text)
        static = Path(__file__).parents[1] / "baton/static"
        page.add_style_tag(path=str(static / "townhall.css"))
        page.add_script_tag(path=str(static / "townhall.js"))
        page.locator("[data-next]").click()
        expect(page.locator("#th-topic")).to_be_focused()
        page.fill("#th-topic", "Is it ready?")
        page.fill("#th-output", "Three reasons")
        page.locator(".team-nav a").first.press("Enter")
        expect(page.locator("#team")).to_be_visible()
        page.evaluate('location.hash = "orchestrations"')
        expect(page.locator("#orchestrations")).to_be_visible()
        page.locator(".team-nav a").nth(1).press("Enter")
        expect(page.locator("#th-topic")).to_have_value("Is it ready?")
        page.click("[data-next]")
        page.locator("[data-mode=open_floor]").press("Space")
        page.click("[data-prev]")
        expect(page.locator("#th-output")).to_have_value("Three reasons")
        page.click("[data-next]")
        page.click("[data-next]")
        expect(page.locator("#th-mode")).to_have_value("open_floor")
        page.click("[data-th-suggest]")
        choices = page.locator("#council [data-th-family]")
        expect(choices.first).to_have_value("gemini")
        expect(choices.last).to_have_value("codex")
        expect(page.locator("#council .th-slot-num .agent-logo")).to_have_count(2)
        info = page.locator("#council .team-info").first
        reason = info.get_by_text(ctx.t["team_reason"])
        expect(reason).to_be_hidden()
        info.locator("summary").press("Enter")
        expect(reason).to_be_visible()
        expect(choices.first).to_have_value("gemini")
        page.locator("#council [data-th-model]").first.select_option(index=2)
        expect(info.get_by_text(ctx.t["team_manual"])).to_be_visible()
        page.locator("#council [data-th-add]").press("Enter")
        expect(choices.last).to_be_focused()
        choices.last.select_option("gemini")
        page.locator("#council [data-th-model]").last.select_option(index=1)
        page.locator("#council .th-advanced summary").press("Enter")
        page.locator("#th-moderator").select_option("2")
        page.locator("#council [data-th-remove]").first.press("Enter")
        expect(choices.first).to_be_focused()
        expect(page.locator("#th-moderator")).to_have_value("1")
        expect(page.locator("#council [data-th-num]").last).to_contain_text(ctx.t["th_moderator"])
        page.locator("#council [data-th-demo]").check()
        expect(page.locator("[data-th-suggest]")).to_be_hidden()
        expect(page.locator(".team-info").first).to_contain_text(ctx.t["team_demo"])
        assert page.locator("#council form").evaluate("form => form.checkValidity()")
    finally:
        page.close()


def test_output_appended_once_and_newest_successful_time_shown(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    captured = []

    def start(config, *, demo):
        assert demo
        captured.append(config.topic)
        return "example"

    monkeypatch.setattr(ctx.townhall, "start_session", start)
    data = {"csrf": ctx.csrf_token, "topic": "Question", "desired_output": " Two options ", "demo_mode": "1"}
    assert client.post("/townhall", data=data).status_code == 303
    assert captured == ["Question\n\nTwo options"]
    with ctx.townhall.store._connect() as db:
        db.execute("INSERT INTO sessions(id,topic,mode,status,started_at,participants_json) "
                   "VALUES ('demo','Question','council','completed',1,'[]')")
        db.executemany("INSERT INTO turns(session_id,phase,round_num,participant_id,participant_name,"
                       "model,content,duration_seconds,error) VALUES ('demo','open',1,'p','P','m','',?,?)",
                       [(1, ""), (2.25, ""), (3, "error")])
    assert '"timings": {"m": 2.25}' in client.get("/townhall").text
