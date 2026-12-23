// HX-30: the floating card of a conversation: where it works, what changed and the work that came out of it.
(() => {
  const card = document.querySelector("[data-thread-card]"), toggle = document.querySelector("[data-card-toggle]");
  const folder = document.querySelector("[data-oc-folder]"), root = document.querySelector("[data-chat-root]");
  if (!card || !toggle || !folder) return;
  const es = document.documentElement.lang === "es", say = (a, b) => es ? a : b;
  const key = "huo-card-open", thread = () => new URLSearchParams(location.search).get("thread") || "";
  const make = (tag, cls, text) => { const el = document.createElement(tag); if (cls) el.className = cls; if (text) el.textContent = text; return el; };
  const T = JSON.parse(card.dataset.t);
  let changes = null, work = [], managed = "";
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
    place.append(row("folder", option?.textContent || ""), row("terminal", say("Abrir terminal", "Open a terminal"), null, () => document.querySelector("[data-terminal-toggle]")?.click()));
    if (window.HuoEditor) {
      const line = make("div", "tc-pair"), other = make("button", "tc-other");
      other.type = "button";
      other.title = say("Elegir el editor", "Choose the editor");
      other.setAttribute("aria-label", other.title);
      other.setAttribute("aria-haspopup", "menu");
      other.append(window.HuoIcon.el("down"));
      other.addEventListener("click", () => window.HuoEditor.pick(other));
      line.append(row("outside", window.HuoEditor.label(), null, () => window.HuoEditor.open()), other);
      place.append(line);
    }
    parts.push(place);
    if (option?.dataset.branch) {
      const git = make("section"), counts = make("span", "wb-stats");
      if (changes?.ins) counts.append(make("span", "wb-ins", "+" + changes.ins));
      if (changes?.del) counts.append(make("span", "wb-del", "−" + changes.del));
      const branch = row("branch", option.dataset.branch, window.HuoIcon.el("down"), () => window.HuoBranches.open(branch));      // HX-65
      branch.setAttribute("aria-haspopup", "dialog");
      git.append(branch, row("commit", "Commit", null, () => window.HuoPanel.open("changes")),
        row("diff", say("Cambios", "Changes"), counts, () => window.HuoPanel.open("changes")));
      parts.push(git);
    }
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
    if (thread() && !managed) {
      const next = make("section"), from = "?from_thread=" + encodeURIComponent(thread());
      next.append(make("h3", "", T.cw_next), row("compose", T.cw_task, null, "/tasks/new" + from),
        row("townhall", T.cw_debate, null, "/townhall" + from + "#council"), row("tasks", T.cw_objective, null, "/townhall" + from + "#orchestrator"));
      parts.push(next);
    }
    card.replaceChildren(...parts);
  }
  async function look() {
    const get = async url => { try { const r = await fetch(url, {credentials: "same-origin", cache: "no-store"}); return r.ok ? await r.json() : null; } catch { return null; } };
    const [c, w] = await Promise.all([get("/api/workbench/changes?" + new URLSearchParams({folder: folder.value})),
      thread() ? get("/api/chat-threads/" + encodeURIComponent(thread()) + "/work") : null]);
    changes = c; work = w?.work || []; managed = w?.managed || ""; draw();
  }
  function show(on, keep) {
    card.hidden = !on; root.classList.toggle("has-card", on); toggle.setAttribute("aria-expanded", String(on));
    if (on) { draw(); look(); }
    if (keep) try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* This page only. */ }
  }
  toggle.addEventListener("click", () => show(card.hidden, true));
  folder.addEventListener("change", () => { if (!card.hidden) look(); });
  document.addEventListener("huo:changes", event => { if (event.detail.scope === "working") { changes = event.detail; if (!card.hidden) draw(); } });
  document.addEventListener("huo:branch", () => { if (!card.hidden) draw(); });
  document.addEventListener("huo:editor", () => { if (!card.hidden) draw(); });
  let saved = null; try { saved = localStorage.getItem(key); } catch { /* Open when there is room. */ }
  if (matchMedia("(min-width: 1360px)").matches && saved !== "0" && thread() || saved === "1" && matchMedia("(min-width: 1100px)").matches) show(true);
})();
