// HX-20: the button that opens the chat's side panel, and the count of changed lines on it.
// The panel itself (workbench.js) is loaded the first time it opens.
(() => {
  const button = document.querySelector("[data-panel-toggle]");
  const folder = document.querySelector("[data-oc-folder]");
  if (!button || !folder) return;
  const url = document.currentScript.src.replace("workbench-loader.js", "workbench.js");
  const count = button.querySelector("[data-panel-count]");
  const backdrop = document.querySelector("[data-panel-backdrop]");
  const key = "huo-panel-open";
  let panel = null, timer = 0, asked = "", turn = 0;
  const where = () => folder.value;
  const wide = () => matchMedia("(min-width: 1100px)").matches;

  async function open(tab, what) {
    try {
      if (!panel) ({panel} = await import(url));
      panel.asked = what || null;
      panel.build(where);
      if (typeof tab === "function") { panel.show(panel.active); tab(panel); } else panel.show(tab);
    } catch (error) {
      console.warn("Side panel failed to load:", error?.name);
      window.BatonNotify?.toast(JSON.parse(document.getElementById("wb-strings").textContent).wb_failed, {kind: "bad"});
    }
  }
  const isOpen = () => button.getAttribute("aria-expanded") === "true";
  document.addEventListener("huo:panel", event => {
    button.setAttribute("aria-expanded", String(event.detail));
    // Only a panel beside the chat comes back by itself; a sheet would cover the conversation.
    try { if (wide()) localStorage.setItem(key, event.detail ? "1" : "0"); } catch { /* This page only. */ }
  });
  button.addEventListener("click", () => isOpen() ? panel.close() : open());
  backdrop?.addEventListener("click", () => panel?.close(true));
  document.addEventListener("keydown", event => {
    if (!window.HuoKey.is(event, "side")) return;
    event.preventDefault();
    if (isOpen()) panel.close(true); else open();
  });

  // The count follows the folder: when the chat opens, when he picks another folder and when
  // the agent ends a step that may have written.
  let measured = null;
  function paint(data) {
    measured = {folder: where(), ins: data?.ins, del: data?.del};
    const strings = [data?.ins ? "+" + data.ins : "", data?.del ? "−" + data.del : ""];
    count.replaceChildren(...["wb-ins", "wb-del"].map((cls, i) => {
      const part = document.createElement("span");
      part.className = cls;
      part.textContent = strings[i];
      return part;
    }));
    count.hidden = !strings.some(Boolean);
    document.dispatchEvent(new Event("huo:panel-count"));
  }
  document.addEventListener("huo:changes", event => { if (event.detail.scope === "working") paint(event.detail); });
  async function look() {
    if (document.hidden || !where()) return;
    const mine = ++turn, place = where();
    try {
      const response = await fetch("/api/workbench/changes?" + new URLSearchParams({folder: place}),
        {credentials: "same-origin", cache: "no-store"});
      const data = response.ok ? await response.json() : null;
      if (mine === turn && place === where()) paint(data);
    } catch { /* silent: the count is an extra; the panel says what failed */ }
  }
  function changed(wait) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const moved = asked !== where();
      asked = where();
      if (moved) paint(null);
      if (panel && isOpen()) panel.refresh(moved);
      else { look(); if (panel && moved) panel.refresh(true); }
    }, wait);
  }
  // HX-89: when he asks for it, a turn that changed files opens Changes on it. Never over another tab, nor over
  // the conversation where the panel is a sheet; and the keyboard stays where it was.
  document.addEventListener("huo:turn-over", async event => {
    if (!("opens" in button.dataset) || !wide() || isOpen() || !where()) return;
    try {
      const response = await fetch("/api/workbench/changes?" + new URLSearchParams({folder: where(), scope: "turn", thread: event.detail || ""}), {credentials: "same-origin", cache: "no-store"});
      if (response.ok && (await response.json()).count && !isOpen() && wide()) open("changes", {latest: true});
    } catch { /* silent: the button still opens it */ }
  });
  // The deferred chat scripts restore the saved folder and may announce it several times.
  // Read the final selection once, then follow subsequent changes, even in the same folder.
  document.addEventListener("DOMContentLoaded", () => {
    folder.addEventListener("change", () => changed(0));
    document.addEventListener("huo:folder", event => changed(event.detail?.wait ?? 0));
    document.addEventListener("visibilitychange", () => { if (!document.hidden) changed(400); });
    changed(0);
  }, {once: true});
  try { if (wide() && localStorage.getItem(key) === "1") open(); } catch { /* Closed. */ }
  // HX-81: the tab in front, from the keyboard: close it, bring the last one back, the whole width.
  window.HuoPanel = {open, counts: () => measured?.folder === where() ? measured : null,
    attached: file => open(p => p.attached(file)), outside: (path, line) => open(p => p.outside(path, line)), can: what => isOpen() && !!panel && (what === "tab_back" ? panel.closed.length > 0 : what === "tab_close" ? !!panel.active : true),
    act: what => { if (what === "tab_close") panel.drop(panel.active); else if (what === "tab_back") panel.pick(panel.closed.pop()); else panel.maximize(); }};

  // HX-89: the pull request in sight: the one open in the panel, the one the conversation follows, or its branch's.
  window.HuoPullLink = async () => {
    const strings = JSON.parse(document.getElementById("wb-strings").textContent), seen = panel && isOpen() && panel.active === "pulls" && window.HuoPullSeen?.();
    let url = seen || window.HuoPullFollowed?.();
    if (!url) {
      try {
        const response = await fetch("/api/workbench/git?" + new URLSearchParams({folder: where()}), {credentials: "same-origin", cache: "no-store"});
        url = response.ok && (await response.json()).pull?.url;
      } catch { /* silent: said below, as when there is none */ }
    }
    if (url) window.BatonNotify.copyAndTell(url); else window.BatonNotify.toast(strings.wb_pull_none, {kind: "info"});
  };

  // HX-65: the branches, from any button marked for it. Their file loads the first time.
  // Asked from the keyboard or "/", the button may be folded: it opens at one that is seen.
  const seen = at => at.getClientRects().length > 0;
  window.HuoBranches = {open(from, more) {
    if (!seen(from)) from = [...document.querySelectorAll("[data-branches], [data-chat-options]")].find(seen) || from;
    return import(url.replace("workbench.js", "branches.js")).then(list => list.open(from, {folder: where(), ...more})).catch(error => {
      console.warn("Branches failed to load:", error?.name);
      window.BatonNotify?.toast(JSON.parse(document.getElementById("wb-strings").textContent).wb_failed, {kind: "bad"});
    });
  }};
  document.addEventListener("click", event => {
    const press = event.target.closest?.("[data-branches]");
    if (press) window.HuoBranches.open(press);
  });

  // HX-23: Ctrl+J opens the terminals under the chat, or in the panel when there is no room.
  const terminal = document.querySelector("[data-terminal-toggle]"), drawer = document.querySelector("[data-terminal-drawer]");
  if (!terminal) return;
  let view = null, opening = false;
  const drawerKey = "huo-terminal-open";
  const failed = error => {
    console.warn("Terminal failed to load:", error?.name);
    window.BatonNotify?.toast(JSON.parse(document.getElementById("wb-strings").textContent).wb_failed, {kind: "bad"});
  };
  async function under() {
    const tools = await (await import(url)).terminalModule();
    view ||= tools.drawer(drawer, where, on => {
      terminal.setAttribute("aria-expanded", String(on));
      try { localStorage.setItem(drawerKey, on ? "1" : "0"); } catch { /* This page only. */ }
      if (!on) document.querySelector("[data-chat-root] [data-text]")?.focus();
    });
    return tools;
  }
  async function terminals(focus = true) {
    if (!wide()) return open("terminal");
    if (opening) return;
    if (view?.isOpen()) return view.hide();
    opening = true;
    try { await under(); view.open(focus); }
    catch (error) { failed(error); }
    finally { opening = false; }
  }
  // HX-38: the terminal a command was opened in, wherever terminals are shown here.
  window.HuoTerminal = {async show(id) {
    try {
      (await under()).want(id);
      if (wide()) view.open(true); else await open("terminal");
    } catch (error) { failed(error); }
  }};
  // HX-55: a command of an answer, written there without pressing Enter: he does.
  window.HuoTerminal.type = async (text, run) => {
    try {
      const done = (await under()).type(text, run);
      if (wide()) view.open(true); else await open("terminal");
      return await done;
    } catch (error) { failed(error); return "failed"; }
  };
  terminal.addEventListener("click", () => terminals());
  document.addEventListener("keydown", event => {
    if (!window.HuoKey.is(event, "terminal")) return;
    event.preventDefault();
    terminals();
  });
  folder.addEventListener("change", () => view?.moved());
  try { if (wide() && localStorage.getItem(drawerKey) === "1") terminals(false); } catch { /* Closed. */ }
})();
