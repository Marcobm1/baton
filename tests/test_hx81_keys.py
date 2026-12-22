"""HX-81: the shortcuts: one list, changed by the owner, read by every script."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from baton import db, keys, web
from baton.config import Settings
from baton.i18n import STRINGS
from test_chat import csrf_of


@pytest.fixture
def app(tmp_path):
    return web.create_app(Settings(data_dir=tmp_path, self_update=False))


@pytest.fixture
def client(app):
    return TestClient(app)


def _put(client, **body):
    head = {"X-Baton-CSRF": csrf_of(client.get("/settings").text)}
    return client.post("/api/settings/keys", json=body, headers=head)


def test_no_two_things_come_with_the_same_press_and_all_have_a_name():
    seen: dict[str, str] = {}
    for name, one in keys.COMMANDS.items():
        assert one.group in keys.GROUPS and f"keys_{name}" in STRINGS["en"] and f"keys_{name}" in STRINGS["es"], name
        for press in one.keys:
            if one.group == "term":
                continue
            assert press not in seen, (name, seen.get(press))
            seen[press] = name
            assert one.fixed or keys._PRESS.fullmatch(press), press


@pytest.mark.parametrize(("press", "works"), [
    ("Ctrl+K", True), ("Alt+Shift+W", True), ("Ctrl+Alt+Shift+9", True), ("F5", True), ("Shift+F6", True), ("Ctrl+/", True), ("Ctrl+Shift++", True), ("Alt+Backquote", True),
    ("K", False), ("Shift+K", False), ("Ctrl+", False), ("Ctrl+k", False), ("Shift+Ctrl+K", False), ("Ctrl+KK", False), ("Enter", False), ("F13", False), ("Ctrl+ ", False), ("Ctrl+<b>", False), ("", False),
])
def test_what_is_a_press(press, works):
    assert bool(keys._PRESS.fullmatch(press)) is works


def test_a_change_holds_takes_it_from_the_other_and_goes_back(tmp_path):
    now = keys.Keys(tmp_path)
    assert now.put("model", ["Ctrl+Shift+Y"]) == [] and now.of("model") == ("Ctrl+Shift+Y",)
    assert now.put("model", ["Ctrl+K", "Alt+M"]) == ["jump"] and now.of("jump") == ()
    assert keys.Keys(tmp_path).of("model") == ("Ctrl+K", "Alt+M")                       # after a restart
    page = now.page()
    assert page["model"] == {"i": list(keys.COMMANDS).index("model"), "g": "write", "k": ["Ctrl+K", "Alt+M"], "o": 1} and page["send"]["f"] == 1 and "o" not in page["new"]
    # Going back takes back what was given away.
    assert now.reset("jump") == ["model"] and now.of("jump") == ("Ctrl+K",) and now.of("model") == ("Alt+M",)
    now.reset()
    assert db.meta_value(tmp_path, keys.KEPT) == "{}" and not any("o" in one for one in now.page().values())
    with pytest.raises(keys.Taken) as taken:
        now.put("model", ["Ctrl+Enter"])
    assert taken.value.by == "other"
    with pytest.raises(keys.Taken):
        now.put("model", ["Alt+3"])                                                    # the third of the list
    for wrong in (["K"], ["Ctrl+K"] * 1 + ["F1", "F2", "F3"], [None]):
        with pytest.raises(ValueError):
            now.put("model", wrong)
    with pytest.raises(KeyError):
        now.put("send", ["Ctrl+Y"])
    assert now.put("model", []) == [] and now.of("model") == ()                        # without keys


@pytest.mark.parametrize("kept", ["not json", "[]", '{"model": "Ctrl+K"}', '{"model": ["K"]}', '{"send": ["Ctrl+K"]}', '{"gone": ["Ctrl+K"]}'])
def test_something_else_in_its_place_is_as_if_nothing(tmp_path, kept):
    db.set_meta_value(tmp_path, keys.KEPT, kept)
    assert not any("o" in one for one in keys.Keys(tmp_path).page().values())


def test_the_pages_carry_it_and_the_settings_change_it(client):
    def carried(path):
        return json.loads(re.search(r'id="huo-keys"[^>]*>(.*?)</script>', client.get(path).text, re.S)[1])

    assert carried("/tasks")["jump"]["k"] == ["Ctrl+K"]
    done = _put(client, name="terminal", keys=["Ctrl+K"])
    assert done.status_code == 200 and done.json()["lost"] == ["Go to anything"] and carried("/chat")["terminal"]["k"] == ["Ctrl+K"]
    page = client.get("/settings").text
    assert 'id="key-terminal"' in page and "<kbd>Ctrl+K</kbd>" in page
    said = _put(client, name="terminal", keys=["Enter"])
    assert said.status_code == 400 and _put(client, name="terminal", keys=["Alt+Enter"]).json()["detail"] == "Those keys are of “Send and start another”, which does not change."
    assert _put(client, name="nothing", keys=["Ctrl+Y"]).status_code == 400 and _put(client, name="terminal").status_code == 400
    assert client.post("/api/settings/keys", json={"reset": True}).status_code == 403
    assert _put(client, reset=True).status_code == 200 and carried("/")["terminal"]["k"] == ["Ctrl+J"]
    assert client.get("/api/workspace-search?q=dictation").json()["settings"] == []
    assert client.get("/api/workspace-search?q=archive it").json()["settings"][0]["href"] == "/settings#key-archive"
