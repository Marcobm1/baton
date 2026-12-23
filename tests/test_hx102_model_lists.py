"""HX-102: the first page after a start does not wait for the agents to say which models they have."""

from __future__ import annotations

import json
import sys
import threading
import time

import pytest

from baton import agents, db, model_lists, task_models, web
from baton.config import Settings
from test_agents_phase2 import _wait

CODEX = {"gpt-x": {"label": "GPT X", "efforts": ["low", "high"], "fast": True}}
OPEN = ["zen/one", "zen/two"]


def _app(tmp_path):
    return web.create_app(Settings(data_dir=tmp_path, self_update=False))


def _again():
    """As if Huo had just started: nothing in memory."""
    task_models._cache.clear()
    agents._models_cache = None


def _program(tmp_path, monkeypatch, name, said, wait=None):
    """A program that prints `said`; it waits for the file `wait` to be there."""
    script = tmp_path / f"{name}.py"
    script.write_text(f"import pathlib, time\nwhile {str(wait)!r} != 'None' and not pathlib.Path({str(wait)!r}).exists(): time.sleep(.02)\nprint({said!r})\n", encoding="utf-8")
    run = __import__("subprocess").run
    for module in (task_models, agents):
        monkeypatch.setattr(module.subprocess, "run", lambda argv, **how: run([sys.executable, str(script)] if argv[0] == name else argv, **how))


def test_a_start_shows_the_lists_of_the_last_time_and_reads_them_again_behind(tmp_path, monkeypatch):
    ctx = _app(tmp_path).state.ctx
    model_lists.keep("codex", CODEX)
    model_lists.keep("opencode", OPEN)
    _again()
    ready = tmp_path / "ready"
    monkeypatch.setattr(agents, "find_opencode", lambda: "opencode")
    _program(tmp_path, monkeypatch, "opencode", "zen/three", ready)
    ctx = _app(tmp_path).state.ctx
    assert ctx.offered_opencode() == OPEN and ctx.offered_opencode() == OPEN          # at once, while the program still thinks
    assert list(ctx.offered("codex")) == ["gpt-x"] and ctx.offered("codex")["gpt-x"]["efforts"] == ["low", "high"]
    ready.touch()
    _wait(lambda: agents.opencode_models() == ["zen/three"])
    assert json.loads(db.meta_value(tmp_path, model_lists.KEY))["opencode"] == ["zen/three"]       # for the next start


def test_the_first_time_of_all_it_asks_and_keeps_what_it_is_told(tmp_path, monkeypatch):
    _app(tmp_path)
    monkeypatch.setattr(agents, "find_opencode", lambda: "opencode")
    _program(tmp_path, monkeypatch, "opencode", "zen/one\nnot a model\nzen/two")
    assert agents.opencode_models() == OPEN
    _again()
    _app(tmp_path)
    assert agents.cached_opencode_models() == OPEN


def test_a_program_that_does_not_answer_leaves_the_list_of_before(tmp_path, monkeypatch):
    _app(tmp_path)
    model_lists.keep("opencode", OPEN)
    agents._models_cache = (0.0, OPEN)
    monkeypatch.setattr(agents, "find_opencode", lambda: None)
    assert agents.opencode_models() == OPEN
    _wait(lambda: not agents._models_due.locked())
    assert agents.opencode_models() == OPEN == agents.renew_opencode_models()
    model_lists.keep("opencode", [])
    assert model_lists.begin(tmp_path) == {"opencode": OPEN}


def test_only_one_reads_it_again(tmp_path, monkeypatch):
    began, go = [], threading.Event()
    monkeypatch.setattr(agents, "renew_opencode_models", lambda: began.append(1) or go.wait(10))
    monkeypatch.setattr(agents, "_models_cache", (time.time() - 601, OPEN))
    assert [agents.opencode_models() for _ in range(5)] == [OPEN] * 5
    _wait(lambda: began)
    assert len(began) == 1
    go.set()
    _wait(lambda: not agents._models_due.locked())


@pytest.mark.parametrize("raw", ["", "not json", "[]", '{"codex": ["x"], "opencode": {"a": 1}}', '{"codex": {"<b>": {"label": "x"}, "ok": 3}, "opencode": ["-x", 4]}'])
def test_what_was_kept_and_has_not_the_shape_of_a_list_is_left_out(tmp_path, raw):
    db.set_meta_value(tmp_path, model_lists.KEY, raw)
    assert model_lists.begin(tmp_path) == {}
