import json
import time

import httpx

from baton import delegate, quotas

GO_ANSWER = {"usage": {
    "rolling": {"status": "ok", "percent": 12, "resetsAt": "2030-01-01T05:00:00Z"},
    "weekly": {"status": "rate-limited", "percent": 100, "resetsAt": "2030-01-06T00:00:00Z"},
    "monthly": {"status": "ok", "percent": 40, "resetsAt": "2030-01-30T00:00:00Z"},
}}


def client(status, body):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        return httpx.Response(status, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_go_usage_is_saved_without_the_key(tmp_path):
    c, seen = client(200, GO_ANSWER)
    ok, msg = quotas.fetch_opencode_go("sk-secret", tmp_path, client=c)
    assert ok, msg
    assert seen == {"auth": "Bearer sk-secret", "url": quotas.GO_USAGE_URL}
    saved = (tmp_path / "opencode-go.json").read_text()
    assert "sk-secret" not in saved
    wins = {w.kind: w for w in quotas.opencode_go_windows(tmp_path)}
    assert set(wins) == {"5h", "week", "month"}
    assert wins["5h"].used == 12 and wins["week"].used == 100 and wins["month"].used == 40
    views = quotas.all_windows(tmp_path, tmp_path)
    assert [v["kind"] for v in views if v["provider"] == "opencode"] == ["5h", "week", "month"]


def test_go_errors_are_explained_and_save_nothing(tmp_path):
    for status, text in ((401, "401"), (403, "403"), (500, "500")):
        c, _ = client(status, {"type": "EntitlementError"})
        ok, msg = quotas.fetch_opencode_go("k", tmp_path, client=c)
        assert not ok and text in msg
    assert not (tmp_path / "opencode-go.json").exists()


def test_a_refusal_shows_opencodes_reason_without_the_key(tmp_path):
    body = {"type": "EntitlementError",
            "message": "The workspace of key sk-secret has no active Go subscription.\n  Subscribe in the console."}
    c, _ = client(403, body)
    ok, msg = quotas.fetch_opencode_go("sk-secret", tmp_path, client=c)
    assert not ok
    assert msg.startswith("this key has no OpenCode Go subscription (403): ")
    assert "no active Go subscription. Subscribe in the console." in msg
    assert "sk-secret" not in msg
    c, _ = client(401, {"error": {"message": "Invalid API key"}})
    assert quotas.fetch_opencode_go("k", tmp_path, client=c)[1] == "key not valid (401): Invalid API key"
    c, _ = client(403, {})
    assert quotas.fetch_opencode_go("k", tmp_path, client=c)[1] == "this key has no OpenCode Go subscription (403)"
    assert quotas._go_reason("x" * 500, "") == "x" * 200


def test_a_firewall_block_is_not_blamed_on_the_key(tmp_path):
    cf = {"type": "https://developers.cloudflare.com/support/troubleshooting/http-status-codes/"
                  "cloudflare-1xxx-errors/error-1010/", "title": "Error 1010: Access denied"}
    c, _ = client(403, cf)
    ok, msg = quotas.fetch_opencode_go("sk-secret", tmp_path, client=c)
    assert not ok and msg == "blocked by opencode.ai's firewall (403), not a key problem"
    from baton.stored_text import localize
    assert localize(msg, "es").startswith("bloqueado por el cortafuegos de opencode.ai (403)")


def test_settings_never_print_the_go_key(monkeypatch):
    from baton.config import Settings
    assert "sk-x" not in repr(Settings(opencode_go_key="sk-x"))


def test_quotas_page_shows_go_month_and_tokens_in_the_body(tmp_path):
    from fastapi.testclient import TestClient
    from baton import web
    from baton.config import Settings
    (tmp_path / "opencode-go.json").write_text(json.dumps({"seen_at": time.time(), "usage": {
        k: dict(v) for k, v in GO_ANSWER["usage"].items()}}))
    s = Settings(github_token="t", owner="x", data_dir=tmp_path, codex_home=tmp_path,
                 claude_home=tmp_path, opencode_db=tmp_path / "none.db", lang="es")
    html = TestClient(web.create_app(s)).get("/quotas").text
    title = html.split("<title>")[1].split("</title>")[0]
    assert "Tokens" not in title
    assert "Tokens gastados" in html.split("</title>")[1]
    assert 'src="/static/opencode.svg"' in html
    assert "OpenCode" in html and ">Mes<" in html


def test_delegate_read_only_by_default():
    cfg = delegate.config()
    helper = cfg["agents"]["baton-helper"]["permissions"]
    assert helper[0] == {"action": "*", "resource": "*", "effect": "deny"}  # deny first
    allowed = {r["action"] for r in helper if r["effect"] == "allow"}
    assert allowed == {"read", "glob", "grep"}
    for rules in (helper, cfg["agents"]["baton"]["permissions"]):
        assert rules[-4:] == [{"action": a, "resource": "*", "effect": "deny"}
                              for a in ("opencode_*", "skill", "subagent", "execute")]
    task = cfg["agents"]["baton"]["permissions"]  # the write mode reuses the tasks' agent
    assert task[0]["effect"] == "deny"
    assert {"action": "shell", "resource": "git push*", "effect": "deny"} in task
    last = max(i for i, r in enumerate(task) if r == {"action": "shell", "resource": "*", "effect": "allow"})
    assert all(task.index({"action": "shell", "resource": c, "effect": "deny"}) > last
               for c in ("git commit*", "gh *"))
    web = {r["action"] for r in delegate.config(web=True)["agents"]["baton-helper"]["permissions"]
           if r["effect"] == "allow"}
    assert web == {"read", "glob", "grep", "webfetch", "websearch"}
    cmd = delegate.command("oc.exe", "opencode-go/kimi-k3", "A & B", write=False)
    assert cmd[cmd.index("--agent") + 1] == "baton-helper"
    assert cmd[-1] == "A & B" and "--archived" in cmd
    cmd = delegate.command("oc.exe", "m", "x", write=True)
    assert cmd[cmd.index("--agent") + 1] == "baton"


def test_quotas_uses_urllib_and_never_imports_httpx(tmp_path, monkeypatch):
    import io
    import urllib.error
    import urllib.request
    from pathlib import Path

    quotas_src = Path(quotas.__file__).read_text(encoding="utf-8")
    assert "import httpx" not in quotas_src and "from httpx" not in quotas_src

    seen = {}

    class FakeResp(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    def fake_urlopen(req, timeout=20):
        seen["url"] = req.full_url
        seen["auth"] = req.get_header("Authorization")
        assert req.get_header("User-agent") == quotas.GO_USER_AGENT  # Cloudflare blocks Python-urllib
        if seen["auth"] == "Bearer bad":
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
        return FakeResp(json.dumps(GO_ANSWER).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    ok, msg = quotas.fetch_opencode_go("sk-urllib", tmp_path)
    assert ok, msg
    assert seen == {"url": quotas.GO_USAGE_URL, "auth": "Bearer sk-urllib"}
    ok2, msg2 = quotas.fetch_opencode_go("bad", tmp_path)
    assert not ok2 and "401" in msg2

