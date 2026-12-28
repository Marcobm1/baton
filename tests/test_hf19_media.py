"""Exercise file receipt binding through the disposable Huo turn routes."""

from hashlib import sha256

import pytest

from test_hf18_contract import _A, _B, _LIST, _body, _get, _perform, _post, workspace  # noqa: F401


def _file(view, action="send"):
    return {**_body(view, action, "[notes.md]"), "files": [{"name": "notes.md", "data": "YWJj"}]}


def test_file_receipts_never_cross_threads_or_disclose_contents(workspace):  # noqa: F811
    base, _, turns = workspace
    view = _get(base, _A)
    send = _file(view)
    assert _post(base, view, send) == _post(base, view, send) == 200
    assert _post(base, view, {**send, "files": [{"name": "notes.md", "data": "YmNk"}]}) == 409
    assert turns.accepted[0]["files"] == [{"name": "notes.md", "digest": sha256(b"abc").hexdigest()}]
    current = _get(base, _A)
    queued = _file(current, "queue")
    assert _post(base, current, queued) == 200
    assert _get(base, _A)["queue"][0]["attachment_id"] == queued["once"]
    turns.finish("pilot-a", "Checked")
    history = _get(base, _LIST + "/pilot-a")["messages"]
    assert [m["attachment_id"] for m in history if "attachment_id" in m] == [send["once"], queued["once"]]
    assert not any("files" in m for m in history)
    assert not any("attachment_id" in m for m in _get(base, _LIST + "/pilot-b")["messages"])
    assert not _get(base, _B)["queue"]
    turns.finish("pilot-a", "Done")
    _perform(base, "handoff", "Only a note", "claude-code")
    assert not any("attachment_id" in m for m in _get(base, _LIST + "/pilot-a")["messages"])


@pytest.mark.parametrize("files", [[], [{"name": "../x", "data": ""}], [{"name": "x", "data": "!"}],
                                   [{"name": "x", "data": "", "path": "x"}], [{"name": "x", "data": ""}] * 11])
def test_bad_files_never_launch(workspace, files):  # noqa: F811
    base, _, turns = workspace
    view = _get(base, _A)
    assert _post(base, view, {**_file(view), "files": files}) == 400
    assert _post(base, view, _file(view, "helper")) == 400
    assert not turns.accepted


def test_file_delivery_rechecks_permissions_and_revision(workspace):  # noqa: F811
    base, _, turns = workspace
    view = _get(base, _A)
    send = _file(view)
    turns.write = False
    assert _post(base, view, send) == 403
    turns.write = True
    _perform(base, "fork")
    assert _post(base, view, send) == 409
    assert [r["action"] for r in turns.accepted] == ["fork"]
