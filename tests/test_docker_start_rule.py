"""Every task prompt tells the agent how to start Docker without killing it later.

Docker Desktop started from inside an agent's process tree dies when Baton closes
the agent's Job Object, and the next start fails on stale sockets (2026-12-03 and
2026-12-04). See docs/docker-start.md.
"""

from baton.agents import DOCKER_RULE, build_folder_prompt, build_prompt
from baton.task_store import Task


def _task(**kw) -> Task:
    base = dict(id="t1", repo="Marcobm1/demo", title="Demo", details="", agent="codex",
                where="local", created_at=0.0, branch="baton/t1", base="main")
    base.update(kw)
    return Task(**base)


def test_repo_prompt_has_the_docker_rule():
    prompt = build_prompt(_task())
    assert DOCKER_RULE in prompt
    assert 'schtasks /run /tn "Docker Desktop"' in prompt


def test_folder_prompt_has_the_docker_rule(tmp_path):
    prompt = build_folder_prompt(_task(repo="folder:demo"), tmp_path)
    assert DOCKER_RULE in prompt


def test_rule_forbids_starting_docker_directly():
    assert "never start Docker Desktop yourself" in DOCKER_RULE
    assert "do not rename or delete" in DOCKER_RULE
