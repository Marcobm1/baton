"""GN-115: chat polish. The browser checks are in test_chat_polish_browser.py (opt-in); these run anywhere."""
from pathlib import Path

from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings

STATIC = Path(web.__file__).parent / "static"
KEYS = ("deleted", "undo", "delete_failed", "rename_failed", "quote", "show_more", "show_less",
        "queue", "rename_label", "stop", "send", "queue_add")


def _strings(tmp_path, agent):
    app = web.create_app(Settings(data_dir=tmp_path, self_update=False))
    from baton.routes.chat import _chat_strings
    return _chat_strings(app.state.ctx.t, "en", agent)


def test_both_chats_get_the_strings_the_polish_needs(tmp_path):
    for agent in ("local", "claude-code"):
        strings = _strings(tmp_path, agent)
        missing = [key for key in KEYS if not strings.get(key)]
        assert not missing, f"{agent}: {missing}"


def test_chat_scripts_no_longer_use_browser_dialogs():
    # Delete has an Undo and rename happens in place: neither needs confirm() or prompt().
    for name in ("chat-common.js", "chat.js", "agents-chat.js"):
        source = (STATIC / name).read_text(encoding="utf-8")
        assert "window.confirm" not in source and "window.prompt" not in source, name


def test_chat_page_loads_with_the_new_scripts(tmp_path):
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, self_update=False)))
    assert client.get("/chat").status_code == 200
    for name in ("chat-common.js", "chat.css"):
        body = client.get(f"/static/{name}").text
        assert ("deleteWithUndo" if name.endswith(".js") else ".rename-input") in body
