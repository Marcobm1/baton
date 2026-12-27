// Conversation details show the folder, changes and related work when requested.
(() => {
  const card = document.querySelector("[data-thread-card]"), toggle = document.querySelector("[data-card-toggle]");
  const folder = document.querySelector("[data-oc-folder]"), root = document.querySelector("[data-chat-root]");
  if (!card || !toggle || !folder) return;
  const key = "huo-card-open", thread = () => card.dataset.cardThread ?? window.BatonChat.boot.active_thread?.id ?? "";
  const terminal = document.querySelector("[data-terminal-toggle]");
  const make = (tag, cls, text) => { const el = document.createElement(tag); if (cls) el.className = cls; if (text) el.textContent = text; return el; };
  const T = JSON.parse(card.dataset.t);
  let work = [], managed = null, request = 0;
  // The panel button already asks for the working tree, including after an agent step.
  const counts = make("span", "wb-stats");
  function showCounts() {
    const changes = window.HuoPanel.counts();
    counts.replaceChildren();
    if (changes?.ins) counts.append(make("span", "wb-ins", "+" + changes.ins));
    if (changes?.del) counts.append(make("span", "wb-del", "−" + changes.del));
  }
  function row(icon, text, side, act) {
    const el = make(act ? (typeof act === "string" ? "a" : "button") : "div", "tc-row");
    if (typeof act === "string") el.href = act; else if (act) { el.type = "button"; el.addEventListener("click", act); }
    el.append(window.HuoIcon.el(icon), make("span", "tc-text", text));
    if (side) el.append(side);
    return el;
  }
  function draw() {
    const option = folder.selectedOptions[0], parts = [];
    const place = make("section");
    const name = window.HuoProjects.of(folder.value).name || window.BatonChat.shortFolder(folder);
    const project = row("folder", name);
    project.classList.add("tc-folder");
    project.title = option?.textContent || "";
    place.append(project);
    if (terminal) place.append(row("terminal", T.wb_cmd_terminal, null, () => terminal.click()));
    if (window.HuoEditor) {
      const line = make("div", "tc-pair"), other = make("button", "tc-other");
      other.type = "button";
      other.title = T.wb_editor_pick;
      other.setAttribute("aria-label", other.title);
      other.setAttribute("aria-haspopup", "menu");
      other.append(window.HuoIcon.el("down"));
      other.addEventListener("click", () => window.HuoEditor.pick(other));
      line.append(row("outside", window.HuoEditor.label(), null, () => window.HuoEditor.open()), other);
      place.append(line);
    }
    parts.push(place);
    // Use the active list row, including its existing pull status. A detail view
    // must not start another poll or show the previous conversation's pull.
    const pull = thread() && window.HuoRow?.id === thread() && window.HuoRow.pull;
    const git = make("section");
    if (option?.dataset.branch) {
      showCounts();
      const branch = row("branch", option.dataset.branch, window.HuoIcon.el("down"), () => window.HuoBranches.open(branch));      // HX-65
      branch.setAttribute("aria-haspopup", "dialog");
      branch.title = option.dataset.branch;
      git.append(branch);
    }
    if (pull && T["chat_pull_" + pull.state]) {
      const mark = pull.state === "open" ? "pr" : "pr-" + pull.state;
      const link = row(mark, "#" + pull.number + " · " + pull.repo, make("span", "tc-state", T["chat_pull_" + pull.state]),
        () => window.HuoPanel.open("pulls", {pull: pull.repo + "/" + pull.number}));
      link.dataset.pullState = pull.state;
      link.title = pull.repo + "#" + pull.number + " · " + T["chat_pull_" + pull.state];
      git.append(link);
    }
    if (option?.dataset.branch) {
      git.append(row("commit", T.wb_git_commit, null, () => window.HuoPanel.open("changes")),
        row("diff", T.wb_changes, counts, () => window.HuoPanel.open("changes")));
    }
    if (git.childElementCount) parts.push(git);
    if (work.length) {
      const list = make("section");
      list.append(make("h3", "", T.cw_title));
      work.slice(0, 6).forEach(one => {
        const state = make("span", "tc-state", one.status_label || one.status); state.dataset.state = one.status;
        const line = row(one.kind === "debate" ? "townhall" : "tasks", one.title, state, () => window.HuoPanel.open("work", {kind: one.kind, id: one.id}));
        line.title = T["cw_kind_" + one.kind] + (one.who ? " · " + one.who : "");
        if (one.agent) { const logo = make("span", "agent-logo"); logo.dataset.agent = one.agent; line.firstChild.replaceWith(logo); }
        list.append(line);
      });
      parts.push(list);
    }
    // HX-04: each opens its own form, filled from this conversation. Nothing starts from here.
    if (thread() && managed === "") {
      const next = make("section"), from = "?from_thread=" + encodeURIComponent(thread());
      next.append(make("h3", "", T.cw_next), row("compose", T.cw_task, null, "/tasks/new" + from),
        row("townhall", T.cw_debate, null, "/townhall" + from + "#council"), row("tasks", T.cw_objective, null, "/townhall" + from + "#orchestrator"));
      parts.push(next);
    }
    card.replaceChildren(...parts);
  }
  async function get(url) {
    try {
      const r = await fetch(url, {credentials: "same-origin", cache: "no-store"});
      if (!r.ok) throw new Error("HTTP " + r.status);
      return await r.json();
    } catch (error) {
      console.warn("Could not load chat details:", error.name);
      return null;
    }
  }
  async function look() {
    const turn = ++request, id = thread(), key = folder.value;
    if (card.hidden) return;
    // Drop the previous chat's links immediately, including when both chats share a folder.
    work = []; managed = null; draw();
    if (!id) return;
    const w = await get("/api/chat-threads/" + encodeURIComponent(id) + "/work");
    if (turn !== request || card.hidden || id !== thread() || key !== folder.value) return;
    work = w?.work || []; managed = w?.managed; draw();
  }
  function show(on, keep) {
    card.hidden = !on; root.classList.toggle("has-card", on); toggle.setAttribute("aria-expanded", String(on));
    if (on) look();
    if (keep) try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* This page only. */ }
  }
  // Keep the conversation centred until Details is requested. Shrinking a window
  // temporarily folds a pinned card without changing the saved preference.
  const desktop = matchMedia("(min-width: 1100px)");
  let pinned = false;
  try { pinned = localStorage.getItem(key) === "1"; } catch { /* No preference on this device. */ }
  function choose(on) {
    pinned = on;
    show(on, true);
  }
  toggle.addEventListener("click", event => {
    choose(card.hidden);
    if (!card.hidden && event.detail === 0) card.focus();
  });
  card.addEventListener("keydown", event => {
    if (event.key !== "Escape" || event.defaultPrevented || document.querySelector(":popover-open, dialog[open]")) return;
    event.preventDefault();
    event.stopPropagation();
    choose(false);
    toggle.focus();
  });
  function fit() {
    // A wide history and large text can leave less room than the viewport suggests.
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const available = desktop.matches && root.clientWidth >= 41 * rem && !root.closest(".has-panel");
    toggle.hidden = !available;
    const visible = pinned && available;
    if (visible !== root.classList.contains("has-card")) show(visible, false);
  }
  desktop.addEventListener("change", fit);
  new ResizeObserver(fit).observe(root);
  // A change in the width of one rem can leave the chat's pixel width unchanged.
  new MutationObserver(fit).observe(document.documentElement, {attributeFilter: ["data-type-ui"]});
  // The header changes before the folder and URL do. A single observation sees the final selection.
  new MutationObserver(look).observe(card, {attributes: true, attributeFilter: ["data-card-thread"]});
  folder.addEventListener("change", look);
  document.addEventListener("huo:debate", look);
  document.addEventListener("huo:panel-count", () => { if (!card.hidden) showCounts(); });
  document.addEventListener("huo:row", () => { if (!card.hidden) draw(); });
  document.addEventListener("huo:branch", () => { if (!card.hidden) draw(); });
  document.addEventListener("huo:editor", () => { if (!card.hidden) draw(); });
  fit();
})();
