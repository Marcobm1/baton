"""A folded timeline, file navigation and the same reading position after the side panel."""

from contextlib import closing

import pytest

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401


def timeline(site):
    base, history = site
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", folder_key="scratch",
                                title="Vista previa del proyecto")["id"]
    history.append_message(tid, "user", "Ajusta el tiempo de espera de la vista previa y comprueba los cambios.")
    old = ["[preview]", "timeout = 5", "retry = true", *[f"option_{n} = true" for n in range(50)],
           "[worker]", "timeout = 3", "retry = true"]
    tools = [{"id": str(i), "kind": "read", "title": f"src/utils/helper_{i}.py",
              "status": "completed", "output": "Only after expansion\n" * 300} for i in range(12)]
    tools.extend([{"id": "edit", "kind": "edit", "title": "Actualizar la configuración", "status": "completed",
                   "diffs": [{"path": "config/settings.toml", "old": "\n".join(old),
                              "new": "\n".join(old).replace("timeout = 5", "timeout = 10").replace("timeout = 3", "timeout = 8")}]},
                  {"id": "test", "kind": "execute", "title": "pytest -q", "status": "completed",
                   "output": "test_preview.py     passed\n" * 250 + "250 passed"}])
    history.append_message(tid, "assistant", "La vista previa espera **10 segundos** y el proceso de fondo espera **8 segundos**."
                           "\n\nLas 250 pruebas han pasado.", tools=tools)
    return f"{base}/chat?agent=codex&thread={tid}"


def resolve_files(page):
    page.route("**/api/agent-health?*", lambda r: r.fulfill(json={"state": ""}))
    page.route("**/api/workbench/said?*", lambda r: r.fulfill(json={"found": {
        "config/settings.toml": {"path": "config/settings.toml", "line": 0}}}))


@pytest.mark.parametrize("width,theme", [(390, "dark"), (1440, "light")])
def test_changes_from_the_fold_and_back(chromium, server, tmp_path, width, theme):  # noqa: F811
    folder = tmp_path / "scratch" / "config"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.toml").write_text("[preview]\ntimeout = 10\n", encoding="utf-8")
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": width, "height": 844}, color_scheme=theme,
                                     reduced_motion="reduce")) as context:
        page = context.new_page()
        resolve_files(page)
        requests = []
        page.on("request", lambda r: requests.append(r.url) if "/api/workbench/file?" in r.url else None)
        page.goto(timeline(server))
        jump = page.locator(".ag-turn-changes")
        expect(jump).to_contain_text("1 archivo")
        expect(jump).to_contain_text("+2")
        assert not requests and not page.locator(".ag-tool-body").count()
        jump.press("Enter")
        expect(page.locator(".ag-diff-row.add")).to_have_count(2)
        assert not requests and page.locator(".ag-tool-body").count() == 1
        path = page.locator(".ag-path.is-said-file")
        expect(path).to_be_visible()
        assert path.evaluate("""node => {
            const icon = node.querySelector("svg").getBoundingClientRect();
            const r = document.createRange();
            r.selectNodeContents(node.lastChild);
            return icon.right <= r.getBoundingClientRect().left;
        }""")
        nav = page.locator(".ag-change-nav")
        nav.get_by_role("button", name="Cambio siguiente").press("Enter")
        expect(nav).to_contain_text("2/2")
        expect(page.locator(".ag-diff-row.is-current")).to_contain_text("timeout = 3")
        nav.get_by_role("button", name="Cambio anterior").click()
        expect(nav).to_contain_text("1/2")
        path.focus()
        height = path.bounding_box()["y"]
        path.press("Enter")
        panel = page.locator("[data-workbench]")
        expect(panel).to_be_visible()
        expect(panel).to_contain_text("timeout")
        assert len(requests) == 1
        panel.locator(".wb-head > button").last.click()
        expect(path).to_be_focused()
        assert abs(height - path.bounding_box()["y"]) <= 2
        page.locator(".ag-tool-group > summary").click()
        assert page.locator(".ag-tool-body").count() == 1
        read = page.locator(".ag-tool-group .ag-tool > summary").first
        expect(read).to_be_visible()
        read.focus()
        expect(read).to_be_focused()
        read.press("Enter")
        expect(page.locator(".ag-tool-group pre")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@pytest.mark.parametrize("follow", [True, False])
def test_live_log_follows_only_at_the_edge(chromium, server, follow):  # noqa: F811
    browser, _ = chromium
    with closing(browser.new_context()) as context:
        page = context.new_page()
        page.goto(server[0] + "/chat?agent=codex")
        assert page.evaluate("""follow => {
          BatonChat.setKeepTop(!follow);
          const root = document.querySelector("[data-log]");
          document.querySelector("[data-empty]").hidden = true;
          const view = BatonChat.createToolsView(root, {T:BatonChat.strings});
          const event = {id:"cmd", kind:"execute", status:"in_progress", title:"pytest", output:"pass\\n".repeat(900)};
          const card = view.onTool(event);
          if (card.querySelector("pre")) return false;
          card.open = true;
          view.onTool(event);
          const pre = card.querySelector("pre");
          pre.scrollTop = follow ? pre.scrollHeight : 48;
          const before = pre.scrollTop;
          view.onTool({...event, output:event.output + "more\\n".repeat(100)});
          const after = card.querySelector("pre");
          return follow ? after.scrollTop > before && after.scrollHeight - after.scrollTop - after.clientHeight <= 1 :
            after.scrollTop === before;
        }""", follow)


@pytest.mark.parametrize("from_top", [True, False])
def test_stream_keeps_the_chosen_reading_position(chromium, server, from_top):  # noqa: F811
    with closing(chromium[0].new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        page.goto(server[0] + "/chat?agent=codex")
        assert page.evaluate("""fromTop => {
          BatonChat.setKeepTop(fromTop);
          const sc = document.createElement("section"), log = document.createElement("div");
          sc.style.cssText = "width:360px;height:250px;overflow:auto;overflow-anchor:none";
          document.body.append(sc);
          sc.append(log);
          const ask = document.createElement("p");
          ask.style.cssText = "margin:0;padding:0;height:20px";
          ask.textContent = "Compare these files";
          log.style.paddingTop = "500px";
          log.append(ask);
          const scroll = BatonChat.createScroller(null, sc);
          scroll.sent(ask);
          const view = BatonChat.createToolsView(log, {T:BatonChat.strings});
          const start = sc.scrollTop;
          for (let i = 0; i < 160; i++) {
            view.onTool({id:"r" + i, kind:"read", status:"completed", title:"src/file_" + i,
                         output:"long text".repeat(900)});
            if (i % 10 === 0) view.onNotice("Progress " + i);
            scroll.follow(false);
          }
          if (log.querySelector("pre") || sc.scrollHeight <= start + 300) return false;
          return fromTop ? Math.abs(sc.scrollTop - start) <= 1 :
            sc.scrollHeight - sc.scrollTop - sc.clientHeight <= 1;
        }""", from_top)
