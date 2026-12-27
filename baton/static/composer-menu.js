// HX-25: "/" and "@" in the message box, as T3 Code has them. "/" at the start lists what Huo
// can do here (each one presses the button that already does it) and the agent's own commands
// and skills; "@" lists the files and folders of the conversation's folder. ":" writes what a skill
// says, anywhere in the message (HX-92).
(() => {
  const box = document.querySelector("[data-chat-root] [data-text]"), form = box?.form;
  const folder = document.querySelector("[data-oc-folder]"), root = document.querySelector("[data-chat-root]");
  const strings = JSON.parse(document.getElementById("wb-strings")?.textContent || "null");
  if (!box || !form || !folder || !strings) return;
  const t = key => strings["wb_" + key] || key;


  // name, more words that find it, icon, the button that does it.
  const press = selector => () => document.querySelector(selector);
  const last = selector => () => [...document.querySelectorAll(selector)].at(-1);
  const OWN = [
    ["model", "modelo effort esfuerzo", "sliders", press('[data-cc-chip="model"]')],
    ["agent", "agente claude codex", "person", press('[data-cc-chip="agent"]')],
    ["folder", "carpeta project proyecto", "folder", press('[data-cc-chip="folder"]')],
    ["mode", "permisos permissions confirm", "check", press('[data-cc-chip="mode"]')],
    ["new", "nueva otra", "plus", press("[data-new]")],
    ["clear", "limpiar fresh session sesion nueva empezar cero", "eraser", () => window.HuoFresh?.can() && {click: () => window.HuoFresh.arm()}],          // HX-83
    ["compact", "compactar context contexto", "archive", press("[data-ctx-compact]")],
    ["restart", "reiniciar agente stuck atascado", "refresh", press("[data-agent-restart]:not([hidden])")],
    ["fork", "bifurcar branch", "branch", last("[data-msg-fork]")],
    ["aside", "btw side aparte", "quote", press("[data-ask-aside]")],
    ["compare", "comparar respuestas ciegas blind ab", "columns", press("[data-compare]")],
    ["continue", "seguir otro agente", "right", press("[data-continue-in]")],
    ["handoff", "relevo review", "send", press("[data-chat-review]")],
    ["goal", "objetivo", "pin", press('[data-cc-chip="goal"]')],
    ["notes", "notas", "edit", press('[data-cc-chip="notes"]')],
    ["resume", "retomar session sesion", "undo", press('[data-cc-chip="resume"]')],
    ["changes", "cambios diff git commit push pr", "diff", () => window.HuoPanel && {click: () => window.HuoPanel.open("changes")}],
    ["branch", "rama ramas branches switch checkout crear", "branch", press("[data-branch-chip]:not([hidden])")],                    // HX-65
    ["debate", "debatir modelos council models", "townhall", press("[data-debate-open]")],
    ["work", "trabajo tareas workers equipo tasks", "tasks", () => window.HuoPanel && {click: () => window.HuoPanel.open("work")}],
    ["context", "contexto notas perfil profile notes", "layers", () => window.HuoPanel && {click: () => window.HuoPanel.open("context")}],
    ["files", "archivos", "file", () => window.HuoPanel && {click: () => window.HuoPanel.open("files")}],
    ["search", "buscar texto text grep find contenido contents", "text-search", () => window.HuoPanel && {click: () => window.HuoPanel.open("find", {focus: true})}],
    ["web", "localhost navegador browser preview", "globe", () => window.HuoPanel && {click: () => window.HuoPanel.open("web")}],
    ["capture", "capturar pantalla ventana screenshot screen window snapshot", "camera", () => window.HuoCapture && {click: () => window.HuoCapture.take()}],                    // HX-84
    ["keep", "guardar luego stash later", "bookmark", () => window.HuoMore && {click: () => window.HuoMore.keep()}],
    ["kept", "guardados luego stash later", "bookmark", () => window.HuoMore && {click: () => window.HuoMore.kept()}],
    ["terminal", "consola shell", "terminal", press("[data-terminal-toggle]")],
    ["usage", "uso tokens coste cost gasto", "ranking", () => ({click: () => location.assign("/quotas#usage")})],         // HX-73: what he wrote waits as a draft
    ["usage-limits", "límites limites cuotas quotas", "quotas", () => ({click: () => location.assign("/quotas#limits")})],
  ].map(([name, words, icon, find]) => ({name, words, icon, find, about: t("cmd_" + name.replace("-", "_")), sign: "/"}));

  const list = document.createElement("div");
  list.id = "composer-menu";
  list.className = "composer-menu";
  list.setAttribute("role", "listbox");
  list.hidden = true;
  form.append(list);
  box.setAttribute("aria-autocomplete", "list");
  box.setAttribute("aria-controls", list.id);

  let items = [], at = 0, open = null, closed = "", turn = 0, timer = 0;
  let offered = {key: "", commands: [], sign: "/"};

  // What he is writing right before the caret: {kind, query, from}.
  function trigger() {
    if (box.disabled || box.selectionStart !== box.selectionEnd) return null;
    const before = box.value.slice(0, box.selectionStart);
    // ":" needs a letter behind it: alone it is a colon, and ":)" a face.
    const found = before.match(/(^|\s)([/@$#])([^\s/@#][^\s@]*|)$/) || before.match(/(^|\s)(:)([\p{L}\d][\w.-]*)$/u);
    if (!found) return null;
    const from = before.length - found[3].length - 1, sign = found[2];
    if (sign === "$" && root.dataset.agent !== "codex") return null;
    return {kind: {"@": "file", "#": "pull", ":": "skill"}[sign] || "command", sign, query: found[3].toLowerCase(), from, first: from === 0};
  }

  async function theirs() {
    const key = folder.value, agent = root.dataset.agent;
    if (offered.key === key) return offered.commands;
    offered = {key, commands: [], sign: "/"};
    try {
      const response = await fetch("/api/workbench/commands?" + new URLSearchParams({folder: key, agent}), {cache: "no-store"});
      if (!response.ok) return [];
      const got = await response.json();
      if (agent === root.dataset.agent && offered.key === key) offered = {key, sign: got.sign, commands: got.commands.map(c => ({...c, sign: got.sign, icon: "at", theirs: true}))};
    } catch { offered.key = ""; /* silent: Huo's own are listed; the next "/" asks again */ }
    return offered.commands;
  }
  function matching(all, query) {
    const rank = c => {
      const name = c.name.toLowerCase();
      if (name.startsWith(query)) return 0;
      if (name.includes(query)) return 1;
      return (c.words || "").split(" ").some(w => w.startsWith(query)) ? 2 : -1;
    };
    return all.map((c, i) => [rank(c), i, c]).filter(r => r[0] >= 0).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(r => r[2]);
  }
  // A button that is not there now (no conversation yet, no terminal) is not offered.
  const usable = c => { const el = c.find(); return el && !el.hidden && !el.disabled; };

  function look() {
    const now = trigger();
    clearTimeout(timer);
    if (!now) { closed = ""; hide(); return; }
    const mark = now.sign + now.from;
    if (closed === mark) return;                         // he pressed Escape on this one
    if (closed) closed = "";
    const mine = ++turn;
    open = now;
    if (now.kind === "command") {
      const own = now.first && now.sign === "/" ? OWN.filter(usable) : [];
      const draw = () => show([...matching(own, now.query), ...matching(offered.commands, now.query)], t("cmd_none"));
      if (offered.key === folder.value) draw(); else { if (own.length) draw(); theirs().then(() => { if (mine === turn && open) draw(); }); }
      return;
    }
    timer = setTimeout(async () => {
      try {
        const ask = async (what, more) => {
          const response = await fetch(`/api/workbench/${what}?` + new URLSearchParams({folder: folder.value, q: now.query, ...more}), {cache: "no-store"});
          return response.ok ? response.json() : null;
        };
        if (now.kind === "skill") {
          const data = await ask("skills");
          if (mine !== turn || !open) return;
          if (data?.skills.length) show(data.skills.map(s => ({skill: s, icon: "book"})), ""); else hide();
          return;
        }
        if (now.kind === "pull") {
          const data = await ask("pulls");
          if (mine !== turn || !open) return;
          // "#" also starts a heading: with no pull request there is nothing to say.
          if (data?.pulls.length) show(data.pulls.map(p => ({pull: p, icon: "branch"})), ""); else hide();
          return;
        }
        const mode = document.querySelector("[data-mode]:checked")?.value || "";
        const [data, more, workers] = await Promise.all([ask("search", {folders: "1"}), ask("mentions"),
          now.query && root.dataset.agent !== "local" ? ask("worker-models", {mode}) : null]);
        if (mine !== turn || !open) return;
        if (!data) { hide(); return; }
        const files = data.files.map(path => ({path, icon: path.endsWith("/") ? "folder" : "file"}));
        const models = (workers?.models || []).map(m => ({model: m, icon: "bot"}));
        const others = more ? [...models, ...more.chats.map(c => ({chat: c, icon: "chat"})), ...more.folders.map(f => ({folder: f, icon: "folder"}))] : [];
        show([...files.slice(0, others.length ? 8 : 20), ...others], t("nothing"));
      } catch { if (mine === turn) hide(); /* silent: he goes on writing the name himself */ }
    }, items.length ? 90 : 0);
  }
  function show(next, none) {
    items = next;
    at = 0;
    list.hidden = false;
    list.replaceChildren(...items.map((item, i) => {
      const row = document.createElement("div");
      row.id = "composer-menu-" + i;
      row.className = "composer-menu-row";
      row.setAttribute("role", "option");
      const name = document.createElement("span"), about = document.createElement("span");
      name.className = "composer-menu-name";
      about.className = "composer-menu-about";
      if (item.path) {
        const bare = item.path.replace(/\/$/, ""), cut = bare.lastIndexOf("/") + 1;
        name.textContent = bare.slice(cut);
        about.textContent = bare.slice(0, cut).replace(/\/$/, "");
      } else if (item.chat) {
        name.textContent = item.chat.title;
        about.textContent = t("m_chat") + " · " + item.chat.about;
      } else if (item.folder) {
        name.textContent = item.folder.name;
        about.textContent = item.folder.path;
      } else if (item.model) {
        name.textContent = item.model.label;
        about.textContent = t("m_worker").replace("{agent}", item.model.agent_label);
      } else if (item.skill) {
        name.textContent = ":" + item.skill.name;
        about.textContent = item.skill.about || t("skill_" + item.skill.where);
      } else if (item.pull) {
        name.textContent = "#" + item.pull.number;
        about.textContent = item.pull.title;
      } else {
        name.textContent = item.sign + item.name;
        about.textContent = item.about;
      }
      row.append(window.HuoIcon.el(item.icon), name, about);
      row.addEventListener("pointerdown", event => event.preventDefault());        // the box keeps the focus
      row.addEventListener("click", () => choose(item));
      row.addEventListener("pointermove", event => { if (event.pointerType === "mouse" && at !== i) mark(i); });
      return row;
    }));
    if (!items.length) {
      const row = document.createElement("div");
      row.className = "composer-menu-none";
      row.textContent = none;
      list.append(row);
    }
    mark(0);
  }
  function mark(i) {
    at = i;
    list.querySelectorAll("[role=option]").forEach((row, n) => row.setAttribute("aria-selected", String(n === at)));
    const row = list.children[at];
    if (!items.length) { box.removeAttribute("aria-activedescendant"); return; }
    box.setAttribute("aria-activedescendant", row.id);
    row.scrollIntoView({block: "nearest"});
  }
  document.addEventListener("huo:provider", () => {
    offered = {key: "", commands: [], sign: "/"};
    turn++;
    clearTimeout(timer);
    hide();
  });
  function hide() {
    turn++;
    open = null;
    items = [];
    if (list.hidden) return;
    list.hidden = true;
    list.replaceChildren();
    box.removeAttribute("aria-activedescendant");
  }
  function write(text) {
    box.setRangeText(text, open.from, box.selectionStart, "end");
    hide();
    box.dispatchEvent(new Event("input", {bubbles: true}));
  }
  // The box waits as it is while the skill is read: he sees its words there, or why not.
  async function expand(skill) {
    const {from} = open, till = box.selectionStart, was = box.value;
    hide();
    let got = {};
    try {
      const response = await fetch("/api/workbench/skills?" + new URLSearchParams({folder: folder.value, name: skill.name}), {cache: "no-store"});
      got = await response.json();
      if (!response.ok) throw new Error(got.detail);
    } catch (error) { window.BatonNotify.toast(got.detail || t("err_skill"), {kind: "bad"}); return; }
    if (box.value !== was) return;                       // he went on writing
    // On its own lines when it has several, so that the sentence around it still reads.
    const lines = got.text.includes("\n"), before = was.slice(0, from), after = was.slice(till);
    const text = (lines && /\S[^\S\n]*$/.test(before) ? "\n\n" : "") + got.text + (lines && after.trim() ? "\n\n" : after ? "" : " ");
    box.focus();
    box.setSelectionRange(from, till);
    // As if he had written it: Ctrl+Z takes it back.
    if (!document.execCommand("insertText", false, text)) box.setRangeText(text, from, till, "end");
    box.dispatchEvent(new Event("input", {bubbles: true}));
  }
  function choose(item) {
    if (item.skill) { expand(item.skill); return; }
    if (item.model) { write(item.model.mention + " "); return; }            // the server reads it (worker_requests.mentions)
    if (item.path) { write((/\s/.test(item.path) ? `@"${item.path}"` : "@" + item.path) + " "); return; }
    if (item.chat) {
      // What was said there goes as a document; the message names it.
      const taken = window.HuoAttach?.addChat(item.chat.id, item.chat.title);
      write(taken === false ? "" : `«${item.chat.title}» `);
      return;
    }
    if (item.folder) { write((/\s/.test(item.folder.path) ? `"${item.folder.path}"` : item.folder.path) + " "); return; }
    if (item.pull) { write(`#${item.pull.number} (${item.pull.title}) ${item.pull.url} `); return; }
    if (item.theirs) { write(item.sign + item.name + " "); return; }
    write("");
    item.find()?.click();
  }

  box.addEventListener("input", look);
  box.addEventListener("click", look);
  box.addEventListener("blur", hide);
  folder.addEventListener("change", hide);
  document.addEventListener("selectionchange", () => {
    if (open && document.activeElement === box && (trigger()?.from ?? -1) !== open.from) hide();
  });
  // Before the box's own Enter, which would send the message.
  form.addEventListener("keydown", event => {
    if (event.target !== box || list.hidden || event.isComposing) return;
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    const pick = (event.key === "Enter" || event.key === "Tab") && !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey;
    if (event.key === "Escape") { closed = open.sign + open.from; hide(); }
    else if (step && items.length) mark((at + step + items.length) % items.length);
    else if (pick && items.length) choose(items[at]);
    else return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
})();
