"""GN-64: STATUS.md stays small; finished tasks and old decisions live in docs/ archives."""

from __future__ import annotations

from baton import status as status_mod
from baton import task_map
from baton.__main__ import main
from baton.status_compact import CAPS, compact, compact_file, section_warnings

STATUS = """---
name: Demo
status: active
priority: high
updated: 2026-11-30
---

## Done recently
{done}- Earlier work: [docs/history.md](docs/history.md).

## Next
### API (AP)
- [x] [AP-01] 2026-11-20 Define endpoints
  Long description of finished work.
  - [x] Draft spec
- [ ] [AP-02] Implement handlers (after: AP-01)
  Handlers for /tasks.
### Docs (DO)
- [x] [DO-01] 2026-11-21 Write the README
- [ ] [DO-02] Write the guide (after: DO-01, AP-02)

### Old (OL)
- [x] [OL-01] 2026-11-01 Something finished

## Blockers
- None

## Decisions
{decisions}
## Log
{log}"""


def _status(done=3, decisions=3, log=3):
    return STATUS.format(
        done="".join(f"- 2026-11-{30 - i:02d}: done {i}\n" for i in range(done)),
        decisions="".join(f"- 2026-11-{30 - i:02d}: decision {i} ([doc](docs/x.md))\n" for i in range(decisions)),
        log="".join(f"- 2026-11-{30 - i:02d} (test): log {i}\n" for i in range(log)),
    )


def test_compact_moves_finished_tasks_to_the_archive_by_group():
    result = compact(_status(), {}, today="2026-11-30")
    text = result.status
    assert result.moved["next"] == 3
    assert "[AP-01]" not in text and "[DO-01]" not in text and "[OL-01]" not in text
    assert "- [ ] [AP-02] Implement handlers (after: AP-01)\n  Handlers for /tasks." in text
    # A group left empty by this run disappears; the others keep their heading.
    assert "### Old (OL)" not in text and "### Docs (DO)" in text
    archive = result.files[status_mod.TASKS_ARCHIVE]
    assert archive.startswith("# Finished tasks")
    assert "### API (AP)\n- [x] [AP-01] 2026-11-20 Define endpoints\n  Long description of finished work.\n" \
           "  - [x] Draft spec\n" in archive
    assert "### Old (OL)\n- [x] [OL-01]" in archive
    # STATUS.md links the archive, which is also how Baton knows to read it.
    assert "[docs/tasks-done.md](docs/tasks-done.md)" in text and status_mod.uses_archive(text)
    # The map still parses and the next section keeps its blank line.
    assert "\n\n## Blockers" in text
    parsed = task_map.parse_status_map(text, archived=status_mod.archived_tasks(archive)[0])
    assert [t.id for t in parsed.tasks] == ["AP-02", "DO-02"] and not parsed.problems


def test_compact_appends_to_an_existing_archive_group():
    existing = "# Finished tasks\n\nIntro.\n\n### API (AP)\n- [x] [AP-00] 2026-11-01 Old\n\n### Docs (DO)\n- [x] [DO-00] x\n"
    result = compact(_status(), {status_mod.TASKS_ARCHIVE: existing}, today="2026-11-30")
    archive = result.files[status_mod.TASKS_ARCHIVE]
    assert "### API (AP)\n- [x] [AP-00] 2026-11-01 Old\n- [x] [AP-01]" in archive
    assert archive.count("### API (AP)") == 1
    assert "- [x] [DO-00] x\n- [x] [DO-01]" in archive
    assert archive.rstrip().endswith("- [x] [OL-01] 2026-11-01 Something finished")


def test_compact_caps_decisions_done_recently_and_log():
    text = _status(done=CAPS["done recently"] + 2, decisions=CAPS["decisions"] + 3, log=CAPS["log"] + 1)
    result = compact(text, {status_mod.DECISIONS_ARCHIVE: "# Decisions\n\nIntro.\n\n- 2026-01-01: oldest\n"},
                     today="2026-11-30")
    out = result.status
    assert result.moved == {"next": 3, "done recently": 2, "decisions": 3, "log": 1}
    # The newest stay (lists are newest first); the pointer line never counts or moves.
    assert f"decision {CAPS['decisions'] - 1} " in out and f"decision {CAPS['decisions']} " not in out
    assert "- Earlier work: [docs/history.md](docs/history.md)." in out
    decisions = result.files[status_mod.DECISIONS_ARCHIVE]
    assert decisions.index(f"decision {CAPS['decisions']} ") < decisions.index("oldest")
    history = result.files[status_mod.HISTORY_ARCHIVE]
    assert "## Archived from STATUS.md on 2026-11-30 (baton status compact)" in history
    assert f"done {CAPS['done recently'] + 1}" in history and f"log {CAPS['log']}" in history
    assert section_warnings(out) == []
    # A second run has nothing left to move.
    again = compact(out, result.files, today="2026-11-30")
    assert not again.changed and again.status == out


def test_section_warnings_name_the_section_and_its_cap():
    text = _status(decisions=CAPS["decisions"] + 1, log=CAPS["log"] + 2)
    text = text.replace("## Blockers", "".join(f"- [x] [AP-{i + 10}] t\n" for i in range(CAPS["next"])) + "\n## Blockers")
    warnings = section_warnings(text)
    assert any(w.startswith(f"Next: {CAPS['next'] + 3} finished tasks") for w in warnings)
    assert any(w.startswith(f"Decisions: {CAPS['decisions'] + 1} entries") for w in warnings)
    assert any(w.startswith(f"Log: {CAPS['log'] + 2} entries") for w in warnings)


def test_archived_tasks_count_toward_progress():
    result = compact(_status(), {}, today="2026-11-30")
    archive = result.files[status_mod.TASKS_ARCHIVE]
    before = status_mod.parse(_status())
    after = status_mod.parse(result.status, archive=archive)
    assert (after.tasks_done, after.tasks_total, after.progress) == (before.tasks_done, before.tasks_total, 60)
    assert after.archived_ids == {"AP-01", "DO-01", "OL-01"}
    assert status_mod.parse(result.status).tasks_total == 2   # without the archive only open tasks count


def test_dependencies_on_archived_tasks_are_satisfied_and_kept():
    result = compact(_status(), {}, today="2026-11-30")
    archived = status_mod.archived_tasks(result.files[status_mod.TASKS_ARCHIVE])[0]
    source = result.status

    # Without the archive, AP-01 is unknown; with it, a finished prerequisite.
    assert "AP-02 depends on unknown task AP-01" in task_map.parse_status_map(source).problems
    parsed = task_map.parse_status_map(source, archived=archived)
    ap02 = next(t for t in parsed.tasks if t.id == "AP-02")
    assert ap02.deps == [] and ap02.done_deps == ["AP-01"]

    # It can be launched at once, and a chain stops at the archive.
    items = task_map.execution_items(source, "(Marco)", archived)
    assert [t.id for t in task_map.execution_order(items, "DO-02")] == ["AP-02", "DO-02"]

    # Saving the map from the browser keeps "(after: AP-01)" in the text.
    payload = parsed.to_dict()
    groups, tasks = task_map.validate_map_payload(payload["groups"], payload["tasks"], archived=archived)
    out = task_map.apply_map_to_source(source, groups, tasks, today="2026-11-30")
    assert "- [ ] [AP-02] Implement handlers (after: AP-01)" in out
    assert "- [ ] [DO-02] Write the guide (after: DO-01, AP-02)" not in out  # live deps first
    assert "- [ ] [DO-02] Write the guide (after: AP-02, DO-01)" in out
    # A strict Markdown edit accepts the archived reference too.
    md = task_map.next_markdown(source)
    assert task_map.parse_status_map(md, strict=True, archived=archived).tasks[0].done_deps == ["AP-01"]


def test_archive_path_sits_next_to_the_status_file():
    assert status_mod.archive_path("STATUS.md") == "docs/tasks-done.md"
    assert status_mod.archive_path("projects/web/STATUS.md") == "projects/web/docs/tasks-done.md"


def test_cli_compact_writes_archives_and_dry_run_writes_nothing(tmp_path, capsys):
    path = tmp_path / "STATUS.md"
    path.write_text(_status(log=CAPS["log"] + 1), encoding="utf-8")
    assert main(["status", "compact", str(path), "--dry-run"]) == 0
    assert "would move" in capsys.readouterr().out and not (tmp_path / "docs").exists()

    assert main(["status", "compact", str(path)]) == 0
    out = capsys.readouterr().out
    assert "moved 3 from Next, 1 from Log" in out
    assert (tmp_path / "docs" / "tasks-done.md").exists() and (tmp_path / "docs" / "history.md").exists()
    assert "[AP-01]" not in path.read_text(encoding="utf-8")

    assert main(["status", "compact", str(path)]) == 0
    assert "nothing passes the caps" in capsys.readouterr().out


def test_hub_reads_the_archive_only_when_status_links_it(tmp_path):
    import asyncio

    import httpx

    from baton.config import Settings
    from baton.github import Hub

    compacted = compact(_status(), {}, today="2026-11-30")
    files = {"STATUS.md": compacted.status, "docs/tasks-done.md": compacted.files[status_mod.TASKS_ARCHIVE],
             "projects/web/STATUS.md": _status()}
    asked = []

    def handler(request):
        path = request.url.path.split("/contents/", 1)[1]
        asked.append(path)
        if path == "":
            return httpx.Response(200, json=[{"name": "STATUS.md", "type": "file"},
                                             {"name": "projects", "type": "dir"}])
        if path == "projects":
            return httpx.Response(200, json=[{"name": "web", "type": "dir"}])
        return httpx.Response(200, text=files[path]) if path in files else httpx.Response(404)

    hub = Hub(Settings(github_token="t", owner="x", data_dir=tmp_path, codex_home=tmp_path))
    repo = {"full_name": "x/demo", "name": "demo", "default_branch": "main", "html_url": "https://github.com/x/demo"}

    async def load():
        async with httpx.AsyncClient(base_url="https://api.github.com",
                                     transport=httpx.MockTransport(handler)) as client:
            return await hub._projects_in(client, repo)

    root, web = asyncio.run(load())
    assert root.status.archived_ids == {"AP-01", "DO-01", "OL-01"} and root.status.progress == 60
    assert web.status.archived_done == 0
    assert "docs/tasks-done.md" in asked and "projects/web/docs/tasks-done.md" not in asked
