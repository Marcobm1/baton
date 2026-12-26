"""A debate launched from a chat never requires a live provider or a second agent."""

import re
import threading
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from townhall import DemoAdapter
from townhall.models import Conclusion, SessionRecord

from baton import aides, chat_debate, chat_work, quotas, web
from baton.routes import townhall
from baton.task_store import UpdateInProgress
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import _say, _start, env  # noqa: F401
from test_townhall import _make_app

PREPARE = "/api/chat-debates/prepare"
START = "/api/chat-debates"
CODEX = {"provider": "codex", "model": "gpt-5.6-astra"}
CLAUDE = {"provider": "claude-code", "model": "claude-sonnet"}
BODY = {"once": "test_debate_123456", "agent": "codex", "topic": "Compare the options", "people": [CODEX, CLAUDE]}


@pytest.fixture
def debates(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(quotas, "all_windows", lambda *args: [])
    app = _make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    ctx.models.overview = lambda lang: {"models": []}
    starts = []

    def launch(cfg, *, demo):
        assert not demo
        starts.append(cfg)
        sid = "debate" + str(len(starts))
        end = Conclusion("codex", "Codex", "Resumen", "Usar una copia. <img src=x onerror=alert(1)>")
        ctx.townhall.store.save(SessionRecord(sid, cfg.topic, cfg.mode, "completed", cfg.workspace, cfg.language,
                                              cfg.participants, 100, finished_at=120, conclusion=end))
        return sid

    monkeypatch.setattr(ctx.townhall, "start_session", launch)
    return app, ctx, starts


@pytest.fixture
def api(debates):
    app, ctx, starts = debates
    client = TestClient(app)
    csrf = re.search(r'data-csrf="([^"]+)"', client.get("/chat?agent=codex").text)[1]
    return client, {"X-Baton-CSRF": csrf}, ctx, starts


def test_prepare_asks_only_for_missing_choices_and_never_starts(api):
    client, headers, ctx, starts = api
    tid = ctx.chat_history.create_thread(agent="codex", title="Map")["id"]
    ctx.chat_history.append_message(tid, "user", "Remember the last zoom.")
    assert client.post(PREPARE, json={"words": "with Codex and Claude about X"}).status_code == 403
    reply = client.post(PREPARE, headers=headers, json={"thread": tid, "words": "entre Codex y Claude sobre el mapa"})
    assert reply.status_code == 200 and "no-store" in reply.headers["cache-control"]
    plan = reply.json()
    assert plan["topic"] == "el mapa" and "last zoom" in plan["context"]
    assert plan["people"] == [CODEX, {"provider": "claude-code", "model": ""}] and not plan["complete"]
    assert all(set(f) == {"label", "key"} for f in plan["folders"])
    fam = plan["families"]
    for words in ("con Codex y Claude Sonnet sobre el mapa", "with Codex and Claude Sonnet about el mapa",
                  "entre los modelos Codex y Claude Sonnet sobre el mapa", "with the models Codex and Claude Sonnet about el mapa",
                  "gpt-5.6-astra, claude-sonnet: el mapa"):
        parsed = chat_debate.unpack(words, fam)
        assert parsed["complete"] and parsed["topic"] == "el mapa" and parsed["people"] == [CODEX, CLAUDE]
    for words in ("", "sobre el mapa", "Codex y Claude Sonnet", "Codex, Codex: X", "Codex, Claude Sonnet, unknown: X",
                  "sobre las diferencias entre Codex y Claude Sonnet", "about el mapa with Codex and Claude Sonnet",
                  "entre Codex y Claude Sonnet sobre SQLite, pero no lo lances todavía",
                  "Codex, Claude Sonnet: SQLite, don't start yet", "Codex, Claude Sonnet: SQLite, dos rondas",
                  "Codex, Claude Sonnet, Gemini 4 Neon, Gemini 3.8 Flash, free/demo-model: X"):
        assert not chat_debate.unpack(words, fam)["complete"]
    comparison = "las diferencias entre Codex y Claude Sonnet"
    assert chat_debate.unpack("sobre " + comparison, fam)["topic"] == comparison
    for words in ("con Codex y Claude Sonnet sobre este proyecto", "Codex, Claude Sonnet: this chat",
                  "con Codex y Claude Sonnet sobre tu última respuesta", "Codex, Claude Sonnet: the previous reply"):
        plan = chat_debate.unpack(words, fam)
        assert plan["context_needed"] and not plan["complete"]
    assert chat_debate.unpack("Codex", fam)["people"] == [CODEX]
    triple = chat_debate.unpack("with Codex, Claude Sonnet, and Gemini 4 Neon about SQLite", fam)
    assert triple["complete"] and len(triple["people"]) == 3 and triple["topic"] == "SQLite"
    assert chat_debate.unpack("sobre el mapa con Codex y Claude Sonnet", fam)["topic"] == "el mapa"
    for words, topic, slots in (
        ("entre modelos sobre el mapa", "el mapa", 0), ("con modelos", "", 0),
        ("con tres modelos de IA sobre las rutas", "las rutas", 3),
        ("with four models: offline maps", "offline maps", 4),
        ("entre 2 modelos", "", 2), ("sobre modelos de datos", "modelos de datos", 0),
    ):
        plan = chat_debate.unpack(words, fam)
        assert plan["topic"] == topic and plan["slots"] == slots
        assert not plan["people"] and not plan["complete"]
    for words, settings in (
        ("de 2 rondas entre Codex y Claude Sonnet, modera Claude Sonnet sobre SQLite",
         {"mode": "council", "rounds": 2, "moderator": 1}),
        ("for 5 turns with GPT-5.6 Astra and Claude Sonnet about SQLite", {"mode": "open_floor", "turns": 5}),
    ):
        plan = chat_debate.unpack(words, fam)
        assert plan["complete"] and plan["topic"] == "SQLite" and plan["settings"] == settings
    for unknown in ("de 8 rondas entre Codex y Claude Sonnet sobre SQLite",
                    "Codex y Claude Sonnet, modera Ana: SQLite", "Codex y Claude Sonnet, modera Claude: SQLite"):
        assert not chat_debate.unpack(unknown, fam)["complete"]
    assert not chat_debate.unpack("," * 11_999, fam)["complete"]
    next(f for f in fam if f["id"] == "codex")["quota"]["exhausted"] = True
    assert not chat_debate.unpack("Codex, Claude Sonnet: X", fam)["complete"]
    assert not starts


def test_scheduling_and_consent_phrases_never_authorize_an_immediate_debate(api):
    client, _, _, starts = api
    fam = client.get("/api/chat-debates/choices").json()["families"]
    for tail in ("a las 21:00", "esta tarde", "dentro de dos horas", "el martes", "en 15 minutos",
                 "el 25 de enero", "2027-01-03", "el 03/01/2027", "a  las  nueve", "manana",
                 "at 4pm", "at 7", "in two hours", "next week", "every Friday"):
        plan = chat_debate.unpack("Codex, Claude Sonnet: SQLite " + tail, fam)
        assert plan["timing"] and not plan["complete"], tail
    for tail in ("pídeme permiso", "preguntame", "con mi aprobación", "hasta que diga algo",
                 "ask me for permission", "on approval", "hold off", "once I confirm"):
        plan = chat_debate.unpack("Codex, Claude Sonnet: SQLite, " + tail, fam)
        assert not plan["complete"], tail
    assert chat_debate.unpack("Codex, Claude Sonnet: SQLite version 3.5", fam)["complete"]
    assert not starts


def test_a_key_shaped_value_cannot_reach_the_catalogue_or_the_debate(api):
    client, headers, _, starts = api
    value = "sk-" + "x" * 24
    for path, body in [(PREPARE, {"words": value}), (START, {**BODY, "topic": value})]:
        stopped = client.post(path, headers=headers, json=body)
        assert stopped.status_code == 400 and value not in stopped.text
    assert not starts


def test_a_debate_can_be_the_first_action_and_a_retry_uses_the_same_thread(api):
    client, headers, ctx, starts = api
    assert client.post(START, json=BODY).status_code == 403
    made = client.post(START, headers=headers, json=BODY)
    assert made.status_code == 200, made.text
    data = made.json()
    assert data == client.post(START, headers=headers, json=BODY).json()
    assert client.post(START, json=BODY).status_code == 403
    tid = data["origin"]["id"]
    thread = client.get("/api/chat-threads/" + tid).json()
    assert thread["debates"] == [data["id"]] and thread["messages"] == []
    assert thread["title"] == BODY["topic"] and thread["mode"] == "confirm" and len(starts) == 1
    cfg = starts[0]
    assert cfg.isolate_workspace and not cfg.workspace and not cfg.guest_pool
    assert cfg.moderator_id == cfg.participants[0].id and cfg.topic == BODY["topic"]
    assert client.get("/api/work/debate/" + data["id"]).json()["result"].startswith("Usar una copia.")
    # A changed configuration is a new intent. The current thread and the workspace remain independent.
    other = {**BODY, "thread": tid, "folder": "u/demo", "moderator": 1, "rounds": 2}
    again = client.post(START, headers=headers, json=other)
    assert again.status_code == 200 and len(starts) == 2, again.text
    assert starts[1].workspace.endswith("demo-repo") and starts[1].debate_rounds == 2
    assert starts[1].moderator_id == starts[1].participants[1].id
    assert set(chat_work.linked(ctx.store.dir, tid)["debate"]) == {data["id"], again.json()["id"]}


def test_real_worker_finishes_and_the_chat_can_read_its_result_offline(tmp_path, monkeypatch):
    """Keep admission, worker, engine, checkpoints and storage real. Replace only model calls."""
    app = _make_app(tmp_path, monkeypatch, lang="en")
    ctx = app.state.ctx
    done = threading.Event()
    monkeypatch.setattr(quotas, "all_windows", lambda *args: [])
    monkeypatch.setattr(ctx.townhall, "_custom_adapter", DemoAdapter())
    monkeypatch.setattr(ctx.townhall, "_on_finished", lambda *_: done.set())
    client = TestClient(app)
    headers = {"X-Baton-CSRF": ctx.csrf_token}
    response = client.post(START, json=BODY, headers=headers)
    assert response.status_code == 200 and done.wait(15)
    data = response.json()
    tid = data["origin"]["id"]
    record = ctx.townhall.store.get(data["id"])
    assert record.status == "completed" and not record.guest_selection and record.conclusion.conclusion
    assert {t.participant_id for t in record.turns} == {p.id for p in record.participants}
    detail = client.get("/api/work/debate/" + data["id"]).json()
    assert detail["finished"] and detail["result"] == record.conclusion.conclusion
    assert client.get("/api/chat-threads/" + tid).json()["debates"] == [data["id"]]
    assert client.post(START, json=BODY, headers=headers).json() == data
    assert ctx.townhall.active_count() == 0


def test_invalid_or_unavailable_choices_do_not_launch(api, monkeypatch):
    client, headers, ctx, starts = api
    for fields in ({"once": ""}, {"topic": "   "}, {"thread": "gone"}, {"agent": "other"}, {"folder": "unlisted"},
                   {"people": [CLAUDE]}, {"people": [CLAUDE, CLAUDE]}, {"people": [CLAUDE, {**CODEX, "model": "--invalid"}]},
                   {"moderator": 3}, {"rounds": 5}, {"turns": 100}, {"mode": "full"}, {"demo": True}):
        assert client.post(START, headers=headers, json={**BODY, **fields}).status_code in (400, 404, 409, 422)
    tid = ctx.chat_history.create_thread(agent="codex")["id"]
    monkeypatch.setattr(townhall, "managed_thread_objective", lambda *args: "objective")
    assert client.post(START, headers=headers, json={**BODY, "thread": tid}).status_code == 409
    assert client.post(PREPARE, headers=headers, json={"thread": tid, "words": ""}).status_code == 409
    assert not starts


def test_an_update_refuses_the_start_but_does_not_consume_the_receipt(api, monkeypatch):
    client, headers, ctx, starts = api
    with monkeypatch.context() as patch:
        patch.setattr(ctx.townhall, "start_session", Mock(side_effect=UpdateInProgress))
        assert client.post(START, headers=headers, json=BODY).status_code == 503
    assert not ctx.chat_history.list_threads() and not starts
    assert client.post(START, headers=headers, json=BODY).status_code == 200
    assert len(starts) == 1


def test_costs_need_consent_even_when_the_request_names_an_exact_model(api):
    client, headers, _, starts = api
    outside = {"provider": "opencode", "model": "free/demo-model"}
    prompt = {"words": "Codex, free/demo-model: SQLite"}
    plan = client.post(PREPARE, json=prompt, headers=headers).json()
    assert plan["people"] == [CODEX, outside] and not plan["complete"]
    body = {**BODY, "people": plan["people"], "mode": "open_floor", "turns": 8}
    assert client.post(START, headers=headers, json=body).status_code == 409
    assert client.post(START, headers=headers, json={**body, "confirm_cost": "true"}).status_code == 422
    assert not starts
    response = client.post(START, headers=headers, json={**body, "confirm_cost": True})
    assert response.status_code == 200 and len(starts) == 1
    assert starts[0].mode == "open_floor" and starts[0].max_turns == 8
    assert client.post(START, headers=headers, json=body).json() == response.json() and len(starts) == 1


def test_a_debate_keeps_the_helper_and_the_chat_copy_separate_from_its_own_workspace(api):
    client, headers, ctx, starts = api
    aide = aides.save(ctx.settings.data_dir, {"name": "Atlas", "job": "Review only", "icon": "owl", "agent": "codex",
                                             "model": CODEX["model"], "effort": "high", "folder_key": "u/demo", "asks": "each"})
    plan = {"start": "refs/heads/main", "branch": "main", "name": "sample"}
    body = {**BODY, "chat_copy": plan, "chat_folder": "u/demo", "aide": aide}
    for fields in ({"chat_folder": "scratch"}, {"chat_folder": ""}, {"agent": "local"}, {"aide": "gone"}):
        assert client.post(START, headers=headers, json={**body, **fields}).status_code in (400, 409)
    assert not starts
    data = client.post(START, headers=headers, json=body).json()
    tid = data["origin"]["id"]
    thread = client.get("/api/chat-threads/" + tid).json()
    assert thread["aide_id"] == aide and thread["pending_copy"] == plan and not thread["session_id"]
    assert thread["folder_key"] == "u/demo" and starts[0].workspace == ""
    assert not client.get(START + "/choices", params={"thread": tid}).json()["context"]
    ctx.chat_history.append_message(tid, "user", "One message")
    assert "pending_copy" not in client.get("/api/chat-threads/" + tid).json()


def test_retries_in_an_existing_chat_and_a_deleted_origin_do_not_launch_twice(api, monkeypatch):
    client, headers, ctx, starts = api
    tid = ctx.chat_history.create_thread(agent="codex")["id"]
    body = {**BODY, "thread": tid}
    reply = client.post(START, headers=headers, json=body).json()
    changed = {**body, "chat_model": "different", "chat_folder": "scratch"}
    assert client.post(START, headers=headers, json=changed).json() == reply
    monkeypatch.setattr(chat_work, "link", lambda *args: False)
    lost = {**body, "topic": "Second question"}
    for _ in range(2):
        result = client.post(START, json=lost, headers=headers).json()
        assert result["origin"] is None and result["url"] == "/townhall/debate2"
    assert len(starts) == 2


@browser_only
@pytest.mark.parametrize("width", [1440, 390, 320])
def test_choose_in_chat_start_once_and_reopen(debates, chromium, width):  # noqa: F811
    app, ctx, starts = debates
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 844}, service_workers="block")
        faults, posts = [], []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        try:
            page.goto(base + "/chat?agent=codex")
            text = page.locator("[data-text]")
            expect(page.locator("[data-debate-dialog]")).to_have_count(0)
            assert not page.evaluate("performance.getEntriesByType('resource').some(r => r.name.includes('chat-debate'))")
            words = "Crea un debate entre Codex y Claude sobre el mapa"
            text.fill(words)
            text.press("Control+Enter")
            dialog = page.locator("[data-debate-dialog]")
            topic = dialog.locator("#cd-topic")
            expect(topic).to_have_value("el mapa")
            assert not starts
            page.keyboard.press("Escape")
            expect(text).to_have_value(words)
            text.press("Control+Enter")
            model = dialog.locator("[data-cd-model]").nth(1)
            expect(model).to_be_focused()
            model.select_option("claude-sonnet")
            dialog.locator("[data-cd-advanced] summary").press("Enter")
            dialog.locator("[name=mode]").select_option("open_floor")
            dialog.locator("[name=turns]").fill("")
            dialog.locator("[name=mode]").select_option("council")
            assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth && d.getBoundingClientRect().right <= innerWidth")
            dialog.locator("[data-cd-start]").press("Enter")
            card = page.locator(".cd-card")
            expect(card).to_contain_text("Usar una copia.")
            assert starts[0].mode == "council" and starts[0].max_turns == 6
            expect(card.locator("img")).to_have_count(0)
            expect(card.locator(".agent-logo")).to_have_count(2)
            expect(card.locator('[data-agent="codex"]')).to_have_css("mask-image", re.compile("openai.svg"))
            expect(text).to_have_value("")
            assert "/chat?agent=codex&thread=" in page.url
            expect(card.locator('a[href="/townhall/debate1"]')).to_be_visible()
            card.locator("button", has_text="Ver resumen").click()
            expect(page.locator(".wk-one")).to_contain_text("Usar una copia.")
            page.reload()
            expect(card).to_contain_text("el mapa")
            expect(page.locator("[data-empty]")).to_be_hidden()
            expect(page.locator("[data-debate-dialog]")).to_have_count(0)
            text.fill("/debate de 2 rondas entre Codex y Claude Sonnet, modera Claude Sonnet sobre ¿Se entiende el menú?")
            text.press("Control+Enter")
            expect(card).to_contain_text("¿Se entiende el menú?")
            assert len(starts) == 2 and not any("/api/agents" in url for url in posts)
            assert starts[-1].debate_rounds == 2 and starts[-1].moderator_id == starts[-1].participants[1].id
            expect(page.locator(".cd-older")).to_be_visible()
            page.locator(".cd-older summary").press("Enter")
            expect(page.locator(".cd-older a")).to_have_text("el mapa")
            card.locator("a").click()
            expect(page.locator(".th-result")).to_contain_text("Usar una copia.")
            expect(page.locator(".th-roster small")).to_be_visible()
            assert page.locator(".th-roster strong").evaluate_all(
                "names => names.every(n => n.clientHeight < 2 * parseFloat(getComputedStyle(n).lineHeight))")
            downloads = page.locator(".th-download button")
            downloads.press("Enter")
            expect(page.locator('a[href="/townhall/debate2.md"]')).to_be_visible()
            page.keyboard.press("Escape")
            expect(downloads).to_be_focused()
            expect(page.locator("#th-export")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            page.locator("[data-chat-origin]").click()
            expect(card).to_contain_text("¿Se entiende el menú?")
            assert not faults
        finally:
            page.close()


@browser_only
def test_local_chat_can_start_a_debate_and_read_it_without_a_loaded_model(debates, chromium):  # noqa: F811
    app, ctx, starts = debates
    ctx.models.overview = lambda lang: {"models": [{"id": "local-demo", "status": "running", "name": "Local", "family_key": "local"}],
                                       "groups": [], "config": {"path": ""}}
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
        faults, posts = [], []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        try:
            page.goto(base + "/chat?agent=local")
            text = page.locator("[data-text]")
            text.fill("Start a debate with Codex and Claude Sonnet about navigation")
            text.press("Control+Enter")
            expect(page.locator(".cd-answer")).to_contain_text("Usar una copia.")
            assert "/chat?agent=local&thread=" in page.url
            assert len(starts) == 1 and not any("/api/chat/" in url for url in posts)
            ctx.models.overview = lambda lang: {"models": [], "groups": [], "config": {"path": ""}}
            page.reload()
            expect(page.locator("[data-saved-thread]")).to_be_visible()
            expect(page.locator(".cd-subject")).to_have_text("navigation")
            expect(page.locator(".cd-answer")).to_contain_text("Usar una copia.")
            expect(text).to_have_count(0)
            assert not faults and len(starts) == 1
        finally:
            page.close()


@browser_only
def test_debate_command_explicit_review_context_cost_and_scrubbing(debates, chromium):  # noqa: F811
    app, ctx, starts = debates
    tid = ctx.chat_history.create_thread(agent="codex", title="Atlas", folder_key="u/demo")["id"]
    ctx.chat_history.append_message(tid, "user", "Remember my zoom.")
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
        try:
            page.goto(f"{base}/chat?agent=codex&thread={tid}")
            text = page.locator("[data-text]")
            text.fill("/debate")
            expect(page.locator(".composer-menu [role=option]").first).to_contain_text("/debate")
            text.press("Enter")
            dialog = page.locator("[data-debate-dialog]")
            topic = dialog.locator("#cd-topic")
            expect(topic).to_be_focused()
            expect(topic).to_have_value("")
            expect(dialog.locator("#cd-folder")).to_have_value("")
            dialog.locator("[data-cd-context]").click()
            expect(topic).to_have_value(re.compile("Remember my zoom"))
            page.keyboard.press("Escape")
            text.fill("Quiero que debatan Codex y Claude Sonnet sobre el mapa a las 21:00")
            text.press("Control+Enter")
            expect(dialog.locator("[data-cd-timing]")).to_be_visible()
            expect(dialog.locator("[data-cd-start]")).to_contain_text("Iniciar ahora")
            expect(topic).to_be_focused()
            assert not starts
            page.keyboard.press("Escape")
            text.fill("Inicia un debate entre los modelos Codex y Claude Sonnet sobre SQLite, pídeme permiso")
            text.press("Control+Enter")
            expect(topic).to_be_focused()
            topic.press("Enter")
            expect(dialog).to_be_visible()
            assert not starts
            page.keyboard.press("Escape")
            text.fill("Quiero un debate entre tres modelos sobre recuperar una ruta")
            text.press("Control+Enter")
            expect(topic).to_have_value("recuperar una ruta")
            expect(dialog.locator("[data-cd-timing]")).to_be_hidden()
            expect(dialog.locator("[data-cd-start]")).to_contain_text("Iniciar debate")
            expect(dialog.locator("[data-cd-model]")).to_have_count(3)
            expect(dialog.locator("[data-cd-model]").first).to_be_focused()
            page.keyboard.press("Escape")
            text.fill("¿Puedes crear un debate entre Codex y Claude Sonnet sobre SQLite?")
            text.press("Control+Enter")
            expect(topic).to_have_value("SQLite")
            expect(dialog.locator("[data-cd-start]")).to_be_enabled()
            assert not starts
            page.keyboard.press("Escape")
            text.fill("Prepara un debate con Codex y Claude Sonnet sobre SQLite")
            text.press("Control+Enter")
            expect(topic).to_have_value("SQLite")
            expect(dialog.locator("[data-cd-start]")).to_be_enabled()
            assert not starts
            choices = dialog.locator("[data-cd-model]")
            choices.last.select_option(CODEX["model"])
            expect(dialog.locator("[data-cd-duplicate]")).to_be_visible()
            choices.last.select_option("free/demo-model")
            expect(dialog.locator("[data-cd-start]")).to_be_disabled()
            dialog.locator("[name=pay]").check()
            expect(dialog.locator("[data-cd-start]")).to_be_enabled()
            topic.fill("SQLite " + "sk-" + "x" * 24)
            expect(dialog.locator("[data-cd-key]")).to_be_visible()
            expect(dialog.locator("[data-cd-start]")).to_be_disabled()
            dialog.locator("[data-cd-scrub]").click()
            assert "x" * 24 not in topic.input_value()
            choices.last.select_option(CLAUDE["model"])
            dialog.locator("[data-cd-add]").click()
            choices.last.select_option("gemini-4-neon")
            dialog.locator("[data-cd-advanced] summary").click()
            dialog.locator("[name=moderator]").select_option("2")
            dialog.locator("[data-cd-remove]").first.click()
            expect(dialog.locator("[name=moderator]")).to_have_value("1")
            dialog.locator("[name=mode]").select_option("open_floor")
            dialog.locator("[name=turns]").fill("9")
            dialog.locator("[data-cd-start]").click()
            expect(dialog).to_be_hidden()
            expect(page.locator(".cd-answer")).to_be_visible()
            assert len(starts) == 1 and starts[0].max_turns == 9
            assert starts[0].moderator_id == starts[0].participants[1].id
            assert "Remember" not in starts[0].topic and "x" * 24 not in starts[0].topic and not starts[0].workspace
            assert ctx.chat_history.get_thread(tid)["messages"][-1]["content"] == "Remember my zoom."
        finally:
            page.close()


@browser_only
def test_first_debate_does_not_skip_the_copy_after_a_reload(debates, chromium):  # noqa: F811
    app, _, starts = debates
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, service_workers="block")
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        try:
            page.goto(base + "/chat?agent=codex&folder=u/demo")
            page.wait_for_function("window.HuoCopy")
            page.evaluate("window.HuoCopy.from('u/demo', {ref: 'main', name: 'main'}, 'tester')")
            quick = page.locator("[data-debate-quick]")
            quick.press("Enter")
            question = page.locator("#cd-topic")
            expect(question).to_be_focused()
            page.keyboard.press("Escape")
            assert not posts and not starts
            text = page.locator("[data-text]")
            text.fill("/debate Codex, Claude Sonnet: Which route?")
            text.press("Control+Enter")
            expect(page.locator(".cd-answer")).to_be_visible()
            assert not starts[0].workspace
            page.reload()
            expect(page.locator(".cd-card")).to_be_visible()
            expect(page.locator("[data-copy-name]")).to_be_visible()
            expect(page.locator("[data-copy-name]")).to_have_value("tester")
            page.evaluate("""() => {window.HuoCopy.ready = async () => {
                window.called = window.HuoCopy.pending(); return false;
            };}""")
            text.fill("First normal message")
            text.press("Control+Enter")
            page.wait_for_function("window.called")
            assert page.evaluate("window.called") == {"start": "main", "branch": "main", "name": "tester"}
            expect(text).to_have_value("First normal message")
            assert not any("/api/agents" in url or "/api/workbench/copies" in url for url in posts)
        finally:
            page.close()


@browser_only
def test_lost_reply_and_live_card_without_stealing_focus(debates, chromium):  # noqa: F811
    app, _, starts = debates
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 390, "height": 844}, service_workers="block")
        page.clock.install()
        faults, receipts, reads = [], [], []
        page.on("pageerror", lambda e: faults.append(str(e)))

        def lose_first(route):
            receipts.append(route.request.post_data_json["once"])
            if len(receipts) == 1:
                assert route.fetch().ok
                route.abort()
            else:
                route.continue_()

        def running(route):
            reads.append(route.request.url)
            data = route.fetch().json()
            if len(reads) == 1:
                data.update(status="running", finished=False, turns=3, result="")
            else:
                data.update(result="A complete answer. " * 70)
            route.fulfill(json=data)

        page.route("**/api/chat-debates", lose_first)
        page.route("**/api/work/debate/debate1", running)
        try:
            page.goto(base + "/chat?agent=codex")
            text = page.locator("[data-text]")
            words = "Inicia un debate entre Codex y Claude Sonnet sobre SQLite"
            text.fill(words)
            text.press("Control+Enter")
            expect(page.locator("[data-cd-error]")).to_contain_text("confirmación")
            expect(text).to_have_value(words)
            page.locator("[data-cd-start]").click()
            card = page.locator(".cd-card")
            expect(card).to_have_attribute("data-state", "running")
            expect(card.locator(".cd-stat")).to_contain_text("3 turnos")
            assert len(receipts) == 2 and receipts[0] == receipts[1] and len(starts) == 1
            text.fill("Continue working")
            page.clock.fast_forward(4100)
            expect(card).to_have_attribute("data-state", "completed")
            expect(text).to_be_focused()
            expect(text).to_have_value("Continue working")
            expect(card.locator(".cd-answer.is-folded")).to_be_visible()
            card.locator(".cd-result button").press("Enter")
            expect(card.locator(".cd-answer.is-folded")).to_have_count(0)
            page.clock.fast_forward(12_000)
            assert len(reads) == 2
            page.locator("[data-log]").evaluate("""log => {
                const message = document.createElement('article'); message.className = 'msg msg-user'; log.append(message);
            }""")
            expect(card.locator(".cd-answer")).to_be_hidden()
            expect(card.locator("summary")).to_contain_text("SQLite")
            assert not faults
        finally:
            page.close()


@browser_only
@pytest.mark.parametrize("width,reading", [(390, False), (1440, False), (390, True)])
def test_a_long_chat_follows_the_conclusion_unless_he_scrolled_up(debates, chromium, width, reading):  # noqa: F811
    app, ctx, _ = debates
    tid = ctx.chat_history.create_thread(agent="codex", title="Map options")["id"]
    for i in range(6):
        ctx.chat_history.append_message(tid, "user", f"Map question {i}")
        ctx.chat_history.append_message(tid, "assistant", "Save the last view and zoom. " * 16)
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 844}, service_workers="block")
        page.clock.install()
        reads = []

        def finish(route):
            reads.append(route.request.url)
            data = route.fetch().json()
            if len(reads) == 1:
                data.update(status="running", finished=False, turns=1, result="")
            else:
                data.update(result="Preserve the previous zoom on desktop and the initial view on mobile. " * 14)
            route.fulfill(json=data)

        page.route("**/api/work/debate/debate1", finish)
        try:
            page.goto(f"{base}/chat?agent=codex&thread={tid}")
            text = page.locator("[data-text]")
            first = page.locator(".msg-user").first
            expect(page.locator(".msg-user")).to_have_count(6)
            text.fill("/debate Codex, Claude Sonnet: Should we save the map zoom?")
            text.press("Control+Enter")
            card = page.locator(".cd-card")
            expect(card).to_have_attribute("data-state", "running")
            expect(card).to_be_in_viewport(ratio=0.95)
            text.fill("Continue working")
            if reading:
                page.locator("[data-chat-scroll]").evaluate("s => s.scrollTop = 0")
                expect(first).to_be_in_viewport()
            page.clock.fast_forward(6000)
            expect(card).to_have_attribute("data-state", "completed")
            expect(text).to_be_focused()
            expect(text).to_have_value("Continue working")
            if reading:
                expect(first).to_be_in_viewport()
                expect(card).not_to_be_in_viewport()
            else:
                expect(card.locator(".cd-answer")).to_be_in_viewport(ratio=0.95)
                page.reload()
                expect(card.locator(".cd-answer")).to_be_in_viewport(ratio=0.95)
        finally:
            page.close()


@browser_only
def test_questions_stay_messages_and_attachments_remain_private(debates, chromium):  # noqa: F811
    app, _, starts = debates
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(service_workers="block")
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        page.route("**/api/agents", lambda r: r.fulfill(status=409, json={"detail": "Fake chat request"}))
        try:
            page.goto(base + "/chat?agent=codex")
            text = page.locator("[data-text]")
            text.fill("¿Cómo puedo iniciar un debate entre Codex y Claude Sonnet?")
            text.press("Control+Enter")
            expect(page.locator("[data-log]")).to_contain_text("Fake chat request")
            assert not starts and not any(START in url for url in posts)
            text.fill("Prepara un debate con Codex y Claude Sonnet sobre el mapa")
            text.press("Control+Enter")
            with page.expect_request("**/api/agents"):
                page.locator("[data-cd-plain]").click()
            assert not starts
            page.evaluate("window.HuoAttach.setDocs([{name: 'notes.txt', text: 'My private notes'}])")
            text.fill("/debate Codex, Claude Sonnet: SQLite")
            text.press("Control+Enter")
            expect(page.locator("[data-cd-error]")).to_contain_text("adjuntos")
            assert not starts
            page.locator("[data-cd-start]").click()
            expect(page.locator(".cd-answer")).to_be_visible()
            assert starts[0].topic == "SQLite"
            expect(page.locator("[data-attach-bar]")).to_contain_text("notes.txt")
        finally:
            page.close()


@browser_only
def test_suggest_preserves_explicit_choices_and_only_uses_recent_quota(debates, chromium):  # noqa: F811
    app, _, starts = debates
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(service_workers="block")

        def remaining(route):
            choices = route.fetch().json()
            for group in choices["families"]:
                group["quota"].update(stale=group["id"] == "gemini", min_left=95 if group["id"] == "gemini" else 60)
            route.fulfill(json=choices)

        page.route("**/api/chat-debates/prepare", remaining)
        try:
            page.goto(base + "/chat?agent=codex")
            text = page.locator("[data-text]")
            text.fill("Pon a debatir a Codex y Claude sobre este proyecto")
            text.press("Control+Enter")
            expect(page.locator("[data-cd-reference]")).to_be_visible()
            expect(page.locator("#cd-topic")).to_be_focused()
            models = page.locator("[data-cd-model]")
            expect(models.first).to_have_value(CODEX["model"])
            expect(models.last).to_have_value("")
            page.locator("[data-cd-add]").press("Enter")
            page.locator("[data-cd-suggest]").press("Enter")
            expect(models.first).to_have_value(CODEX["model"])
            expect(models.nth(1)).to_have_value(re.compile("^claude-"))
            expect(models.last).to_have_value(re.compile("^opencode-go/"))
            expect(page.locator("[data-cd-suggest]")).to_be_hidden()
            assert not starts
            page.keyboard.press("Escape")
            expect(text).to_be_focused()
        finally:
            page.close()


@browser_only
@pytest.mark.parametrize("route", ["agent", "thread"])
def test_resuming_a_live_chat_keeps_the_debate_and_its_folded_state(env, chromium, route):  # noqa: F811
    app = env["app"]
    ctx = app.state.ctx
    chat = _start(env)
    tid = chat["thread_id"]
    assert _say(env, chat["id"], "Map options")
    end = Conclusion("codex", "Codex", "Summary", "Save the last view.")
    ctx.townhall.store.save(SessionRecord("route", "Routing", "council", "completed", "", "en", [], 100,
                                          finished_at=120, conclusion=end))
    assert chat_work.link(ctx.store.dir, tid, chat_work.DEBATE, "route")
    # Ordinary liveness checks do not read linked work.
    info = "/api/agents/" + chat["id"]
    assert "debates" not in env["client"].get(info).json()
    assert env["client"].get(info + "?resume=1").json()["debates"] == ["route"]
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(service_workers="block")
        try:
            url = base + "/chat?agent=opencode"
            page.goto(url + "&thread=" + tid)
            card = page.locator(".cd-card")
            expect(card.locator(".cd-answer")).to_be_visible()
            assert page.evaluate("JSON.parse(localStorage.getItem('baton-agents-chat')).thread_id") == tid
            card.locator("summary").press("Enter")
            expect(card.locator("summary")).to_contain_text("Routing")
            if route == "agent":
                page.goto(url)
            else:
                page.reload()
            expect(page.locator(".msg-user").first).to_contain_text("Map options")
            expect(card).to_be_visible()
            expect(card.locator("summary")).to_contain_text("Routing")
            expect(card.locator(".cd-answer")).to_be_hidden()
            card.locator("summary").press("Enter")
            expect(card.locator(".cd-answer")).to_have_text("Save the last view.")
            if route == "agent":
                expect(card.locator("summary")).to_contain_text("Debate")
                # A transient failure must leave the id in place for the next visit.
                page.route("**/api/agents/*?resume=1", lambda one: one.fulfill(status=503, json={}), times=1)
                with page.expect_console_message(predicate=lambda msg: "Rejoining the chat" in msg.text):
                    page.goto(url)
                assert page.evaluate("JSON.parse(localStorage.getItem('baton-agents-chat')).thread_id") == tid
                page.goto(url)
                expect(page.locator(".msg-user").first).to_contain_text("Map options")
                expect(card.locator(".cd-answer")).to_be_visible()
                page.locator("[data-text]").fill("Back to the map")
                page.locator("[data-text]").press("Control+Enter")
                expect(page.locator(".msg-user").last).to_contain_text("Back to the map")
                expect(card.locator("summary")).to_contain_text("Routing")
                expect(card.locator(".cd-answer")).to_be_hidden()
        finally:
            page.close()


@browser_only
def test_debate_actions_fit_beside_the_list_and_above_a_phone_keyboard(debates, chromium):  # noqa: F811
    app, _, _ = debates
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 320, "height": 570}, service_workers="block")
        page.add_init_script("""localStorage.setItem("baton-type", JSON.stringify({ui:"xl"}));
                                localStorage.setItem("huo-side-width", "460");""")
        try:
            page.goto(base + "/chat?agent=codex")
            text = page.locator("[data-text]")
            text.fill("Prepara un debate con Codex y Claude Sonnet sobre SQLite")
            text.press("Control+Enter")
            start = page.locator("[data-cd-start]")
            expect(start).to_be_enabled()
            page.evaluate("document.fonts.ready")
            assert start.evaluate("el => el.offsetTop === document.querySelector('[data-cd-plain]').offsetTop")
            # With a keyboard open the whole sheet can scroll, leaving the full question in view.
            page.set_viewport_size({"width": 320, "height": 285})
            topic = page.locator("#cd-topic")
            topic.focus()
            expect(topic).to_be_in_viewport(ratio=1)
            page.locator("[data-cd-plain]").focus()
            page.keyboard.press("Tab")
            expect(start).to_be_focused()
            expect(start).to_be_in_viewport(ratio=1)
            page.keyboard.press("Enter")
            page.set_viewport_size({"width": 320, "height": 700})
            page.locator(".cd-card a").click()
            expect(page.locator(".th-result")).to_be_visible()
            page.evaluate("document.fonts.ready")
            for width in (320, 390, 960, 1440):
                page.set_viewport_size({"width": width, "height": 700})
                expect(page.locator("[data-chat-origin]")).to_have_accessible_name("Volver al chat")
                controls = page.locator(".th-head-actions > a, .th-download button")
                assert controls.evaluate_all("""buttons => {
                    const boxes = buttons.map(b => b.getBoundingClientRect());
                    return boxes.length === 3 && boxes.every((r, i) =>
                        r.left >= 0 && r.right <= innerWidth && r.width >= 28 &&
                        (!i || r.left >= boxes[i-1].right) &&
                        Math.abs(r.top + r.height / 2 - boxes[0].top - boxes[0].height / 2) < 1);
                }"""), width
                assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), width
        finally:
            page.close()


@browser_only
def test_download_menu_works_while_the_transcript_script_is_pending(debates, chromium):  # noqa: F811
    app, ctx, _ = debates
    client = TestClient(app)
    headers = {"X-Baton-CSRF": ctx.csrf_token}
    response = client.post(START, headers=headers, json=BODY)
    assert response.status_code == 200
    browser, expect = chromium
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 320, "height": 700}, service_workers="block")
        pending = []
        page.route("**/static/debate.js*", lambda route: pending.append(route))
        try:
            with page.expect_request("**/static/debate.js*"):
                page.goto(base + response.json()["url"], wait_until="commit")
            menu = page.locator(".th-download button")
            file = page.locator('.th-download a[href$=".md"]')
            menu.press("Enter")
            expect(file).to_be_visible()
            assert pending and page.locator("#th-export").evaluate(
                "el => { const r = el.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; }"
            )
            page.keyboard.press("Tab")
            expect(file).to_be_focused()
            page.keyboard.press("Escape")
            expect(file).to_be_hidden()
            expect(menu).to_be_focused()
            pending.pop().continue_()
            page.wait_for_load_state("domcontentloaded")
            menu.press("Enter")
            expect(file).to_be_visible()
            page.locator("#th-result summary").first.click()
            expect(file).to_be_hidden()
        finally:
            page.close()
