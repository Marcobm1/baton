"""The isolated prototype may only read a synthetic Huo profile over loopback."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection
from itertools import pairwise
import json
from urllib.parse import urlsplit

from hf04_server import pilot_server
from hf16_fixture import LiveReplay


def _get(base, path, *, method="GET", headers=None):
    origin = urlsplit(base)
    assert origin.hostname == "127.0.0.1"
    with closing(HTTPConnection(origin.hostname, origin.port, timeout=10)) as client:
        client.request(method, path, headers=headers or {})
        response = client.getresponse()
        return response.status, response.read()


def test_only_read_saved_chats(tmp_path):
    with pilot_server(tmp_path) as base:
        status, body = _get(base, "/api/chat-threads")
        assert status == 200
        records = json.loads(body)["threads"]
        assert [row["id"] for row in records] == ["pilot-a", "pilot-b", "pilot-empty"]
        for row, n in zip(records, (1248, 2, 0), strict=True):
            status, body = _get(base, "/api/chat-threads/" + row["id"])
            detail = json.loads(body)
            assert status == 200 and detail["id"] == row["id"]
            assert row["msg_count"] == n
            assert len(detail["messages"]) == min(48, n)
            assert row["folder_label"] == "Atlas"
        assert _get(base, "/api/chat-threads/missing")[0] == 404
        for path in ("/api/chat-threads", "/api/chat-threads/pilot-a", "/api/workspace/marks", "/api/agents"):
            assert _get(base, path, method="POST")[0] in {404, 405}
        assert _get(base, "/openapi.json")[0] == 404
        assert _get(base, "/api/chat-threads", headers={"Host": "invalid.example"})[0] == 400
        assert _get(base, "/")[0] == 404


@contextmanager
def _stream(base, path):
    with closing(HTTPConnection("127.0.0.1", urlsplit(base).port, timeout=10)) as client:
        client.request("GET", path)
        with client.getresponse() as response:
            assert response.status == 200 and response.headers["Content-Type"].startswith("text/event-stream")
            assert "no-store" in response.headers["Cache-Control"]

            def frame():
                while True:
                    lines = []
                    while line := response.readline().rstrip():
                        lines.append(line.decode())
                    if lines not in (["data: pulse"], ["event: ping", "data: {}"]):
                        return lines

            yield frame


def test_replay_is_opt_in_and_disconnected_watchers_are_released(tmp_path):
    with pilot_server(tmp_path) as base:
        assert _get(base, "/api/workspace/events")[0] == 404
        assert _get(base, "/api/agents/replay-1/events")[0] == 404
        with closing(HTTPConnection("127.0.0.1", urlsplit(base).port, timeout=10)) as client:
            client.request("GET", "/api/chat-threads")
            with client.getresponse() as response:
                assert "X-Huo-Pilot-Live" not in response.headers

    live = LiveReplay()
    with pilot_server(tmp_path, live=live) as base:
        with closing(HTTPConnection("127.0.0.1", urlsplit(base).port, timeout=10)) as client:
            client.request("GET", "/api/chat-threads")
            with client.getresponse() as response:
                assert response.headers["X-Huo-Pilot-Live"] == "1"
        with _stream(base, "/api/workspace/events") as workspace:
            assert workspace() == ["data: ready"]
            live.wait_active("workspace", 1)
            live.invalidate("tasks")
            assert workspace() == ["data: tasks"]
            chat = live.start("pilot-b")
            assert workspace() == ["data: chats"]
            path = f"/api/agents/{chat}/events"
            with _stream(base, path) as event:
                live.wait_active(chat, 1)
                live.emit(chat, "text", text="First", copies=2)
                first = event()
                assert first[0] == "id: 0" and first == event()
                live.emit(chat, "text", text=" missing", skip=True)
                live.emit(chat, "text", text=" last")
                assert event()[0] == "id: 2"
                live.drop(chat)
                assert event() == []
            live.wait_active(chat, 0)
            live.finish(chat)
            assert workspace() == ["data: chats"]
            status, records = _get(base, path + "?after=3", headers={"Last-Event-ID": "0"})
            assert status == 200 and records.endswith(b"event: idle\ndata: {}\n\n")
            frames = [json.loads(row[6:]) for row in records.splitlines() if row.startswith(b"data: {")][:-1]
            assert [f["seq"] for f in frames] == [1, 2, 3]
            assert frames[0]["text"] == " missing" and frames[2]["type"] == "done"
            assert live.cursors(chat) == [0, 1] and live.last_ids(chat) == [None, "0"]
            assert live.peak(chat) == 1
        live.wait_active("workspace", 0)
        for endpoint in ("/api/workspace/events", path):
            assert _get(base, endpoint, headers={"Host": "invalid.example"})[0] == 400
            assert _get(base, endpoint, method="POST")[0] == 405
        assert _get(base, path + "?after=-1")[0] == 422
        assert _get(base, f"/api/agents/{chat}/prompt", method="POST")[0] == 404


def test_replay_restart_preserves_only_committed_messages_and_older_pages(tmp_path):
    live = LiveReplay()
    with pilot_server(tmp_path, live=live) as base:
        def read(suffix=""):
            status, body = _get(base, "/api/chat-threads" + suffix)
            assert status == 200
            return json.loads(body)

        chat = live.start("pilot-a")
        live.emit(chat, "text", text="Saved ")
        live.emit(chat, "text", text="reply")
        assert read()["threads"][0]["state"] == "running"
        assert read("/pilot-a")["live"] == {
            "id": chat, "thread_id": "pilot-a", "busy": True, "alive": True, "events": 2, "after": 0,
        }
        live.finish(chat)
        saved = read("/pilot-a")
        assert saved["live"]["after"] == 3 and not saved["live"]["busy"]
        assert saved["msg_count"] == read()["threads"][0]["msg_count"] == 1249
        assert len(saved["messages"]) == 48 and saved["messages"][-1]["content"] == "Saved reply"
        first = saved["messages"][0]["id"]
        assert read(f"/pilot-a/messages?before={first}")["messages"][-1]["id"] == 1201
        live.resume(chat)
        live.emit(chat, "text", text="Next draft")
        assert read("/pilot-a")["live"]["after"] == 3
        live.emit(chat, "text", text="turn", undo=5)
        live.finish(chat)
        saved = read("/pilot-a")
        assert saved["live"]["after"] == 6 and saved["msg_count"] == 1250
        assert [m["content"] for m in saved["messages"][-2:]] == ["Saved reply", "Next turn"]
        next_chat = live.start("pilot-a")
        live.emit(next_chat, "text", text="Unsaved")
        with _stream(base, f"/api/agents/{next_chat}/events") as event:
            assert event()[0] == "id: 0"
        live.wait_active(next_chat, 0)
        replacement = live.restart(next_chat)
        assert _get(base, f"/api/agents/{next_chat}/events")[0] == 404
        assert read("/pilot-a")["live"]["id"] == replacement
        live.restart(replacement, active=False)
        reopened = read("/pilot-a")
        assert "live" not in reopened and reopened["messages"] == saved["messages"]
        assert "live" not in read("/pilot-b") and read("/pilot-b")["msg_count"] == 2


def test_account_samples_keep_pc_and_sandbox_independent(tmp_path):
    with pilot_server(tmp_path) as base:
        path = "/api/pilot-accounts"
        for agent, pc, sandbox, quota in (
            ("codex", "ready", "ready", {"remaining": 72, "resetMinutes": 130}),
            ("claude-code", "ready", "signed-out", {"remaining": 5, "resetMinutes": 35}),
            ("gemini", "unknown", "unavailable", None),
        ):
            for target, state in (("pc", pc), ("sandbox", sandbox)):
                status, body = _get(base, f"{path}?agent={agent}&target={target}")
                expected = {"agent": agent, "target": target, "state": state}
                if target == "pc" and quota is not None:
                    expected["quota"] = quota
                assert status == 200 and json.loads(body) == expected
        for query in ("", "agent=codex", "target=pc", "target=pc&agent=codex",
                      "agent=codex&target=pc&target=sandbox", "agent=codex&target=pc&extra=1"):
            assert _get(base, f"{path}?{query}")[0] == 422
        for query in ("agent=local&target=pc", "agent=opencode&target=pc", "agent=codex&target=host"):
            assert _get(base, f"{path}?{query}")[0] == 404
        sample = path + "?agent=codex&target=pc"
        assert _get(base, sample, headers={"Host": "invalid.example"})[0] == 400
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert _get(base, sample, method=method)[0] == 405
        assert _get(base, "/api/agent-accounts", method="POST")[0] == 404


def test_model_catalogues_are_fixed_read_only_composer_projections(tmp_path):
    with pilot_server(tmp_path) as base:
        path = "/api/agent-models"
        expected = {
            "codex": (["Astra", "Astra Mini", "Astra Preview"], ["Astra"], "xhigh"),
            "claude-code": (["Opus", "Sonnet"], ["Opus"], "max"),
            "gemini": (["Neon", "Flash"], [], "high"),
            "opencode": (["Local", "Orbit"], [], None),
        }
        for agent, (names, fast, highest) in expected.items():
            status, body = _get(base, f"{path}?agent={agent}&composer=1")
            assert status == 200
            data = json.loads(body)
            assert data["profile"] == {"agent": agent}
            ids = [model for group in data["groups"] for model in group["models"]]
            assert [data["labels"][model] for model in ids] == names
            assert data["fast"] == fast
            assert data["fav"] == (["Astra"] if agent == "codex" else [])
            assert data.get("disabled", []) == (["Astra-preview"] if agent == "codex" else [])
            if highest:
                assert data["efforts"][ids[0]][-1] == highest
            else:
                assert data["efforts"] is None and ids == ["ollama/local", "opencode-go/orbit"]
        for invalid in ("", "agent=codex", "agent=codex&composer=0", "composer=1",
                        "agent=codex&composer=1&keep=other", "agent=codex&agent=gemini&composer=1"):
            assert _get(base, path + "?" + invalid)[0] == 422
        for unavailable in ("local", "unknown"):
            assert _get(base, f"{path}?agent={unavailable}&composer=1")[0] == 404
        query = path + "?agent=codex&composer=1"
        assert _get(base, query, headers={"Host": "invalid.example"})[0] == 400
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert _get(base, query, method=method)[0] == 405


def test_older_messages_are_bounded_chronological_and_scoped_to_the_thread(tmp_path):
    with pilot_server(tmp_path) as base:
        path = "/api/chat-threads/pilot-a"
        tail = json.loads(_get(base, path)[1])["messages"]
        assert [m["id"] for m in tail] == list(range(1201, 1249))
        assert not any("amber lighthouse" in m["content"] for m in tail)
        match, = json.loads(_get(base, "/api/chat-threads?q=amber%20lighthouse")[1])["threads"]
        assert match["id"] == "pilot-a" and "amber lighthouse" in match["found"]["text"]
        assert "messages" not in match

        endpoint = path + "/messages"
        for before in range(1201, 0, -100):
            status, body = _get(base, f"{endpoint}?before={before}")
            page = json.loads(body)
            assert status == 200 and page["id"] == "pilot-a" and page["before"] == before
            assert [m["id"] for m in page["messages"]] == list(range(max(1, before - 100), before))
            tail = page["messages"] + tail
        assert tail[0]["content"] == "Where did we put the amber lighthouse?"
        assert tail[1]["content"] == "The opening illustration is on the first page of the atlas."
        fields = {"id", "role", "content", "created_at"}
        assert all(set(m) == fields for m in tail[:-1])
        assert set(tail[-1]) == fields | {"tools"}
        events = tail[-1]["tools"]
        assert len(events) == len({event["id"] for event in events}) == 162
        assert all(event["kind"] == "read" for event in events[:160])
        assert events[-2]["kind"] == "other" and events[-1]["kind"] == "execute"
        assert len(events[-1]["output"].splitlines()) == 162
        assert all(a["created_at"] < b["created_at"] for a, b in pairwise(tail))

        for query in ("", "?before=0", "?before=-1", "?before=invalid", "?before=9007199254740992"):
            assert _get(base, endpoint + query)[0] == 422
        for other in ("pilot-b", "pilot-empty", "unknown"):
            assert _get(base, f"/api/chat-threads/{other}/messages?before=1201")[0] == 404
        assert _get(base, endpoint + "?before=1201", headers={"Host": "invalid.example"})[0] == 400
        for method in ("POST", "PUT", "DELETE"):
            assert _get(base, endpoint + "?before=1201", method=method)[0] == 405


def test_history_previews_and_search_stay_read_only(tmp_path):
    with pilot_server(tmp_path) as base:
        def get(suffix=""):
            status, body = _get(base, "/api/chat-threads" + suffix)
            assert status == 200
            return json.loads(body)

        listing = get()
        assert listing["archived"] == listing["done_n"] == 1
        assert listing["done"] == [] and listing["snoozed"] == []
        first = listing["threads"][0]
        assert first["pinned"] and first["branch"] == get("/pilot-a")["copy"]["branch"] == "layout"
        assert first["pull"]["number"] == 42
        card = get("/pilot-a/card")
        assert "[release check](src/atlas.ts#L2)" in get("/pilot-a")["messages"][-1]["content"]
        assert card["said"] == {"role": "assistant", "text": (
            "All 160 maps passed. The release check covers both layers. "
            "Keep the other conversations reachable when a saved link is missing."
        )}
        assert card["pulls"] == [
            {"title": "Align the workspace", "url": "https://github.com/sample/atlas/pull/42", "merged": True},
            {"title": "Restore keyboard focus", "url": "https://github.com/sample/atlas/pull/43", "merged": True},
            {"title": "Keep related tabs open", "url": "https://github.com/sample/atlas/pull/44", "merged": False},
        ]
        assert get("/pilot-empty/card") == {"said": None, "pulls": []}

        settled = get("?done=1000")
        assert [row["id"] for row in settled["done"]] == ["pilot-done"]
        assert settled["done"][0]["group_id"] == settled["groups"][0]["id"]
        assert settled["groups"][0]["name"] == "Review"
        archive = get("?archived=true")
        assert [row["id"] for row in archive["threads"]] == ["pilot-archive"]
        assert archive["threads"][0]["archived"]
        # A content search reaches archived history without opening the transcript.
        matches = get("?q=checksum")["threads"]
        assert [row["id"] for row in matches] == ["pilot-archive"]
        assert "checksum" in matches[0]["found"]["text"]
        assert "messages" not in matches[0]
        assert [row["id"] for row in get("?q=focus")["threads"]] == ["pilot-a"]
        assert get("?q=checksum%26archived%3Dtrue")["threads"] == []
        for path in ("/api/chat-threads/pilot-a/card", "/api/chat-threads/pilot-a/messages", "/api/chat-threads?archived=true"):
            assert _get(base, path, method="POST")[0] in {404, 405}
        assert _get(base, "/api/workspace-search?q=checksum")[0] == 404


def test_details_follow_only_workers_of_the_requested_thread(tmp_path):
    with pilot_server(tmp_path) as base:
        path = "/api/pilot-details/"

        def get(thread_id):
            status, body = _get(base, path + thread_id)
            assert status == 200 and b"https:" not in body
            return json.loads(body)

        first = get("pilot-a")
        assert set(first) == {"id", "pulls", "workers", "added", "removed"}
        assert first["id"] == "pilot-a" and (first["added"], first["removed"]) == (158, 48)
        assert [(pull["number"], pull["checks"]) for pull in first["pulls"]] == [
            (42, "passed"), (43, "passed"), (44, "failed"), (45, "pending"),
        ]
        preview = json.loads(_get(base, "/api/chat-threads/pilot-a/card")[1])
        assert [p["title"] for p in preview["pulls"]] == [p["title"] for p in first["pulls"][:3]]
        workers = first["workers"]
        assert [worker["pull"] for worker in workers if worker["pull"]] == first["pulls"]
        for worker in workers:
            assert set(worker) == {"id", "title", "agent", "model", "request", "summary", "status",
                                   "decision", "pull", "added", "removed", "lineage"}
        assert workers[0]["id"] == "pilot-review" and workers[0]["status"] == "done"
        assert workers[0]["decision"] == "" and workers[0]["pull"]["merged"]
        assert workers[1]["id"] == "pilot-access" and workers[1]["status"] == "waiting"
        assert workers[1]["decision"] == "Approve the updated mobile snapshots?"
        assert workers[1]["pull"] is None and workers[1]["added"] == workers[1]["removed"] == 0
        second = get("pilot-b")
        assert [(worker["id"], worker["status"]) for worker in second["workers"]] == [("pilot-notes", "queued")]
        assert second["id"] == "pilot-b" and second["pulls"] == []
        assert get("pilot-b?thread_id=pilot-a") == second
        for key in ("pilot-empty", "pilot-archive", "pilot-done"):
            assert get(key) == {"id": key, "pulls": [], "workers": [], "added": 0, "removed": 0}
        assert _get(base, path + "unknown")[0] == 404
        assert _get(base, path + "pilot-a/approve", method="POST")[0] == 404
        for method in ("POST", "PUT", "DELETE"):
            assert _get(base, path + "pilot-a", method=method)[0] == 405


def test_pilot_resources_are_fixed_read_only_projections(tmp_path):
    with pilot_server(tmp_path) as base:
        path = "/api/pilot-resources"
        status, body = _get(base, path)
        assert status == 200
        data = json.loads(body)
        assert set(data) == {"tasks", "files"}
        assert [(t["id"], t["status"], t["threadId"]) for t in data["tasks"]] == [
            ("pilot-review", "done", "pilot-a"), ("pilot-notes", "queued", "pilot-b"),
        ]
        assert [(f["id"], f["path"]) for f in data["files"]] == [
            ("pilot-guide", "docs/navigation.md"), ("pilot-keys", "src/shortcuts.ts"),
        ]
        for task in data["tasks"]:
            assert set(task) == {"id", "project", "title", "summary", "status", "threadId"}
            assert task["project"] == "Atlas" and task["summary"]
        for file in data["files"]:
            assert set(file) == {"id", "project", "path", "excerpt"}
            assert file["project"] == "Atlas" and file["excerpt"]
        assert _get(base, path + "?path=../../outside") == (status, body)
        assert _get(base, path, headers={"Host": "invalid.example"})[0] == 400
        for method in ("POST", "PUT", "DELETE"):
            assert _get(base, path, method=method)[0] == 405
        for url in (path + "/pilot-guide", "/api/tasks", "/api/workbench/file", "/api/workspace-search", "/tasks"):
            assert _get(base, url)[0] == 404


def test_workspace_entry_aliases_serve_only_the_pilot_shell(tmp_path):
    (tmp_path / "assets").mkdir()
    for asset in ("appearance.js", "client.js", "client.css", "huo.svg", "diagram.html"):
        (tmp_path / "assets" / asset).write_bytes(b"fixture")
    (tmp_path / "index.html").write_bytes(b'<link href="./assets/client.css"><script src="./assets/client.js"></script>')
    shell = b'<link href="/assets/client.css"><script src="/assets/client.js"></script>'
    with pilot_server(tmp_path, tmp_path) as base:
        for url in ("/", "/index.html", "/projects", "/projects/Atlas", "/p/Atlas", "/p/sample/atlas",
                    "/chat?thread=pilot-a", "/chat/pilot-a", "/agents", "/workbench", "/tasks", "/tasks/pilot-review",
                    "/files", "/files/pilot-guide", "/settings", "/settings/appearance"):
            assert _get(base, url) == (200, shell)
            assert _get(base, url, method="POST")[0] == 405
        for url in ("/files/docs/navigation.md", "/tasks/pilot-review/run", "/unknown", "/api/agents"):
            assert _get(base, url)[0] == 404


def test_only_selected_static_assets(tmp_path):
    (tmp_path / "assets").mkdir()
    names = ["index.html", "assets/appearance.js", "assets/client.css", "assets/client.js", "assets/huo.svg", "assets/diagram.html"]
    for entry in names + ["assets/unlisted.js", "manifest.json"]:
        (tmp_path / entry).write_text(entry, encoding="utf-8")
    with pilot_server(tmp_path, tmp_path) as base:
        assert _get(base, "/") == (200, b"index.html")
        for entry in names:
            assert _get(base, "/" + entry) == (200, entry.encode())
        for entry in ("assets/unlisted.js", "assets/../manifest.json", "manifest.json"):
            assert _get(base, "/" + entry)[0] == 404
