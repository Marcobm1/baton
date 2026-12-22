// The chat's side panel (HX-20): tabs beside the conversation. Loaded by workbench-loader.js
// the first time the panel opens. Text from files is always set as text, never as HTML.
//
// A tab is a surface: {id, title, icon, mount(body, tools) -> {show(), refresh(), close()}}.
// Other files add theirs with `surface()`: the terminal (HX-23) and the browser (HX-24).
const strings = JSON.parse(document.getElementById("wb-strings").textContent);
export const t = (key, values = {}) =>
  Object.entries(values).reduce((text, [k, v]) => text.replace("{" + k + "}", v), strings["wb_" + key] || key);

export function make(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
export function iconButton(name, label, run) {
  const button = make("button", "wb-icon");
  button.type = "button";
  button.title = label;
  button.setAttribute("aria-label", label);
  button.append(window.HuoIcon.el(name));
  if (run) button.addEventListener("click", run);
  return button;
}
async function answer(url, options) {
  const response = await fetch(url, {credentials: "same-origin", cache: "no-store", ...options});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : t("failed")), {status: response.status});
  return data;
}
export const ask = (path, values, options = {}, group = "workbench") =>
  answer("/api/" + group + "/" + path + "?" + new URLSearchParams(values), options);
ask.post = (path, body, csrf) => answer("/api/" + path, {method: "POST", body: JSON.stringify(body),
  headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}});
function saved(key, fallback) {
  try { return JSON.parse(localStorage.getItem("huo-panel-" + key)) ?? fallback; } catch { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem("huo-panel-" + key, JSON.stringify(value)); } catch { /* This page only. */ }
}
export function failure(message, retry) {
  const box = make("div", "wb-note");
  box.setAttribute("role", "alert");
  box.append(make("p", "", message));
  if (retry) {
    const button = make("button", "btn ghost small", t("retry"));
    button.type = "button";
    button.addEventListener("click", retry);
    box.append(button);
  }
  return box;
}

// What he adds to his message goes at the end of the draft, never sent by itself.
export function addToMessage(text) {
  const box = document.querySelector("[data-chat-root] [data-text]");
  if (!box || box.disabled) return;
  const before = box.value.replace(/\s+$/, "");
  box.value = (before ? before + "\n\n" : "") + text;
  box.dispatchEvent(new Event("input"));
  if (panel.sheet()) panel.close();
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
}

// ---------------------------------------------------------------- the panel
const surfaces = new Map();
export function surface(id, info) {
  surfaces.set(id, info);
  if (panel.built) panel.offer();
}

const panel = {
  root: document.querySelector("[data-workbench]"),
  shell: document.querySelector("[data-chat-shell]"),
  asked: null,                  // what the opened tab should show first (HX-04)
  take() { const what = this.asked; this.asked = null; return what; },
  tabs: [], active: "", built: false, live: new Map(), folder: () => "",
  sheet() { return !matchMedia("(min-width: 1100px)").matches; },

  build(folder) {
    this.folder = folder;
    if (this.built) return;
    this.built = true;
    const head = make("div", "wb-head");
    this.strip = make("div", "wb-tabs");
    this.strip.setAttribute("role", "tablist");
    this.strip.setAttribute("aria-label", t("panel"));
    this.strip.addEventListener("keydown", event => this.keys(event));
    this.add = iconButton("plus", t("add"), () => this.pick(""));
    this.wide = iconButton("maximize", t("max"), () => this.maximize());
    this.wide.classList.add("wb-wide-only");
    head.append(this.strip, this.add, make("span", "wb-gap"), this.wide, iconButton("x", t("close"), () => this.close(true)));
    this.body = make("div", "wb-body");
    this.grip = make("div", "wb-grip");
    this.grip.tabIndex = 0;
    this.grip.setAttribute("role", "separator");
    this.grip.setAttribute("aria-orientation", "vertical");
    this.grip.setAttribute("aria-label", t("resize"));
    this.root.replaceChildren(this.grip, head, this.body);
    this.width(saved("width", 540));
    this.dragging();
    this.root.addEventListener("keydown", event => {
      if (event.key !== "Escape" || event.defaultPrevented || !this.sheet()) return;
      event.preventDefault();
      event.stopPropagation();
      this.close(true);
    });
    const kept = saved("tabs", ["changes"]).filter(id => this.info(id));
    this.tabs = kept;
    this.pick(kept.includes(saved("active", "changes")) ? saved("active", "changes") : kept[0] || "");
  },
  info(id) {
    if (id.startsWith("file:")) {
      const path = id.slice(5);
      return {title: path.split("/").pop(), icon: "file", hint: path, mount: body => fileView(body, path)};
    }
    return surfaces.get(id);
  },
  width(px) {
    const top = Math.max(360, Math.min(innerWidth * .7, innerWidth - 700));
    this.px = Math.round(Math.max(360, Math.min(px, top)));
    this.shell.style.setProperty("--wb-width", this.px + "px");
    this.grip.setAttribute("aria-valuenow", this.px);
    this.grip.setAttribute("aria-valuemin", 360);
    this.grip.setAttribute("aria-valuemax", Math.round(top));
  },
  dragging() {
    this.grip.addEventListener("pointerdown", event => {
      event.preventDefault();
      this.grip.setPointerCapture(event.pointerId);
      const from = event.clientX, was = this.px;
      this.shell.classList.add("wb-dragging");
      const move = e => this.width(was + from - e.clientX);
      const end = () => {
        this.grip.removeEventListener("pointermove", move);
        this.shell.classList.remove("wb-dragging");
        save("width", this.px);
        this.shown();
      };
      this.grip.addEventListener("pointermove", move);
      this.grip.addEventListener("lostpointercapture", end, {once: true});
    });
    this.grip.addEventListener("keydown", event => {
      const step = {ArrowLeft: 24, ArrowRight: -24}[event.key];
      if (!step) return;
      event.preventDefault();
      this.width(this.px + step);
      save("width", this.px);
      this.shown();
    });
  },
  maximize() {
    const on = this.shell.classList.toggle("wb-max");
    const label = t(on ? "min" : "max");
    this.wide.title = label;
    this.wide.setAttribute("aria-label", label);
    this.wide.setAttribute("aria-pressed", String(on));
    this.shown();
  },
  draw() {
    this.strip.replaceChildren(...this.tabs.map(id => {
      const info = this.info(id), on = id === this.active;
      const tab = make("div", "wb-tab" + (on ? " is-active" : ""));
      const pick = make("button", "wb-tab-name");
      pick.type = "button";
      pick.id = "wb-tab-" + id.replace(/[^\w-]/g, "_");
      pick.title = info.hint || info.title;
      pick.setAttribute("role", "tab");
      pick.setAttribute("aria-selected", String(on));
      pick.tabIndex = on ? 0 : -1;
      pick.append(window.HuoIcon.el(info.icon), make("span", "", info.title));
      pick.addEventListener("click", () => this.pick(id));
      pick.addEventListener("auxclick", event => { if (event.button === 1) this.drop(id); });
      const shut = iconButton("x", t("close_tab", {name: info.title}), () => this.drop(id));
      shut.tabIndex = on ? 0 : -1;
      tab.append(pick, shut);
      return tab;
    }));
    this.strip.querySelector(".is-active")?.scrollIntoView({block: "nearest", inline: "nearest"});
    save("tabs", this.tabs);
    save("active", this.active);
  },
  keys(event) {
    const step = {ArrowRight: 1, ArrowLeft: -1}[event.key];
    if (step && this.tabs.length) {
      event.preventDefault();
      const at = this.tabs.indexOf(this.active);
      this.pick(this.tabs[(at + step + this.tabs.length) % this.tabs.length]);
      this.strip.querySelector("[aria-selected=true]")?.focus();
    } else if (event.key === "Delete" && this.active) this.drop(this.active);
  },
  pick(id) {
    if (id && !this.tabs.includes(id)) this.tabs.push(id);
    this.active = id;
    this.draw();
    for (const [key, part] of this.live) {
      if (key !== id && !part.box.hidden) part.hide?.();
      part.box.hidden = key !== id;
    }
    this.body.querySelector(".wb-start")?.remove();
    if (!id) { this.offer(); return; }
    let part = this.live.get(id);
    if (!part) {
      const box = make("div", "wb-surface");
      box.setAttribute("role", "tabpanel");
      box.setAttribute("aria-labelledby", "wb-tab-" + id.replace(/[^\w-]/g, "_"));
      this.body.append(box);
      part = {box, ...this.info(id).mount(box, this)};
      this.live.set(id, part);
    }
    this.shown();
  },
  shown() { this.live.get(this.active)?.show?.(); },
  drop(id) {
    const at = this.tabs.indexOf(id);
    if (at < 0) return;
    if (this.info(id).leave && !this.info(id).leave()) return;
    this.tabs.splice(at, 1);
    const part = this.live.get(id);
    part?.close?.();
    part?.box.remove();
    this.live.delete(id);
    this.pick(this.active === id ? this.tabs[Math.max(0, at - 1)] || "" : this.active);
    (this.strip.querySelector("[aria-selected=true]") || this.body.querySelector("button"))?.focus();
  },
  // No tab open, or "+": the list of what the panel can show.
  offer() {
    if (this.active) return;
    this.body.querySelector(".wb-start")?.remove();
    const box = make("div", "wb-start");
    box.append(make("p", "wb-start-title", t("open")));
    for (const [id, info] of surfaces) {
      const row = make("button", "wb-start-row");
      row.type = "button";
      row.append(window.HuoIcon.el(info.icon), make("span", "", info.title));
      row.addEventListener("click", () => this.pick(id));
      box.append(row);
    }
    this.body.append(box);
  },
  show(id) {
    this.root.hidden = false;
    this.shell.classList.add("has-panel");
    if (id) this.pick(id); else this.shown();
    if (this.sheet()) this.strip.querySelector("[aria-selected=true]")?.focus();
    document.dispatchEvent(new CustomEvent("huo:panel", {detail: true}));
  },
  close(back) {
    this.root.hidden = true;
    this.live.get(this.active)?.hide?.();
    this.shell.classList.remove("has-panel", "wb-max");
    document.dispatchEvent(new CustomEvent("huo:panel", {detail: false}));
    if (back) document.querySelector("[data-panel-toggle]")?.focus();
  },
  // The conversation, its folder or its files changed.
  refresh(moved) {
    if (moved) {
      this.tabs.filter(id => id.startsWith("file:")).forEach(id => {
        this.live.get(id)?.box.remove();
        this.live.delete(id);
        this.tabs.splice(this.tabs.indexOf(id), 1);
        if (this.active === id) this.active = "changes";
      });
      if (this.active && !this.tabs.includes(this.active)) this.tabs.push(this.active);
      this.pick(this.active);
    }
    for (const part of this.live.values()) part.refresh?.(moved);
  },
};
export {panel};

// ------------------------------------------------------------ lines and comments
const WRAP = "wrap", SPLIT = "split";
const view = {wrap: saved(WRAP, true), split: saved(SPLIT, false)};
function commentOn(row, path, line, text, side) {
  const next = row.nextElementSibling;
  if (next?.classList.contains("wb-comment")) { next.querySelector("textarea").focus(); return; }
  const form = make("form", "wb-comment");
  const area = make("textarea");
  area.rows = 2;
  area.placeholder = t("comment_ph");
  area.setAttribute("aria-label", t("comment", {n: line}));
  const send = make("button", "btn small", t("comment_add"));
  const stop = make("button", "btn ghost small", t("cancel"));
  stop.type = "button";
  const bar = make("div", "wb-comment-bar");
  bar.append(stop, send);
  form.append(area, bar);
  const done = () => { form.remove(); row.querySelector("button")?.focus(); };
  stop.addEventListener("click", done);
  form.addEventListener("keydown", event => {
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); done(); }
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); form.requestSubmit(); }
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    const said = area.value.trim();
    if (!said) { area.focus(); return; }
    form.remove();
    addToMessage("`" + path + ":" + line + (side === "-" ? " (" + t("deleted").toLowerCase() + ")" : "") + "`\n> "
      + text.trim().slice(0, 300) + "\n\n" + said);
  });
  row.after(form);
  area.focus();
}
function number(path, line, text, side) {
  if (line == null) return make("span", "wb-n");
  const button = make("button", "wb-n", line);
  button.type = "button";
  button.tabIndex = -1;
  button.setAttribute("aria-label", t("comment", {n: line}));
  button.addEventListener("click", () => commentOn(button.closest(".wb-row"), path, line, text, side));
  return button;
}
const CLASS = {"+": "is-add", "-": "is-del", "@": "is-hunk", " ": ""};
function drawRows(rows, path) {
  const box = make("div", "wb-code");
  box.tabIndex = 0;
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", path);
  if (view.split && !panel.sheet()) return drawSplit(box, rows, path);
  for (const [kind, old, now, text] of rows) {
    const row = make("div", "wb-row " + CLASS[kind]);
    if (kind === "@") row.append(make("span", "wb-hunk", text || "⋯"));
    else {
      const first = make("span", "wb-n", old ?? "");
      if (kind === "-") row.append(number(path, old, text, "-"), make("span", "wb-n"));
      else row.append(first, number(path, now, text, "+"));
      row.append(make("span", "wb-mark", kind), make("span", "wb-text", text));
    }
    box.append(row);
  }
  return box;
}
// Two columns: a run of removed lines beside the run of added ones that follows it.
function drawSplit(box, rows, path) {
  box.classList.add("is-split");
  const half = (cell, line, text, side) => {
    const part = make("div", "wb-half " + (cell === " " ? "" : CLASS[cell] || "is-void"));
    if (cell) part.append(number(path, line, text, side), make("span", "wb-text", text));
    return part;
  };
  let i = 0;
  while (i < rows.length) {
    const [kind, old, now, text] = rows[i];
    const row = make("div", "wb-row");
    if (kind === "@") { row.classList.add("is-hunk"); row.append(make("span", "wb-hunk", text || "⋯")); box.append(row); i++; continue; }
    if (kind === " ") { row.append(half(" ", old, text, "-"), half(" ", now, text, "+")); box.append(row); i++; continue; }
    const gone = [], come = [];
    while (rows[i]?.[0] === "-") gone.push(rows[i++]);
    while (rows[i]?.[0] === "+") come.push(rows[i++]);
    for (let k = 0; k < Math.max(gone.length, come.length); k++) {
      const pair = make("div", "wb-row"), a = gone[k], b = come[k];
      pair.append(a ? half("-", a[1], a[3], "-") : half(""), b ? half("+", b[2], b[3], "+") : half(""));
      box.append(pair);
    }
  }
  return box;
}
export function stats(ins, del) {
  const box = make("span", "wb-stats");
  if (ins) box.append(make("span", "wb-ins", "+" + ins));
  if (del) box.append(make("span", "wb-del", "−" + del));
  return box;
}
function toggle(name, label, on, change) {
  const button = iconButton(name, label, () => {
    const next = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", String(next));
    change(next);
  });
  button.setAttribute("aria-pressed", String(on));
  return button;
}

// One changed file: its name and counts, and its lines when it opens. `read` brings the lines.
export function fileCard(file, {open, read, visit, keep}) {
  const box = make("section", "wb-file"), head = make("div", "wb-file-head");
  const fold = make("button", "wb-fold");
  fold.type = "button";
  const cut = file.path.lastIndexOf("/") + 1;
  const name = make("span", "wb-path");
  name.append(make("span", "wb-dir", file.path.slice(0, cut)), make("span", "wb-base", file.path.slice(cut)));
  fold.append(window.HuoIcon.el("right"), name);
  if (file.kind !== "modified") fold.append(make("span", "wb-kind", t(file.kind === "deleted" ? "deleted" : "new")));
  fold.append(stats(file.ins, file.del));
  head.append(fold);
  if (visit && file.kind !== "deleted") head.append(iconButton("file", t("open_file", {path: file.path}), () => visit(file.path)));
  const inner = make("div", "wb-file-body");
  box.append(head, inner);
  async function fill() {
    if (!inner.childElementCount) inner.replaceChildren(make("p", "wb-note", "…"));
    try {
      const got = await read(file.path);
      if (inner.querySelector(".wb-comment textarea")?.value.trim()) return;
      inner.replaceChildren(got.binary ? make("p", "wb-note", t("binary"))
        : got.rows.length ? drawRows(got.rows, file.path) : make("p", "wb-note", t("empty_file")));
      if (got.cut) inner.append(make("p", "wb-note", t("cut")));
    } catch (error) { inner.replaceChildren(failure(error.message, fill)); }
  }
  function set(on) {
    fold.setAttribute("aria-expanded", String(on));
    inner.hidden = !on;
    if (on) fill();
  }
  fold.addEventListener("click", () => {
    const on = !open.has(file.path);
    if (on) open.add(file.path); else open.delete(file.path);
    set(on);
  });
  keep?.({reload: () => { if (open.has(file.path)) fill(); }});
  set(open.has(file.path));
  return box;
}

// --------------------------------------------------------------- Terminal
// HX-23: xterm.js is big, so it loads the first time a terminal is asked for.
export function terminalModule() {
  const here = new URL(import.meta.url);
  return import(new URL("workbench-terminal.js" + here.search, here).href)
    .then(module => module.ready({make, iconButton, failure, addToMessage, t, version: here.search}));
}
if (document.querySelector("[data-terminal-toggle]")) surface("terminal", {title: t("terminal"), icon: "terminal", mount(body) {
  let view = null, shown = false;
  terminalModule().then(({mount}) => {
    view = mount(body, panel.folder);
    if (shown) view.show();
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Terminal failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(); },
    hide() { shown = false; view?.hide(); },
    refresh(moved) { if (moved) view?.moved(); },
    close() { view?.hide(); },
  };
}});

// --------------------------------------------------------------- Web view
// HX-24: a page of the PC. Its file loads the first time.
let webAsked = "";
surface("web", {title: t("web"), icon: "globe", mount(body) {
  let view = null, shown = false;
  const here = new URL(import.meta.url);
  import(new URL("workbench-web.js" + here.search, here).href).then(({mount}) => {
    view = mount(body, {make, iconButton, failure, ask, t, folder: panel.folder, sheet: () => panel.sheet(), close: () => panel.close()});
    if (shown) view.show(webAsked);
    webAsked = "";
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Web view failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(webAsked); if (view) webAsked = ""; },
    hide() { shown = false; view?.hide(); },
    close() { view?.close(); },
  };
}});
document.addEventListener("huo:web", event => { webAsked = event.detail; window.HuoPanel.open("web"); });

// ------------------------------------------------------------------- Work
// HX-04: what came out of the conversation, and what is inside each piece. Its file loads the first time.
surface("work", {title: t("work"), icon: "tasks", mount(body) {
  let view = null, shown = false;
  const here = new URL(import.meta.url);
  import(new URL("workbench-work.js" + here.search, here).href).then(({mount}) => {
    view = mount(body, {make, iconButton, failure, ask, stats, fileCard, t, thread: () => window.HuoThread?.() || ""});
    if (shown) view.show(panel.take());
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Work view failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(panel.take()); },
    hide() { shown = false; view?.hide(); },
    refresh(moved) { view?.refresh(moved); },
    close() { view?.hide(); },
  };
}});

// ---------------------------------------------------------------- Context
// HX-06: what Huo puts before the first message of this conversation. Its file loads the first time.
surface("context", {title: t("context"), icon: "layers", mount(body) {
  let view = null, shown = false;
  const here = new URL(import.meta.url);
  import(new URL("workbench-context.js" + here.search, here).href).then(({mount}) => {
    view = mount(body, {make, failure, ask, t, folder: panel.folder, visit: path => panel.pick("file:" + path)});
    if (shown) view.show();
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Context view failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(); },
    hide() { shown = false; view?.hide(); },
    refresh() { view?.refresh(); },
    close() { view?.close(); },
  };
}});

// ---------------------------------------------------------------- Changes
surface("changes", {title: t("changes"), icon: "diff", mount(body) {
  const bar = make("div", "wb-bar"), list = make("div", "wb-list");
  const scope = make("select", "wb-scope");
  scope.setAttribute("aria-label", t("changes"));
  const scopes = [["working", t("scope_working")], ["turn", t("scope_turn")], ["branch", t("scope_branch")]];
  scope.append(...scopes.map(([value, name]) => new Option(name, value)));
  scope.value = saved("scope", "working");
  if (!scope.value) scope.value = "working";
  const which = () => ({folder: panel.folder(), scope: scope.value, thread: window.HuoThread?.() || ""});
  const total = make("span", "wb-total");
  const open = new Set(), cards = new Map();
  let data = null, turn = 0;
  const all = iconButton("expand", t("expand"), () => {
    const wide = !data?.files.every(f => open.has(f.path));
    open.clear();
    if (wide) data.files.slice(0, 40).forEach(f => open.add(f.path));
    draw();
  });
  const split = toggle("columns", t("split"), view.split, on => { view.split = on; save(SPLIT, on); draw(); });
  split.classList.add("wb-wide-only");
  const wrap = toggle("wrap", t("wrap"), view.wrap, on => {
    view.wrap = on; save(WRAP, on); list.classList.toggle("no-wrap", !on);
  });
  bar.append(scope, total, make("span", "wb-gap"), iconButton("reload", t("refresh"), () => load()), all, split, wrap);
  const extra = make("div", "wb-actions");
  let git = null;
  // HX-21: the Git button, in its own file; without it the changes are still read.
  const here = new URL(import.meta.url);
  import(new URL("workbench-git.js" + here.search, here).href).then(({gitBar}) => {
    git = gitBar(extra, {make, iconButton, ask, stats, t, folder: panel.folder, changed: () => load(false)});
    git.look();
  }).catch(error => console.warn("Git button failed to load:", error?.name));
  body.append(bar, extra, list);
  list.classList.toggle("no-wrap", !view.wrap);
  scope.addEventListener("change", () => { save("scope", scope.value); open.clear(); load(); });

  async function load(state = true) {
    const mine = ++turn;
    if (state) git?.look();
    list.setAttribute("aria-busy", "true");
    try {
      const next = await ask("changes", which());
      if (mine !== turn) return;
      // The same answer keeps the page as he left it: open files, the scroll, a comment.
      if (JSON.stringify(next) !== JSON.stringify(data)) { data = next; cards.clear(); draw(); }
      else for (const card of cards.values()) card.reload?.();
      document.dispatchEvent(new CustomEvent("huo:changes", {detail: data}));
    } catch (error) {
      if (mine === turn) { data = null; list.replaceChildren(failure(error.message, () => load())); }
    } finally { if (mine === turn) list.removeAttribute("aria-busy"); }
  }
  function draw() {
    if (!data) return;
    const writing = list.querySelector(".wb-comment textarea");
    if (writing?.value.trim()) return;           // never under a comment he is writing
    const top = list.scrollTop;
    total.replaceChildren(stats(data.ins, data.del));
    const label = t(data.files.length && data.files.every(f => open.has(f.path)) ? "collapse" : "expand");
    all.title = label;
    all.setAttribute("aria-label", label);
    if (!data.git || !data.count) {
      list.replaceChildren(make("p", "wb-note", t(data.git ? "none" : "no_git")));
      return;
    }
    list.replaceChildren(...data.files.map(card));
    if (data.more) list.append(make("p", "wb-note", t("more", {n: data.more})));
    list.scrollTop = top;
  }
  const card = file => fileCard(file, {open, read: path => ask("patch", {...which(), path}),
    visit: path => panel.pick("file:" + path), keep: held => cards.set(file.path, held)});
  return {
    show() { if (!data) load(); },
    refresh(moved) { if (moved) { open.clear(); data = null; } load(); },
  };
}});

// ------------------------------------------------------------------ Files
surface("files", {title: t("files"), icon: "folder", mount(body) {
  const bar = make("div", "wb-bar"), list = make("div", "wb-list wb-tree");
  const search = make("input", "wb-search");
  search.type = "search";
  search.placeholder = t("search");
  search.setAttribute("aria-label", t("search"));
  bar.append(search, iconButton("reload", t("refresh"), () => load()));
  body.append(bar, list);
  let timer = 0, turn = 0, filled = false;
  const opened = new Set();
  function fileRow(path, name, depth, info = {}) {
    const row = make("button", "wb-entry" + (info.ignored ? " is-ignored" : ""));
    row.type = "button";
    row.style.setProperty("--depth", depth);
    row.append(window.HuoIcon.el(info.secret ? "lock" : "file"), make("span", "wb-base", name));
    if (info.dirname) row.append(make("span", "wb-dir", info.dirname));
    row.addEventListener("click", () => panel.pick("file:" + path));
    return row;
  }
  async function branch(into, path, depth) {
    const data = await ask("files", {folder: panel.folder(), path});
    into.replaceChildren(...data.entries.map(entry => {
      const full = path ? path + "/" + entry.name : entry.name;
      if (!entry.dir) return fileRow(full, entry.name, depth, entry);
      const box = make("div", ""), row = make("button", "wb-entry is-dir" + (entry.ignored ? " is-ignored" : ""));
      row.type = "button";
      row.dataset.path = full;
      row.style.setProperty("--depth", depth);
      row.append(window.HuoIcon.el("right"), make("span", "wb-base", entry.name));
      const inner = make("div", "");
      const set = on => {
        row.setAttribute("aria-expanded", String(on));
        inner.hidden = !on;
        if (on) { opened.add(full); branch(inner, full, depth + 1).catch(error => inner.replaceChildren(failure(error.message))); }
        else opened.delete(full);
      };
      row.addEventListener("click", () => set(row.getAttribute("aria-expanded") !== "true"));
      box.append(row, inner);
      set(opened.has(full));
      return box;
    }));
    if (!data.entries.length) into.append(make("p", "wb-note", "—"));
  }
  async function load() {
    const mine = ++turn, q = search.value.trim();
    filled = true;
    try {
      if (!q) { await branch(list, "", 0); return; }
      const {files} = await ask("search", {folder: panel.folder(), q});
      if (mine !== turn) return;
      list.replaceChildren(...files.map(path => {
        const cut = path.lastIndexOf("/") + 1;
        return fileRow(path, path.slice(cut), 0, {dirname: path.slice(0, cut)});
      }));
      if (!files.length) list.append(make("p", "wb-note", t("nothing")));
    } catch (error) { if (mine === turn) list.replaceChildren(failure(error.message, load)); }
  }
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 160); });
  search.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === "ArrowDown") { event.preventDefault(); list.querySelector("button")?.focus(); }
  });
  list.addEventListener("keydown", event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (!step) return;
    event.preventDefault();
    const rows = [...list.querySelectorAll(".wb-entry")].filter(row => row.offsetParent);
    (rows[rows.indexOf(document.activeElement) + step] || (step < 0 ? search : null))?.focus();
  });
  return {
    show() {
      const asked = panel.take()?.folder;            // HX-55: a folder named in an answer
      if (asked) {
        search.value = "";
        asked.split("/").forEach((_, i, all) => opened.add(all.slice(0, i + 1).join("/")));
        load().then(() => setTimeout(() => list.querySelector(`[data-path="${CSS.escape(asked)}"]`)?.scrollIntoView({block: "center"}), 120));
      } else if (!filled) load();
    },
    refresh(moved) { if (moved) { opened.clear(); search.value = ""; } if (filled) load(); },
  };
}});

// ---------------------------------------------------------------- one file
function fileView(body, path) {
  const bar = make("div", "wb-bar"), list = make("div", "wb-list");
  const name = make("span", "wb-path"), cut = path.lastIndexOf("/") + 1;
  name.title = path;
  name.append(make("span", "wb-dir", path.slice(0, cut)), make("span", "wb-base", path.slice(cut)));
  let text = "", drawn = null;
  const copy = iconButton("copy", t("copy"), () => window.BatonNotify.copyAndTell(text));
  const wrap = toggle("wrap", t("wrap"), view.wrap, on => { view.wrap = on; save(WRAP, on); list.classList.toggle("no-wrap", !on); });
  const outside = window.HuoEditor ? [iconButton("outside", window.HuoEditor.label(), () => window.HuoEditor.open(path))] : [];
  bar.append(name, make("span", "wb-gap"), ...outside, iconButton("at", t("mention"), () => addToMessage("`" + path + "` ")), copy, wrap);
  body.append(bar, list);
  async function load() {
    list.classList.toggle("no-wrap", !view.wrap);
    try {
      const got = await ask("file", {folder: panel.folder(), path});
      copy.hidden = wrap.hidden = got.kind !== "text";
      const key = JSON.stringify([got.text, got.kind, got.size]);
      if (key === drawn || list.querySelector(".wb-comment textarea")?.value.trim()) return;
      drawn = key;
      if (got.kind === "image" && !got.cut) {
        const image = make("img", "wb-image");
        image.alt = path;
        image.tabIndex = 0;
        image.setAttribute("role", "button");
        image.src = "/api/workbench/image?" + new URLSearchParams({folder: panel.folder(), path, v: got.size});
        list.replaceChildren(image);
        return;
      }
      if (got.kind !== "text") { list.replaceChildren(make("p", "wb-note", t(got.cut ? "cut" : "binary"))); return; }
      text = got.text;
      if (!text) { list.replaceChildren(make("p", "wb-note", t("empty_file"))); return; }
      const code = make("div", "wb-code is-file");
      code.tabIndex = 0;
      code.setAttribute("role", "region");
      code.setAttribute("aria-label", path);
      text.replace(/\n$/, "").split("\n").forEach((line, i) => {
        const row = make("div", "wb-row");
        row.append(number(path, i + 1, line, "+"), make("span", "wb-text", line));
        code.append(row);
      });
      list.replaceChildren(code);
      if (got.cut) list.append(make("p", "wb-note", t("cut")));
    } catch (error) { drawn = null; list.replaceChildren(failure(error.message, load)); }
  }
  // HX-55: opened at a line, from an answer or the terminal.
  async function reveal(line) {
    await first;
    const row = line && list.querySelectorAll(".wb-row")[line - 1];
    if (!row) return;
    list.querySelectorAll(".is-said").forEach(one => one.classList.remove("is-said"));
    row.classList.add("is-said");
    row.scrollIntoView({block: "center"});
  }
  const first = load();
  return {refresh: load, show() { const what = panel.take(); if (what?.line) reveal(what.line); }};
}
