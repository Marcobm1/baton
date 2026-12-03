import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from baton import map_review
from baton.github import Hub, Project
from baton.status import parse


def project(name, body):
    source = f"---\nname: {name}\nstatus: active\nupdated: 2026-11-30\nnext: Build exporter\n---\n{body}"
    return Project(f"owner/hub/{name}", "owner/hub", f"projects/{name}/STATUS.md", "main",
                   True, "", None, parse(source, owner_tag="Marco"))


@pytest.fixture
def review_setup(monkeypatch):
    app = project("app", "## Next\n- [ ] [AP-01] Build exporter\n- [ ] (Marco) Sign off\n- [ ] Draw icon\n")
    library = project("library", "## Done recently\n- Delivered shared exporter for app.\n")
    hub = Hub(SimpleNamespace(stale_days=1))
    hub.load = AsyncMock(return_value=([app, library], []))
    hub._write_status = AsyncMock()
    monkeypatch.setattr(map_review, "find_opencode", lambda: "opencode.exe")

    def fake_run(argv, **kwargs):
        assert "baton-helper" in argv and map_review.MODEL in argv
        attached = Path(argv[argv.index("--file") + 1])
        # OpenCode answers "File not found" for a relative path, so it must be absolute.
        assert attached.is_absolute() and attached == Path(kwargs["cwd"]) / "review.txt"
        records = json.loads(attached.read_text(encoding="utf-8"))
        assert records["T1"]["task"] == "Build exporter"
        assert all("(Marco)" not in row.get("task", "") for row in records.values())
        assert "exporter" in records["E1"]["evidence"]
        return SimpleNamespace(returncode=0, stdout='[{"task":"T1","evidence":"E1","verdict":"finished"}]')

    monkeypatch.setattr(map_review.subprocess, "run", fake_run)
    return hub, app, library


def test_review_lists_then_writes_only_on_acceptance(review_setup, monkeypatch, capsys):
    hub, app, _ = review_setup
    asyncio.run(map_review.review(hub))
    url = "https://github.com/owner/hub/blob/main/projects/library/STATUS.md#L8"
    preview = capsys.readouterr().out
    assert "Build exporter (finished)" in preview and "Delivered shared exporter" in preview and url in preview
    hub._write_status.assert_not_awaited()
    monkeypatch.setattr("builtins.input", lambda _: "")
    asyncio.run(map_review.review(hub, True))
    hub._write_status.assert_not_awaited()
    monkeypatch.setattr("builtins.input", lambda _: "1")
    asyncio.run(map_review.review(hub, True))
    hub._write_status.assert_awaited_once()
    target, updated, sha, message = hub._write_status.await_args.args
    assert target is app and sha == app.status_sha and url in message
    assert "[x] [AP-01]" in updated and "next: Draw icon" in updated and "[ ] (Marco)" in updated


@pytest.mark.parametrize("changed", ["app", "library"])
def test_changed_snapshot_refuses_acceptance(review_setup, changed, monkeypatch):
    hub, app, library = review_setup
    after = [project(changed, "## Next\n- [ ] Replacement\n") if p.status.name == changed else p
             for p in (app, library)]
    hub.load.side_effect = [([app, library], []), (after, [])]
    monkeypatch.setattr("builtins.input", lambda _: "1")
    with pytest.raises(ValueError, match="changed"):
        asyncio.run(map_review.review(hub, True))
    hub._write_status.assert_not_awaited()


def test_model_cannot_invent_evidence_or_cite_the_same_project(review_setup):
    _, app, _ = review_setup
    for source in ("E1", "https://example.org/invented"):
        with pytest.raises(ValueError, match="another project"):
            map_review.validated_matches([dict(task="T1", evidence=source, verdict="obsolete")],
                                         {"T1": (app, None)}, {"E1": (app, "", "")})


def test_obsolete_proposal_can_cite_archived_work(review_setup, monkeypatch, capsys):
    hub, _, library = review_setup
    library.status.archive = "# Finished\n\n- [x] Retired the app and its export feature.\n"

    def archived_match(records):
        source = next(k for k, row in records.items() if "Retired" in row.get("evidence", ""))
        return [dict(task="T1", evidence=source, verdict="obsolete")]

    monkeypatch.setattr(map_review, "ask_model", archived_match)
    asyncio.run(map_review.review(hub))
    preview = capsys.readouterr().out
    assert "Build exporter (obsolete)" in preview
    assert "https://github.com/owner/hub/blob/main/projects/library/docs/tasks-done.md#L3" in preview
    hub._write_status.assert_not_awaited()
