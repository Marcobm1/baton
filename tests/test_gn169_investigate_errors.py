"""GN-169: "Investigate with an agent" prefills New task from the caught errors on /machines."""

import html
import logging
import re
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from baton.background import Steps
from baton.config import Settings
from baton.i18n import strings
from baton.routes.machines import DETAILS_LIMIT, investigate_href
from baton.web import create_app

HOME = r"C:\Users\someone"


def _query(href: str) -> dict:
    parts = urlsplit(href)
    assert parts.path == "/tasks/new"
    return {k: v[0] for k, v in parse_qs(parts.query).items()}


def test_no_errors_no_link():
    assert investigate_href({"count": 0, "recent": []}, strings("en"), "owner/baton", HOME) == ""


def test_brief_is_read_only_with_places_types_and_masked_messages():
    steps = Steps(logging.getLogger("baton.test"), secrets=["s3cr3t-token"])

    def fail():
        raise OSError(f"cannot read {HOME}\\data\\usage.json with s3cr3t-token")

    steps.run("token usage", fail)
    steps.run("scheduler", lambda: 1 / 0)
    q = _query(investigate_href(steps.error_report(), strings("en"), "owner/baton", HOME))

    assert q["repo"] == "owner/baton"
    assert q["title"] == "Investigate caught background errors"
    details = q["details"]
    assert details.startswith("Read-only investigation: do not change files")
    assert "(2 since startup)" in details
    lines = [line for line in details.splitlines() if line.startswith("- ")]
    assert "· scheduler · ZeroDivisionError: division by zero" in lines[0]   # newest first
    assert "· token usage · OSError: cannot read ~\\data\\usage.json with ***" in lines[1]
    assert "s3cr3t-token" not in details and "someone" not in details


def test_link_stays_within_the_form_limits():
    report = {"count": 99, "recent": [
        {"at": 0, "where": f"step {n}", "message": "RuntimeError: " + "x" * 300} for n in range(40)
    ]}
    q = _query(investigate_href(report, strings("es"), "", HOME))
    assert "repo" not in q                       # the form then picks its usual repository
    assert len(q["details"]) <= DETAILS_LIMIT and len(q["title"]) <= 200
    assert q["details"].startswith("Investigación de solo lectura")


def test_machines_page_shows_the_link_only_after_a_caught_error(tmp_path, monkeypatch):
    app = create_app(Settings(data_dir=tmp_path / "data", repos=["owner/baton"], self_update=False))
    client = TestClient(app)
    assert "bg-errors-investigate" not in client.get("/machines").text

    def broken_usage(*_args, **_kwargs):
        raise RuntimeError("usage read failed")

    monkeypatch.setattr("baton.routes.deps.usage.collect", broken_usage)
    app.state.quota_tick()
    page = client.get("/machines").text
    match = re.search(r'id="bg-errors-investigate">\s*<a class="btn ghost small" href="([^"]+)"', page)
    assert match
    q = _query(html.unescape(match.group(1)))
    assert q["repo"] == "owner/baton"
    assert "token usage · RuntimeError: usage read failed" in q["details"]
