"""Regression and cache-invalidation tests for the 2026-12-16 performance pass."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from baton import learning, quotas, usage, usage_history
from baton.config import Settings
from baton.github import Hub
from baton.i18n import strings
from baton.learn_pages import CourseCache
from baton.learn_render import PartRenderer
from baton.task_store import Task, TaskStore
from baton.web import create_app
from baton.worktree import LocalRepos
from baton.worktree_cleanup import WorktreeCleanup

EXAMPLE_COURSE = Path(__file__).resolve().parent.parent / "docs" / "learning-example"


def _copy_course(tmp_path: Path) -> Path:
    dest = tmp_path / "course"
    shutil.copytree(EXAMPLE_COURSE, dest)
    return dest


def test_course_cache_ignores_unrelated_files_and_reloads_on_course_edit(tmp_path):
    course_dir = _copy_course(tmp_path)
    loads = []

    def loader(folder: str):
        loads.append(folder)
        return learning.load_course(folder)

    cache = CourseCache(str(course_dir), check_every=0, loader=loader)
    first = cache.get()
    assert len(loads) == 1

    # Unrelated files outside course.yml / library/ / subjects/ must not trigger a reload.
    (course_dir / "STATUS.md").write_text("# status\n", encoding="utf-8")
    (course_dir / "reviews").mkdir()
    (course_dir / "reviews" / "note.md").write_text("review\n", encoding="utf-8")
    assert cache.get() is first
    assert len(loads) == 1

    # Editing an actual course part must reload immediately.
    part = course_dir / "subjects" / "01-python-basics" / "01-lists" / "02-copies.md"
    part.write_text(part.read_text(encoding="utf-8").replace("title: Copies", "title: Copies v2"), encoding="utf-8")
    later = time.time() + 10
    os.utime(part, (later, later))
    second = cache.get()
    assert len(loads) == 2
    assert second is not first
    assert second.subjects[0].topics[0].parts[1].title == "Copies v2"


def test_library_find_o1_index_reflects_mutations():
    course = learning.load_course(EXAMPLE_COURSE)
    lib = course.library
    assert lib.find("book", "fluent-python") is not None
    assert lib.find("paper", "nonexistent") is None
    new_entry = learning.Entry("paper", "new-paper", "New Paper", "https://example.com", {"id": "new-paper"})
    lib.papers.append(new_entry)
    assert lib.find("paper", "new-paper") is new_entry


def test_part_renderer_static_cache_keeps_dynamic_checks_per_request():
    course = learning.load_course(EXAMPLE_COURSE)
    topic = course.subjects[0].topics[0]
    part = topic.parts[1]
    t = strings("en")

    r1 = PartRenderer(course, t, topic=topic, csrf="token-aaa")
    html1 = str(r1.part(part))
    r2 = PartRenderer(course, t, topic=topic, csrf="token-bbb")
    html2 = str(r2.part(part))

    assert "token-aaa" in html1 and "token-bbb" not in html1
    assert "token-bbb" in html2 and "token-aaa" not in html2
    assert r1.sections == r2.sections
    assert set(r1.used_terms) == set(r2.used_terms)


def test_widget_etag_returns_304_and_updates_on_edit(tmp_path):
    course_dir = _copy_course(tmp_path)
    app = create_app(Settings(
        data_dir=tmp_path / "data",
        learning_dir=str(course_dir),
        self_update=False,
        docker_watch=False,
        guard_watch=False,
    ))
    client = TestClient(app)
    url = "/learn/01-python-basics/01-lists/widget/widgets/list-boxes.html"
    r1 = client.get(url)
    assert r1.status_code == 200
    etag1 = r1.headers.get("etag")
    assert etag1
    assert r1.headers.get("cache-control") == "no-cache"

    r2 = client.get(url, headers={"If-None-Match": etag1})
    assert r2.status_code == 304
    assert r2.headers.get("etag") == etag1

    # Editing the widget changes its stat ETag so conditional requests get fresh 200 bytes.
    widget_path = course_dir / "subjects" / "01-python-basics" / "01-lists" / "widgets" / "list-boxes.html"
    widget_path.write_text(widget_path.read_text(encoding="utf-8") + "\n<!-- updated -->\n", encoding="utf-8")
    later = time.time() + 10
    os.utime(widget_path, (later, later))
    r3 = client.get(url, headers={"If-None-Match": etag1})
    assert r3.status_code == 200
    assert "<!-- updated -->" in r3.text
    assert r3.headers.get("etag") != etag1


def test_the_marks_of_the_agents_are_kept_for_a_day(tmp_path):
    # The style sheets ask for them with no version. For ever would be too long: the next one would never arrive.
    client = TestClient(create_app(Settings(data_dir=tmp_path, self_update=False)))
    for name in ("anthropic", "gemini", "openai", "opencode"):
        got = client.get(f"/static/{name}.svg")
        assert got.status_code == 200 and got.headers["cache-control"] == "public, max-age=86400"
        assert client.get(f"/static/{name}.svg", headers={"If-None-Match": got.headers["etag"]}).headers["cache-control"] == "public, max-age=86400"
    assert client.get("/static/huo-icon.svg").headers["cache-control"] == "no-cache"


def test_static_fonts_served_immutable(tmp_path):
    app = create_app(Settings(
        data_dir=tmp_path / "data",
        self_update=False,
        docker_watch=False,
        guard_watch=False,
    ))
    client = TestClient(app)
    r = client.get("/static/fonts/lora-latin.woff2")
    assert r.status_code == 200
    assert r.headers.get("cache-control") == "public, max-age=31536000, immutable"
    assert r.headers.get("x-huo") == "1"


def test_codex_windows_tail_read_and_invalidation(tmp_path):
    sessions = tmp_path / "sessions" / "2026" / "12" / "16"
    sessions.mkdir(parents=True)
    log = sessions / "rollout.jsonl"
    pad = json.dumps({"type": "event_msg", "payload": {"blob": "x" * 500}}) + "\n"
    rl1 = json.dumps({
        "type": "event_msg",
        "timestamp": "2026-12-16T10:00:00Z",
        "payload": {
            "type": "token_count",
            "rate_limits": {
                "limit_id": "codex",
                "primary": {"used_percent": 15.0, "window_minutes": 300, "resets_at": 1_800_000_000},
                "secondary": {"used_percent": 8.0, "window_minutes": 10080, "resets_at": 1_800_500_000},
            },
        },
    }) + "\n"
    # Exceed 64 KiB chunk size so tail-reading exercises EOF chunking.
    log.write_text(pad * 300 + rl1, encoding="utf-8")
    w1 = {w.kind: w.used for w in quotas.codex_windows(tmp_path)}
    assert w1 == {"5h": 15.0, "week": 8.0}

    # Appending a newer reading updates mtime+size and invalidates the per-file cache.
    rl2 = json.dumps({
        "type": "event_msg",
        "timestamp": "2026-12-16T10:05:00Z",
        "payload": {
            "type": "token_count",
            "rate_limits": {
                "limit_id": "codex",
                "primary": {"used_percent": 42.0, "window_minutes": 300, "resets_at": 1_800_000_000},
                "secondary": {"used_percent": 19.0, "window_minutes": 10080, "resets_at": 1_800_500_000},
            },
        },
    }) + "\n"
    with log.open("a", encoding="utf-8") as fh:
        fh.write(rl2)
    w2 = {w.kind: w.used for w in quotas.codex_windows(tmp_path)}
    assert w2 == {"5h": 42.0, "week": 19.0}


def test_usage_collect_per_file_cache_invalidates_on_append(tmp_path):
    claude_home = tmp_path / "claude"
    codex_home = tmp_path / "codex"
    proj = claude_home / "projects" / "p"
    proj.mkdir(parents=True)
    log = proj / "s.jsonl"
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line1 = json.dumps({
        "timestamp": now_iso,
        "requestId": "r1",
        "message": {"id": "m1", "model": "claude-sonnet-4-6", "usage": {"input_tokens": 100, "output_tokens": 50}},
    }) + "\n"
    log.write_text(line1, encoding="utf-8")

    first = usage.collect(claude_home, codex_home, tmp_path / "missing.db", data_dir=tmp_path)
    second = usage.collect(claude_home, codex_home, tmp_path / "missing.db", data_dir=tmp_path)
    assert (first["new"], second["new"]) == (1, 0)
    assert usage_history.view(tmp_path)["total"].total == 150

    line2 = json.dumps({
        "timestamp": now_iso,
        "requestId": "r2",
        "message": {"id": "m2", "model": "claude-sonnet-4-6", "usage": {"input_tokens": 200, "output_tokens": 25}},
    }) + "\n"
    with log.open("a", encoding="utf-8") as fh:
        fh.write(line2)
    assert usage.collect(claude_home, codex_home, tmp_path / "missing.db", data_dir=tmp_path)["new"] == 1
    assert usage_history.view(tmp_path)["total"].total == 375


def test_task_store_log_tail_matches_full_read(tmp_path):
    store = TaskStore(tmp_path)
    lines = [f"line-{i:05d} " + ("x" * 120) for i in range(2500)]  # > 300 KiB across multiple 64 KiB chunks
    store.log_path("t1").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert store.log_tail("t1", 50) == "\n".join(lines[-50:])
    assert store.log_tail("t1", 200) == "\n".join(lines[-200:])
    assert store.log_tail("t1", 0) == ""
    assert store.log_tail("missing", 10) == ""


def test_worktree_cleanup_preview_caches_and_invalidates(tmp_path, monkeypatch):
    store = TaskStore(tmp_path)
    repos = LocalRepos("", "")
    cleanup = WorktreeCleanup(store, repos, [])
    calls = {"n": 0}

    def fake_prune(*args, **kwargs):
        calls["n"] += 1
        return iter([])

    monkeypatch.setattr("baton.worktree_cleanup.prune_task_worktrees", fake_prune)
    assert cleanup.preview(7) == (0, 0)
    assert cleanup.preview(7) == (0, 0)
    assert calls["n"] == 1

    # Changing preferences invalidates preview cache.
    cleanup.set_preferences(True, 14)
    assert cleanup.preview(14) == (0, 0)
    assert calls["n"] == 2

    # Saving a task bumps workspace_tasks revision and invalidates preview cache.
    store.save(Task(id="t1", repo="o/r", title="T", details="", agent="codex", where="local", created_at=time.time()))
    assert cleanup.preview(14) == (0, 0)
    assert calls["n"] == 3


def test_hub_load_skips_unchanged_pushed_at_and_refetches_changed(tmp_path):
    repo_list = [
        {"full_name": "o/a", "name": "a", "default_branch": "main", "private": False,
         "html_url": "https://github.com/o/a", "pushed_at": "2026-12-15T10:00:00Z", "archived": False, "fork": False},
        {"full_name": "o/b", "name": "b", "default_branch": "main", "private": False,
         "html_url": "https://github.com/o/b", "pushed_at": "2026-12-15T10:00:00Z", "archived": False, "fork": False},
    ]
    status_text = {
        "o/a": "---\nname: Repo A\nstatus: active\nupdated: 2026-12-15\n---\n## Next\n- [ ] Task A1\n",
        "o/b": "---\nname: Repo B\nstatus: active\nupdated: 2026-12-15\n---\n## Next\n- [ ] Task B1\n",
    }
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        calls.append(p)
        if p == "/user":
            return httpx.Response(200, json={"login": "o"})
        if p == "/user/repos":
            return httpx.Response(200, json=repo_list)
        if p.endswith("/contents/"):
            return httpx.Response(200, json=[{"name": "STATUS.md", "type": "file"}])
        if p.endswith("/contents/STATUS.md"):
            repo = "/".join(p.split("/")[2:4])
            return httpx.Response(200, text=status_text[repo])
        return httpx.Response(404)

    hub = Hub(Settings(github_token="tok", owner="o", data_dir=tmp_path))
    hub._client = lambda: httpx.AsyncClient(base_url="https://api.github.com", transport=httpx.MockTransport(handler))

    async def run():
        p1, err1 = await hub.load(force=True)
        assert not err1 and len(p1) == 2
        assert any("/repos/o/a/contents/STATUS.md" in c for c in calls)
        assert any("/repos/o/b/contents/STATUS.md" in c for c in calls)

        # Expire TTL; only o/b has a new pushed_at -> o/a must be reused without HTTP calls.
        calls.clear()
        repo_list[1]["pushed_at"] = "2026-12-16T08:00:00Z"
        status_text["o/b"] = "---\nname: Repo B Updated\nstatus: active\nupdated: 2026-12-16\n---\n## Next\n- [ ] Task B2\n"
        hub._cache = (time.monotonic() - 10_000.0, hub._cache[1], hub._cache[2])
        p2, err2 = await hub.load(force=False)
        assert not err2 and len(p2) == 2
        assert not any("/repos/o/a/" in c for c in calls)
        assert any("/repos/o/b/contents/STATUS.md" in c for c in calls)
        assert any(p.status.name == "Repo B Updated" for p in p2)

        # force=True must refetch everything regardless of pushed_at.
        calls.clear()
        await hub.load(force=True)
        assert any("/repos/o/a/contents/STATUS.md" in c for c in calls)
        assert any("/repos/o/b/contents/STATUS.md" in c for c in calls)

    asyncio.run(run())
