"""CH-10: the local harness takes its tools from a registry."""

import pytest

from baton import local_harness
from baton.local_harness import TOOLS, ToolError
from baton.tool_registry import ASKS_ALWAYS, Tool, ToolContext, ToolRegistry

ALWAYS = ["web_search", "fetch_url", "get_datetime", "calculate", "update_plan", "step_for_you"]
WITH_FOLDER = ["list_files", "read_file", "search_files", "write_file", "run_command"]


def test_the_built_in_tools_keep_their_order_and_need_a_folder_where_they_did():
    assert TOOLS.names() == ALWAYS + WITH_FOLDER
    assert [t.name for t in TOOLS.available(has_workspace=False)] == ALWAYS
    names = [s["function"]["name"] for s in local_harness.tool_schemas(has_workspace=True)]
    assert names == ALWAYS + WITH_FOLDER
    for name in WITH_FOLDER:
        assert TOOLS.get(name).needs_workspace
    # What the model receives has the shape llama-server expects.
    schema = TOOLS.get("read_file").schema()
    assert schema["type"] == "function" and schema["function"]["parameters"]["required"] == ["path"]
    assert set(schema["function"]["parameters"]["properties"]) == {"path", "start_line", "max_lines"}
    # A tool without arguments sends no "required" key, as before.
    assert TOOLS.get("get_datetime").schema()["function"]["parameters"] == {"type": "object", "properties": {}}


def test_everything_that_changes_the_machine_asks_first():
    for tool in TOOLS.available(has_workspace=True):
        if tool.risk in ASKS_ALWAYS:
            assert tool.confirm is not None, tool.name
    assert {t.name for t in TOOLS.available(has_workspace=True) if t.risk in ASKS_ALWAYS} == {"write_file", "run_command"}
    assert {t.name: t.risk for t in TOOLS.available(has_workspace=False)} == {
        "web_search": "network", "fetch_url": "network", "get_datetime": "read", "calculate": "read",
        "update_plan": "read", "step_for_you": "read"}


def test_titles_and_kinds_come_from_the_registry():
    assert local_harness._tool_title("web_search", {"query": "q" * 200}) == "web_search: " + "q" * 80
    assert local_harness._tool_title("list_files", {}) == "list_files: ."
    assert local_harness._tool_title("get_datetime", {}) == "get_datetime"
    assert local_harness._tool_title("made_up", {"x": 1}) == "made_up"
    assert local_harness._tool_kind("run_command") == "execute" and local_harness._tool_kind("made_up") == "tool"
    with pytest.raises(ToolError, match="Unknown tool 'made_up'"):
        local_harness._dispatch_tool("made_up", {}, run=None, manager=None)
    assert local_harness._dispatch_tool("calculate", {"expression": "6*7"}, run=None, manager=None) == "6*7 = 42"


def test_a_new_tool_is_one_decorated_function():
    tools = ToolRegistry()

    @tools.tool(
        name="shout", kind="utility", risk="read", description="Upper-case a word.",
        parameters={"word": {"type": "string", "description": "The word."}}, required=["word"], title_from="word",
    )
    def shout(args, ctx):
        return str(args.get("word") or "").upper()

    tool = tools.get("shout")
    assert tool.schema()["function"] == {
        "name": "shout", "description": "Upper-case a word.",
        "parameters": {"type": "object", "properties": {"word": {"type": "string", "description": "The word."}},
                       "required": ["word"]}}
    assert tool.describe({"word": "hola"}) == "shout: hola"
    assert tool.handler({"word": "hola"}, ToolContext(run=None, manager=None)) == "HOLA"
    assert shout({"word": "x"}, None) == "X"          # the function is still an ordinary function


def test_the_registry_refuses_a_tool_that_could_skip_the_owner():
    tools = ToolRegistry()

    def nothing(args, ctx):
        return ""

    for risk in ASKS_ALWAYS:
        with pytest.raises(ValueError, match="must have a confirm step"):
            tools.add(Tool(name=f"bad_{risk}", description="", handler=nothing, risk=risk))
    with pytest.raises(ValueError, match="risk must be one of"):
        tools.add(Tool(name="odd", description="", handler=nothing, risk="anything"))
    with pytest.raises(ValueError, match="are not in its parameters"):
        tools.add(Tool(name="typo", description="", handler=nothing, required=("missing",)))
    tools.add(Tool(name="fine", description="", handler=nothing))
    with pytest.raises(ValueError, match="already registered"):
        tools.add(Tool(name="fine", description="", handler=nothing))
    assert tools.names() == ["fine"]
