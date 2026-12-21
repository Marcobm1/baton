// HX-30: the floating card of a conversation: where it works, what changed and the work that came out of it.
(() => {
  const card = document.querySelector("[data-thread-card]"), toggle = document.querySelector("[data-card-toggle]");
  const folder = document.querySelector("[data-oc-folder]"), root = document.querySelector("[data-chat-root]");
  if (!card || !toggle || !folder) return;
  const es = document.documentElement.lang === "es", say = (a, b) => es ? a : b;
  const key = "huo-card-open", thread = () => new URLSearchParams(location.search).get("thread") || "";
  const make = (tag, cls, text) => { const el = document.createElement(tag); if (cls) el.className = cls; if (text) el.textContent = text; return el; };
  let changes = null, work = [];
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
    parts.push(place);
    if (option?.dataset.branch) {
      const git = make("section"), counts = make("span", "wb-stats");
      counts.append(make("span", "wb-ins", "+" + (changes?.ins || 0)), make("span", "wb-del", "−" + (changes?.del || 0)));
      git.append(row("branch", option.dataset.branch), row("commit", "Commit", null, () => window.HuoPanel.open("changes")),
        row("diff", say("Cambios", "Changes"), counts, () => window.HuoPanel.open("changes")));
      parts.push(git);
    }
    if (work.length) {
      const list = make("section");
      list.append(make("h3", "", say("Trabajo de este chat", "Work from this chat")));
      work.slice(0, 6).forEach(one => {
        const state = make("span", "tc-state", one.status_label || one.status); state.dataset.state = one.status;
        const line = row("tasks", one.title, state, one.url || "/tasks/" + one.id);
        const logo = make("span", "agent-logo"); logo.dataset.agent = one.agent; line.firstChild.replaceWith(logo);
        list.append(line);
      });
      parts.push(list);
    }
    card.replaceChildren(...parts);
  }
  async function look() {
    const get = async url => { try { const r = await fetch(url, {credentials: "same-origin", cache: "no-store"}); return r.ok ? await r.json() : null; } catch { return null; } };
    const [c, w] = await Promise.all([get("/api/workbench/changes?" + new URLSearchParams({folder: folder.value})),
      thread() ? get("/api/chat-threads/" + encodeURIComponent(thread()) + "/workers") : null]);
    changes = c; work = w?.workers || (Array.isArray(w) ? w : []); draw();
  }
  function show(on, keep) {
    card.hidden = !on; toggle.setAttribute("aria-expanded", String(on));
    if (on) { draw(); look(); }
    if (keep) try { localStorage.setItem(key, on ? "1" : "0"); } catch { /* This page only. */ }
  }
  toggle.addEventListener("click", () => show(card.hidden, true));
  folder.addEventListener("change", () => { if (!card.hidden) look(); });
  document.addEventListener("huo:changes", event => { if (event.detail.scope === "working") { changes = event.detail; if (!card.hidden) draw(); } });
  let saved = null; try { saved = localStorage.getItem(key); } catch { /* Open when there is room. */ }
  if (matchMedia("(min-width: 1360px)").matches && saved !== "0" && thread() || saved === "1" && matchMedia("(min-width: 1100px)").matches) show(true);
})();
