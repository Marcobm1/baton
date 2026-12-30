"""HF-35. Exercise the signed-in pilot without a course, runner, model or persistent progress."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, web
from hf22_server import rehearsal
import hf35_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/learning"
NOTES = {"lists": "", "copies": "", "mean": "", "median": ""}
READINGS = [
    {"id": "p1", "title": "Python", "text": "Lists", "done": False, "note": ""},
    {"id": "p2", "title": "Data", "text": "Median", "done": True, "note": ""},
]
INITIAL = {"revision": 0, "current": "lists", "seen": [], "passed": [], "review": ["mean"],
           "notes": NOTES, "python": "new", "readings": READINGS}
READ = {"action": "read"}
MARK = {"action": "mark", "revision": 0, "lesson": "copies"}
ANSWER = {"action": "answer", "revision": 0, "lesson": "lists", "choice": 1}
NOTE = {"action": "note", "revision": 0, "lesson": "mean", "note": "Try again"}
CHECK = {"action": "check", "revision": 0, "code": "return items + [item]"}
ADD = {"action": "add", "revision": 0, "title": "Examples", "text": "A list"}
READING = {"action": "reading", "revision": 0, "id": "p1", "done": True, "note": "Read"}
WRITES = (MARK, ANSWER, NOTE, CHECK, ADD, READING)
MARKED = INITIAL | {"revision": 1, "current": "copies", "seen": ["copies"]}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The rehearsal reached a host service, model, runner or persistent store")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    monkeypatch.setattr(agent_chat.AgentChats, "create", forbidden)
    app, preview = rehearsal(tmp_path, learning=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    assert not ctx.settings.learning_dir
    for target, methods in (
        (ctx.learning, ("get",)),
        (ctx.learn_runner, ("run", "run_program", "start_build")),
        (ctx.learn_corrector, ("submit", "start")),
        (ctx.learn_helper, ("ask",)),
        (ctx.learn_log, ("explain", "ask", "get", "all")),
        (ctx.learn_code, ("keep", "tried")),
        (ctx.store, ("get", "save", "save_many", "save_in_transaction")),
    ):
        for method in methods:
            monkeypatch.setattr(target, method, forbidden)
    # Entering TestClient itself would start background workers.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview


@pytest.fixture
def call(site):
    client, headers, _ = site

    def send(body=READ, status=200):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == status, (body, response.text)
        return response.json()

    return send


def test_opt_in_and_isolation(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call(MARK) == MARKED
    app, preview = rehearsal(tmp_path, automations=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        signed = signed_in(client, preview, bundle)
        assert "huo-learning" not in client.get("/pilot/").text
        assert client.get(API, headers=signed).status_code == 404
        assert client.post(API, headers=signed, json=MARK).status_code == 405
    app, preview = rehearsal(tmp_path, learning=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
    assert call() == MARKED


def test_session_pins_origin_and_csrf_on_reads_and_writes(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-learning" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, MARK):
        for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
            without = {k: v for k, v in headers.items() if k != key}
            for bad in (without, {**headers, key: "wrong"}, [*headers.items(), (key, headers[key])]):
                assert client.post(API, headers=bad, json=body).status_code == status
        for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                    {**headers, "Sec-Fetch-Site": "same-site"}, {**headers, "Sec-Fetch-Site": "cross-site"},
                    [*headers.items(), ("Host", "127.0.0.1"), ("Host", "127.0.0.1")],
                    [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
            assert client.post(API, headers=bad, json=body).status_code == 403
        assert client.post(API, headers={**headers, "Host": "other.test"}, json=body).status_code == 400
        assert client.post(API, headers={**headers, "Authorization": "Bearer invalid"}, json=body).status_code == 401
    guard.reset_mock()
    for body, expected in ((READ, INITIAL), (MARK, MARKED)):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 2
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert "huo-learning" not in client.get("/pilot/").text
    for body in (READ, MARK):
        assert client.post(API, headers=headers, json=body).status_code == 401
    login(client, ctx)
    preview.rollback()
    assert client.post(API, headers=headers, json=READ).status_code == 409


@pytest.mark.parametrize("event,status", [("rollback", 409), ("logout", 401)])
def test_access_lost_while_parsing_cannot_commit(event, status, site, call, bundle, monkeypatch):  # noqa: F811
    client, _, preview = site
    parse = fixture._body

    async def lose_access(request):
        body = await parse(request)
        if event == "rollback":
            preview.rollback()
        else:
            patch.setattr(client.app.state.ctx, "read_session", lambda _: None)
        return body

    with monkeypatch.context() as patch:
        patch.setattr(fixture, "_body", lose_access)
        call(MARK, status)
    assert preview.activate(*bundle)
    assert call() == INITIAL


def test_only_the_exact_pilot_post_is_available(site, call):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/p1", "/pilot/api/automations", "/pilot/api/tasks",
                 "/learn/readings", "/learn/session/answer", "/learn/session/start", "/tasks/new"):
        assert client.post(path, headers=headers, json=MARK).status_code == 405
    assert client.post(API + "?id=p1", headers=headers, json=MARK).status_code == 422
    assert call() == INITIAL


def test_unique_json_fields_and_byte_limit(site, call):
    client, headers, _ = site
    assert client.post(API, content=json.dumps(READ), headers=headers).status_code == 415
    signed = {**headers, "Content-Type": "application/json; charset=utf-8"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, json.dumps(READ) * 2,
                '{"action":"read",' + json.dumps(MARK)[1:], '{"revision":1,' + json.dumps(MARK)[1:],
                '{"choic\\u0065":2,' + json.dumps(ANSWER)[1:], json.dumps(ANSWER).replace('"choice": 1', '"choice": NaN')):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    raw = json.dumps(NOTE | {"note": "é"}, ensure_ascii=False).encode().ljust(32768)
    assert client.post(API, content=raw + b" ", headers=signed).status_code == 413
    assert call() == INITIAL
    assert client.post(API, content=raw, headers=signed).json() == INITIAL | {
        "revision": 1, "notes": NOTES | {"mean": "é"},
    }


def test_exact_fields_types_and_ids(call):
    for body in (READ, *WRITES):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("revision", "lesson", "title", "id", "url", "passed"):
            if key not in body:
                call(body | {key: "extra"}, 400)
    for bad in (None, {}, [], 1, "", "Read", "execute", "delete"):
        call({"action": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(MARK | {"revision": bad}, 400)
    for bad in (None, [], {}, True, 1, "Lists", "lists\n", "other", "__proto__"):
        call(MARK | {"lesson": bad}, 400)
    for bad in (None, [], {}, True, False, 1.0, "1", -1, 3):
        call(ANSWER | {"choice": bad}, 400)
    for bad in (None, [], {}, 0, 1, "true"):
        call(READING | {"done": bad}, 400)
    for bad in (None, [], {}, 1, True, "", "p0", "p01", "p1\n", "p1١", "p1000", "P1", "../p1"):
        call(READING | {"id": bad}, 400)
    for missing in ("p3", "p999"):
        call(READING | {"id": missing}, 404)
    assert call() == INITIAL


def test_stale_and_future_writes_are_atomic(call):
    assert call(MARK) == MARKED
    for body in WRITES:
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    assert call() == MARKED


def test_text_limits_controls_and_lone_surrogates(site, call):
    client, headers, _ = site
    signed = {**headers, "Content-Type": "application/json"}
    for body, key, limit in ((ADD, "title", 100), (ADD, "text", 2000), (NOTE, "note", 800),
                             (READING, "note", 800), (CHECK, "code", 600)):
        for bad in (None, {}, [], True, 1, "\U00010400" * (limit + 1)):
            call(body | {key: bad}, 400)
        if key != "note":
            call(body | {key: ""}, 400)
        for code in (*range(32), 127, 0xd800, 0xdfff):
            if key != "title" and code in (9, 10, 13):
                continue
            raw = json.dumps(body | {key: "a" + chr(code) + "b"})
            assert client.post(API, headers=signed, content=raw).status_code == 400
    for key in ("title", "text"):
        for bad in (" ", " x", "x ", "\ufeffa", "a\u00a0", "\u2028a", "a\u3000", "\tx", "x\r\n"):
            call(ADD | {key: bad}, 400)
    assert call() == INITIAL


def test_unicode_code_points_and_verbatim_notes(site, call):
    client, headers, _ = site
    signed = {**headers, "Content-Type": "application/json"}
    title, text = "\U00010400" * 100, "\U00010400" * 2000
    # Surrogate pairs escaped on the wire count as one code point after decoding.
    raw = json.dumps(ADD | {"title": title, "text": text})
    third = {"id": "p3", "title": title, "text": text, "note": "", "done": False}
    expected = INITIAL | {"revision": 1, "readings": [*READINGS, third]}
    assert client.post(API, headers=signed, content=raw).json() == expected
    note = "\t\r\n" + "\U00010400" * 795 + " \ufeff"
    expected = expected | {"revision": 2, "notes": NOTES | {"mean": note}}
    assert call(NOTE | {"revision": 1, "note": note}) == expected
    updated = third | {"note": note, "done": True}
    expected = expected | {"revision": 3, "readings": [*READINGS, updated]}
    assert call(READING | {"revision": 2, "id": "p3", "note": note}) == expected
    expected = expected | {"revision": 4, "notes": NOTES}
    assert call(NOTE | {"revision": 3, "note": ""}) == expected
    expected = expected | {"revision": 5, "readings": [*READINGS, third]}
    assert call(READING | {"revision": 4, "id": "p3", "note": "", "done": False}) == expected
    fourth = {"id": "p4", "title": "\u0085", "text": "a\r\n\tb", "note": "", "done": False}
    assert call(ADD | {"revision": 5, "title": fourth["title"], "text": fourth["text"]}) == expected | {
        "revision": 6, "readings": [*READINGS, third, fourth],
    }


def test_marks_keep_first_seen_order_and_always_select(call):
    assert call(MARK) == MARKED
    expected = MARKED | {"revision": 2, "current": "mean", "seen": ["copies", "mean"]}
    assert call(MARK | {"revision": 1, "lesson": "mean"}) == expected
    assert call(MARK | {"revision": 2}) == expected | {"revision": 3, "current": "copies"}
    assert call(MARK | {"revision": 3}) == expected | {"revision": 4, "current": "copies"}


def test_answers_keep_passes_and_requeue_mistakes_in_order(call):
    steps = [
        ("median", 0, [], ["mean", "median"]),
        ("median", 2, [], ["mean", "median"]),
        ("lists", 2, [], ["mean", "median", "lists"]),
        ("mean", 0, ["mean"], ["median", "lists"]),
        ("copies", 2, ["mean", "copies"], ["median", "lists"]),
        ("mean", 1, ["mean", "copies"], ["median", "lists", "mean"]),
        ("lists", 1, ["mean", "copies", "lists"], ["median", "mean"]),
        ("mean", 0, ["mean", "copies", "lists"], ["median"]),
        ("median", 1, ["mean", "copies", "lists", "median"], []),
    ]
    for revision, (lesson, choice, passed, review) in enumerate(steps):
        expected = INITIAL | {"revision": revision + 1, "passed": passed, "review": review}
        assert call(ANSWER | {"revision": revision, "lesson": lesson, "choice": choice}) == expected
    assert call() == expected


@pytest.mark.parametrize("solution", [CHECK["code"], "return items+[item]", "\r\n return\titems + [ item ]\t\n\r"])
def test_check_compares_only_the_body_and_never_loses_a_pass(call, solution):
    wrong = ["returnitems+[item]", "re turn it ems+[item]", " ", "\r\n", "raise AssertionError()", "items.append(item)", "return items + [item] # extra",
             "return items +\n[item]", "return items\r+ [item]", "return\u00a0items + [item]",
             "def copy(items, item):\n    return items + [item]", "\U00010400" * 600]
    for revision, code in enumerate(wrong):
        assert call(CHECK | {"revision": revision, "code": code}) == INITIAL | {
            "revision": revision + 1, "python": "retry",
        }
    passed = INITIAL | {"revision": len(wrong) + 1, "python": "passed"}
    assert call(CHECK | {"revision": len(wrong), "code": solution}) == passed
    assert call(CHECK | {"revision": len(wrong) + 1, "code": "x"}) == passed | {"revision": len(wrong) + 2}
    assert call() == passed | {"revision": len(wrong) + 2}


def test_capacity_counts_seeds_and_allows_existing_reading_updates(call):
    readings = READINGS.copy()
    for revision in range(18):
        readings.append({"id": f"p{revision + 3}", "title": "Examples", "text": "A list", "done": False, "note": ""})
        assert call(ADD | {"revision": revision}) == INITIAL | {"revision": revision + 1, "readings": readings}
    call(ADD | {"revision": 18}, 422)
    assert call() == INITIAL | {"revision": 18, "readings": readings}
    readings[1] = readings[1] | {"done": False, "note": "Read"}
    assert call(READING | {"revision": 18, "id": "p2", "done": False}) == INITIAL | {
        "revision": 19, "readings": readings,
    }


def test_two_tabs_can_spend_a_revision_only_once(site, call):
    client, headers, _ = site
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (MARK, NOTE)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert winner in (MARKED, INITIAL | {"revision": 1, "notes": NOTES | {"mean": "Try again"}})
    assert call() == winner
