"""GN-146: one notice macro, one toast, one copy helper."""
from pathlib import Path

from fastapi.testclient import TestClient
from jinja2 import Environment, FileSystemLoader

from baton import web
from baton.config import Settings

BATON = Path(web.__file__).parent
STATIC = BATON / "static"


def _render(kind, text, **extra):
    env = Environment(loader=FileSystemLoader(BATON / "templates"), autoescape=True)
    tpl = env.from_string("{% import '_macros.html' as m with context %}{{ m.notice(kind, text) }}")
    return tpl.render(kind=kind, text=text, t={"notice_show_full": "Show full error", "notice_copy": "Copy"})


def test_errors_are_red_alerts_and_the_rest_are_status():
    bad = _render("bad", "It broke")
    assert 'class="notice notice-bad"' in bad and 'role="alert"' in bad
    for kind in ("info", "ok", "warn"):
        assert 'role="status"' in _render(kind, "Fine")


def test_long_errors_fold_and_can_be_copied():
    short = _render("bad", "Short")
    assert "<details" not in short
    long_text = "First readable line\n" + "x" * 300
    html = _render("bad", long_text)
    assert "<details" in html and "Show full error" in html and "data-copy-text=" in html
    assert 'notice-first">First readable line</p>' in html


def test_error_pages_render_the_notice(tmp_path):
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, self_update=False)))
    page = client.get("/").text
    assert "/static/notify.js" in page and "data-copy-failed=" in page


def test_the_old_message_looks_are_gone_and_copy_goes_through_one_helper():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert ".notice-bad" in css and ".notify-bad" in css and "\n.toast " not in css
    assert ".tm-toast" not in (STATIC / "task-map.css").read_text(encoding="utf-8")
    assert ".chat-undo" not in (STATIC / "chat.css").read_text(encoding="utf-8")
    for name in ("chat-common.js", "task-live.js", "task-map.js"):
        source = (STATIC / name).read_text(encoding="utf-8")
        assert "navigator.clipboard" not in source and "execCommand" not in source, name
    notify = (STATIC / "notify.js").read_text(encoding="utf-8")
    assert "navigator.clipboard" in notify and "execCommand" in notify
