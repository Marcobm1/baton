"""The isolated prototype may only read a synthetic Huo profile over loopback."""

from contextlib import closing
from http.client import HTTPConnection
import json
from urllib.parse import urlsplit

from hf04_server import pilot_server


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
        for row, n in zip(records, (48, 2, 0), strict=True):
            status, body = _get(base, "/api/chat-threads/" + row["id"])
            detail = json.loads(body)
            assert status == 200 and detail["id"] == row["id"]
            assert len(detail["messages"]) == row["msg_count"] == n
            assert row["folder_label"] == "Atlas"
        assert _get(base, "/api/chat-threads/missing")[0] == 404
        for path in ("/api/chat-threads", "/api/chat-threads/pilot-a", "/api/workspace/marks", "/api/agents"):
            assert _get(base, path, method="POST")[0] in {404, 405}
        assert _get(base, "/openapi.json")[0] == 404
        assert _get(base, "/api/chat-threads", headers={"Host": "invalid.example"})[0] == 400
        assert _get(base, "/")[0] == 404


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
        assert card["said"] == {"role": "assistant", "text": get("/pilot-a")["messages"][-1]["content"]}
        assert card["pulls"] == [{"title": "Align the workspace", "url": "https://github.com/sample/atlas/pull/42", "merged": True}]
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


def test_only_selected_static_assets(tmp_path):
    (tmp_path / "assets").mkdir()
    names = ["index.html", "assets/appearance.js", "assets/client.css", "assets/client.js", "assets/huo.svg"]
    for entry in names + ["assets/unlisted.js", "manifest.json"]:
        (tmp_path / entry).write_text(entry, encoding="utf-8")
    with pilot_server(tmp_path, tmp_path) as base:
        assert _get(base, "/") == (200, b"index.html")
        for entry in names:
            assert _get(base, "/" + entry) == (200, entry.encode())
        for entry in ("assets/unlisted.js", "assets/../manifest.json", "manifest.json"):
            assert _get(base, "/" + entry)[0] == 404
