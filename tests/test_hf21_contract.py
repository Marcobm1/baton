"""HF-21. Exercise lineage through the disposable details and turn endpoints."""

import pytest

from hf04_server import pilot_server
from test_hf17_contract import _request
from test_hf18_contract import _A, _B, _LIST, _body, _get, _perform, _post, workspace  # noqa: F401


_DETAILS = "/api/pilot-details/"


def _version(view):
    row, = [r for r in view["relations"] if r["id"] == "version-" + view["branch"]]
    assert row["lineage"]["branch"] == view["branch"]
    return row


def test_task_history_preserves_the_pending_question_and_parent_scope(tmp_path):
    with pilot_server(tmp_path) as base:
        details = _get(base, _DETAILS + "pilot-a")
        workers = {w["id"]: w for w in details["workers"]}
        assert len(details["workers"]) == len(workers) == 5
        assert (details["added"], details["removed"], len(details["pulls"])) == (158, 48, 4)
        for ident, status in (("pilot-access", "waiting"), ("pilot-review", "done")):
            child = workers[ident]
            assert child["status"] == status
            assert child["lineage"] == {
                "kind": "worker", "execution": status, "report": "available",
                "messages": [{"role": "user", "text": child["request"]},
                             {"role": "assistant", "text": child["summary"]}],
            }
        assert workers["pilot-access"]["decision"] == "Approve the updated mobile snapshots?"
        assert not workers["pilot-review"]["decision"]
        queued, = _get(base, _DETAILS + "pilot-b")["workers"]
        assert queued["id"] == "pilot-notes" and queued["status"] == "queued"
        assert queued["lineage"] == {
            "kind": "worker", "execution": "queued", "report": "pending",
            "messages": [{"role": "user", "text": queued["request"]}],
        }
        assert _request(base, _DETAILS + "pilot-a", data={"approve": "pilot-access"})[0] == 405
        assert _request(base, _A)[0] == 404


def test_helper_stop_keeps_its_history_and_does_not_stop_the_parent(workspace):  # noqa: F811
    base, _, turns = workspace
    assert _get(base, _A)["relations"] == []
    parent = _perform(base, "send", "Private parent prompt", "local")
    view = _perform(base, "helper", "Check the layout")
    helper, = view["relations"]
    ident = view["helpers"][0]["id"]
    assert helper["id"] == ident and helper["status"] == "working"
    assert helper["agent"] == helper["model"] == helper["decision"] == helper["summary"] == ""
    assert helper["pull"] is None and helper["added"] == helper["removed"] == 0
    assert helper["lineage"] == {
        "kind": "helper", "execution": "running", "report": "pending",
        "messages": [{"role": "user", "text": "Check the layout"}],
    }
    assert not _get(base, _B)["relations"]
    turns.write = False
    assert _post(base, view, _body(view, "stopHelper", target=ident)) == 403
    turns.write = True
    assert _post(base, view, _body(view, "stopHelper", target="pilot-access")) == 409
    stopped = _perform(base, "stopHelper", target=ident)
    assert stopped["busy"] and stopped["chat"] == parent["chat"] and not stopped["helpers"]
    ended, = stopped["relations"]
    assert ended == {**helper, "status": "stopped",
                     "lineage": {**helper["lineage"], "execution": "stopped", "report": "none"}}
    assert _post(base, stopped, _body(stopped, "stopHelper", target=ident)) == 409


@pytest.mark.parametrize("outcome,status,result", [
    ("failed", "failed", "The check failed."), ("completed", "done", ""),
    ("completed", "done", "The check passed."),
])
def test_helper_result_and_execution_are_independent(workspace, outcome, status, result):  # noqa: F811
    base, _, turns = workspace
    view = _perform(base, "helper", "Check focus")
    ident = view["helpers"][0]["id"]
    turns.finish_helper("pilot-a", ident, outcome, result)
    ended = _get(base, _A)
    assert ended["revision"] > view["revision"] and not ended["helpers"]
    helper, = ended["relations"]
    assert helper["id"] == ident and helper["summary"] == result
    assert helper["status"] == helper["lineage"]["execution"] == status
    assert helper["lineage"]["report"] == ("available" if result else "none")
    messages = [{"role": "user", "text": "Check focus"}]
    if result:
        messages.append({"role": "assistant", "text": result})
    assert helper["lineage"]["messages"] == messages


def test_handoff_only_shows_the_reviewed_note_and_current_version_history(workspace):  # noqa: F811
    base, _, turns = workspace
    _perform(base, "send", "Original prompt", "local")
    turns.finish("pilot-a", "Private parent answer")
    original = _perform(base, "helper", "Original helper")
    view = _perform(base, "handoff", "  Reviewed\r\nnote  ", "claude-code")
    child = _version(view)
    assert len(view["relations"]) == 1 and not view["helpers"]
    assert child["status"] == "idle" and child["agent"] == view["owner"] == "claude-code"
    assert child["request"] == "Reviewed\nnote" and child["summary"] == ""
    assert child["lineage"] == {
        "kind": "handoff", "from": "codex", "to": "claude-code", "branch": view["branch"],
        "execution": "idle", "report": "none",
        "messages": [{"role": "user", "text": "Reviewed\nnote"}],
    }
    ident = original["helpers"][0]["id"]
    assert _post(base, view, _body(view, "stopHelper", target=ident)) == 409
    active = _perform(base, "send", "New question")
    assert _version(active)["lineage"]["execution"] == "running"
    assert _post(base, active, _body(active, "switch", target="main")) == 409
    assert _version(_perform(base, "stop"))["lineage"]["execution"] == "stopped"
    _perform(base, "resume")
    turns.finish("pilot-a", "New answer")
    completed = _version(_get(base, _A))
    assert completed["status"] == "idle" and completed["lineage"]["report"] == "none"
    assert completed["lineage"]["messages"][-1] == {"role": "assistant", "text": "New answer"}
    restored = _perform(base, "switch", target="main")
    helper, hidden = restored["relations"]
    assert helper == original["relations"][0]
    assert hidden == {**completed, "request": "", "lineage": {**completed["lineage"], "messages": []}}
    assert not _get(base, _B)["relations"]
    assert _version(_perform(base, "switch", target=view["branch"])) == completed


def test_fork_and_rewind_follow_the_selected_history_boundary(workspace):  # noqa: F811
    base, _, turns = workspace
    fork = _perform(base, "fork")
    _perform(base, "send", "Fork only")
    turns.finish("pilot-a", "Fork answer")

    def check_history(action, view):
        row = _version(view)
        lineage = row["lineage"]
        assert lineage["kind"] == action and lineage["from"] == lineage["to"] == "codex"
        assert lineage["execution"] == row["status"] == "idle"
        assert lineage["report"] == "none" and not row["request"] and not row["summary"]
        history = _get(base, _LIST + "/pilot-a")
        assert history["pilot_branch"] == lineage["branch"]
        assert lineage["messages"] == [{"role": m["role"], "text": m["content"]} for m in history["messages"]]
        assert len(lineage["messages"]) == 48
        assert (lineage["messages"][-1]["text"] == "Fork answer") == (action == "fork")
        other, = [r for r in view["relations"] if r["id"] != row["id"]]
        assert not other["lineage"]["messages"] and not other["request"] and not other["summary"]

    check_history("rewind", _perform(base, "rewind"))
    check_history("fork", _perform(base, "switch", target=fork["branch"]))
