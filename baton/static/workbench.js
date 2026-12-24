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
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : t("failed")), {status: response.status, data});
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
const here = new URL(import.meta.url);
const views = await import(new URL("workbench-views.js" + here.search, here).href);
const {reading} = await import(new URL("workbench-diff.js" + here.search, here).href);
const surfaces = new Map();
const LETTERS = {terminal: "T", web: "B", files: "F", changes: "D", pulls: "P", work: "W", agents: "A", context: "C", find: "S", helper: "H"};
// HX-92: what is not of the folder and is only read: a file that went with a message, or one outside
// that he opened by hand. Tab -> where it is asked for. They are not kept for the next visit.
const loose = new Map();
export function surface(id, info) {
  surfaces.set(id, info);
  if (panel.built) panel.offer();
}

const panel = {
  root: document.querySelector("[data-workbench]"),
  shell: document.querySelector("[data-chat-shell]"),
  asked: null,                  // what the opened tab should show first (HX-04)
  take() { const what = this.asked; this.asked = null; return what; },
  tabs: [], closed: [], active: "", built: false, live: new Map(), folder: () => "",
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
      if (!this.active) this.letter(event);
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
    const held = loose.get(id);
    if (held) return {title: held.title, icon: held.icon, hint: held.path, mount: body => fileView(body, held.path, held)};
    if (id.startsWith("visual:")) return window.HuoVisual?.tab(id.slice(7));       // HX-63: one of this conversation
    return surfaces.get(id);
  },
  // HX-92: {at: "<chat>/<file>", name} of a message.
  attached({at, name}) {
    const id = "attached:" + at, cut = at.indexOf("/");
    loose.set(id, {key: "attached:" + at.slice(0, cut), name: at.slice(cut + 1), title: name, path: name, icon: "clip"});
    this.pick(id);
  },
  outside(said = "", line = 0, opener = document.activeElement) {
    import(new URL("workbench-outside.js" + here.search, here).href).then(({choose}) => choose(said, opener, {make, t, ask, csrf: csrf(), open: got => {
      const id = "outside:" + got.path;
      loose.set(id, {key: got.folder, name: got.name, title: got.name, path: got.path, icon: "outside"});
      if (this.live.has(id)) this.drop(id);          // asked again: with its new ticket
      this.asked = {line};
      this.pick(id);
    }})).catch(error => window.BatonNotify.toast(t("failed"), {kind: "bad"}) || console.warn("Outside files failed to load:", error?.name));
  },
  // The frame around the chat follows it too. A class and not `:root:has()`: with one of those the browser looks at the
  // whole page again with each piece of an answer (tests/test_hx107_use.py).
  say() { for (const name of ["has-panel", "wb-max"]) document.documentElement.classList.toggle(name, this.shell.classList.contains(name)); },
  width(px) {
    const top = Math.max(360, Math.min(innerWidth * .7, innerWidth - 752));      // what is left holds the rail, the list and the conversation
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
    this.say();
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
      tab.dataset.tab = id;
      tab.addEventListener("pointerdown", event => this.carry(event, tab));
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
      tab.addEventListener("contextmenu", event => { event.preventDefault(); this.menu(id, pick); });
      const shut = iconButton("x", t("close_tab", {name: info.title}), () => this.drop(id));
      shut.tabIndex = on ? 0 : -1;
      tab.append(pick, shut);
      return tab;
    }));
    this.strip.querySelector(".is-active")?.scrollIntoView({block: "nearest", inline: "nearest"});
    save("tabs", this.tabs.filter(id => !loose.has(id)));
    save("active", this.active);
  },
  // HX-94: a tab goes to another place with the mouse. With a finger or the keyboard, from its menu.
  carry(event, tab) {
    if (event.button || event.pointerType !== "mouse" || this.tabs.length < 2 || event.target.closest(".wb-icon")) return;
    const from = event.clientX, strip = this.strip;
    let moving = false;
    const move = e => {
      if (!tab.isConnected) return;
      if (!moving) {
        if (Math.abs(e.clientX - from) < 6) return;
        moving = true;
        strip.setPointerCapture(e.pointerId);              // and the press that ends it picks nothing
        tab.classList.add("is-carried");
      }
      const edge = strip.getBoundingClientRect();
      if (e.clientX > edge.right - 24) strip.scrollLeft += 12; else if (e.clientX < edge.left + 24) strip.scrollLeft -= 12;
      const next = [...strip.children].find(one => { const r = one.getBoundingClientRect(); return one !== tab && e.clientX < r.left + r.width / 2; }) || null;
      if (next !== tab.nextElementSibling) strip.insertBefore(tab, next);
    };
    const end = () => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", end);
      removeEventListener("pointercancel", end);
      if (moving && tab.isConnected) this.order([...strip.children].map(one => one.dataset.tab));
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", end);
    addEventListener("pointercancel", end);
  },
  order(ids) {
    this.tabs = ids;
    this.draw();
  },
  shift(id, step) {
    const ids = this.tabs.filter(one => one !== id);
    ids.splice(this.tabs.indexOf(id) + step, 0, id);
    this.order(ids);
    this.strip.querySelector(`[data-tab="${CSS.escape(id)}"] .wb-tab-name`)?.focus();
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
  // HX-56: right-click or a long press on a tab.
  menu(id, from) {
    const at = this.tabs.indexOf(id), shut = ids => ids.forEach(one => this.drop(one));
    window.HuoMenu.open(from, this.info(id).title, [
      {text: t("tab_close"), icon: "x", run: () => this.drop(id)},
      ...(this.tabs.length > 1 ? [{text: t("tab_others"), icon: "x", run: () => shut(this.tabs.filter(one => one !== id))}] : []),
      ...(at < this.tabs.length - 1 ? [{text: t("tab_right"), icon: "x", run: () => shut(this.tabs.slice(at + 1))}] : []),
      ...(this.tabs.length > 1 ? [null] : []),
      ...(at > 0 ? [{text: t("tab_before"), icon: "left", run: () => this.shift(id, -1)}] : []),
      ...(at < this.tabs.length - 1 ? [{text: t("tab_after"), icon: "right", run: () => this.shift(id, 1)}] : []),
      ...(this.closed.length ? [null, {text: t("tab_back", {name: this.info(this.closed.at(-1)).title}), icon: "undo", run: () => this.pick(this.closed.pop())}] : []),
      ...(/^(?:file|outside):/.test(id) ? [null, {text: t("copy_path"), icon: "copy", run: () => window.BatonNotify.copyAndTell(id.slice(id.indexOf(":") + 1))}] : []),
    ]);
  },
  shown() { this.live.get(this.active)?.show?.(); },
  drop(id) {
    const at = this.tabs.indexOf(id);
    if (at < 0) return;
    const part = this.live.get(id);
    if ((this.info(id).leave && !this.info(id).leave()) || (part?.leave && !part.leave())) return;
    this.tabs.splice(at, 1);
    this.closed = [...this.closed.filter(one => one !== id), id].slice(-10);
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
      if (LETTERS[id]) {
        const key = make("kbd", "", LETTERS[id]);
        key.setAttribute("aria-hidden", "true");
        row.append(key);
        row.setAttribute("aria-keyshortcuts", LETTERS[id]);
      }
      row.dataset.surface = id;
      row.addEventListener("click", () => this.start(id));
      box.append(row);
    }
    this.body.append(box);
  },
  start(id) {
    this.pick(id);
    this.strip.querySelector("[aria-selected=true]")?.focus();
  },
  // HX-94: with that list in sight, a letter opens one and the arrows go through it.
  letter(event) {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.target.closest("input, textarea, select, [contenteditable]")) return;
    const rows = [...this.body.querySelectorAll(".wb-start-row")], step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    const one = event.shiftKey ? null : rows.find(row => LETTERS[row.dataset.surface] === event.key.toUpperCase());
    if (!rows.length || !(one || step)) return;
    event.preventDefault();
    event.stopPropagation();
    if (one) { this.start(one.dataset.surface); return; }
    const at = rows.indexOf(document.activeElement);
    rows[at < 0 ? (step > 0 ? 0 : rows.length - 1) : (at + step + rows.length) % rows.length].focus();
  },
  show(id) {
    this.root.hidden = false;
    this.shell.classList.add("has-panel");
    this.say();
    if (id) this.pick(id); else this.shown();
    if (this.sheet()) this.strip.querySelector("[aria-selected=true]")?.focus();
    document.dispatchEvent(new CustomEvent("huo:panel", {detail: true}));
  },
  close(back) {
    this.root.hidden = true;
    this.live.get(this.active)?.hide?.();
    this.shell.classList.remove("has-panel", "wb-max");
    this.say();
    document.dispatchEvent(new CustomEvent("huo:panel", {detail: false}));
    if (back) document.querySelector("[data-panel-toggle]")?.focus();
  },
  // The conversation, its folder or its files changed.
  refresh(moved) {
    if (moved) {
      this.tabs.filter(id => /^(?:file|visual|attached):/.test(id)).forEach(id => {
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
const view = {wrap: saved(WRAP, true), split: saved(SPLIT, false), spaces: saved("spaces", true), drawn: saved("drawn", true), code: saved("code", false)};
// A comment on a line or on several: dragging over the numbers, Shift+click, or its own + and −.
const follow = (button, step) => {
  const {side} = button._line;
  for (let row = step > 0 ? button.closest(".wb-row").nextElementSibling : button.closest(".wb-row").previousElementSibling; row;
    row = step > 0 ? row.nextElementSibling : row.previousElementSibling) {
    if (row.classList.contains("wb-comment")) continue;
    if (row.classList.contains("is-hunk")) return null;
    const next = [...row.querySelectorAll("button.wb-n")].find(one => one._line.side === side);
    if (next) return next;
  }
  return null;
};
function between(a, b) {
  if (b.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_FOLLOWING) [a, b] = [b, a];
  const picked = [a];
  while (picked.at(-1) !== b) {
    const next = follow(picked.at(-1), 1);
    if (!next) return null;
    picked.push(next);
  }
  return picked;
}
const mark = (box, picked) => {
  box.querySelectorAll(".is-picked").forEach(row => row.classList.remove("is-picked"));
  picked?.forEach(button => button.closest(".wb-row").classList.add("is-picked"));
};
let lastPicked = null;
function commentOn(picked) {
  const box = picked[0].closest(".wb-code"), {path, side} = picked[0]._line, after = picked.at(-1).closest(".wb-row");
  lastPicked = picked[0];
  if (after.nextElementSibling?.classList.contains("wb-comment")) { after.nextElementSibling.querySelector("textarea").focus(); return; }
  const own = box._comment;                              // HX-66: on a pull request it goes there, not to his message
  const form = make("form", "wb-comment"), area = make("textarea"), where = make("span", "wb-comment-where");
  const less = iconButton("minus", t("comment_less"), () => { if (picked.length > 1) { picked.pop(); say(); } });
  const more = iconButton("plus", t("comment_more"), () => { const next = follow(picked.at(-1), 1); if (next) { picked.push(next); say(); } });
  const lines = () => { const [a, b] = [picked[0]._line.line, picked.at(-1)._line.line]; return a === b ? String(a) : a + "-" + b; };
  function say() {
    where.textContent = picked.length > 1 ? t("comment_lines", {n: lines()}) : t("comment", {n: lines()});
    area.setAttribute("aria-label", where.textContent);
    less.disabled = picked.length < 2;
    more.disabled = !follow(picked.at(-1), 1);
    mark(box, picked);
    picked.at(-1).closest(".wb-row").after(form);
  }
  area.rows = 2;
  area.placeholder = t("comment_ph");
  const send = make("button", "btn small", own ? own.add : t("comment_add")), stop = make("button", "btn ghost small", t("cancel"));
  stop.type = "button";
  const bar = make("div", "wb-comment-bar"), top = make("div", "wb-comment-top");
  top.append(where, less, more);
  bar.append(stop, ...(own ? [own.now(() => said(area.value.trim()))] : []), send);
  form.append(top, area, bar);
  const done = () => { form.remove(); mark(box, null); picked[0].focus(); };
  const said = text => ({path, side, line: picked.at(-1)._line.line, start: picked[0]._line.line, text, done});
  stop.addEventListener("click", done);
  form.addEventListener("keydown", event => {
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); done(); }
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); form.requestSubmit(); }
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    const words = area.value.trim();
    if (!words) { area.focus(); return; }
    form.remove();
    mark(box, null);
    if (own) { own.keep(said(words)); return; }
    const quoted = picked.slice(0, 12).map(one => "> " + (picked.length > 1 ? one._line.text.replace(/\s+$/, "") : one._line.text.trim()).slice(0, 300));
    if (picked.length > 12) quoted.push("> …");
    addToMessage("`" + path + ":" + lines() + (side === "-" ? " (" + t("deleted").toLowerCase() + ")" : "") + "`\n" + quoted.join("\n") + "\n\n" + words);
  });
  say();
  area.focus();
}
let dragged = null;
document.addEventListener("pointerover", event => {
  const row = dragged && event.target.closest?.(".wb-row");
  const over = row && [...row.querySelectorAll("button.wb-n")].find(one => one._line.side === dragged.from._line.side);
  const picked = over && over.closest(".wb-code") === dragged.box && between(dragged.from, over);
  if (picked) { dragged.picked = picked; mark(dragged.box, picked); }
});
document.addEventListener("pointerup", () => {
  if (dragged?.picked.length > 1) { commentOn(dragged.picked); dragged.opened = true; }
  const was = dragged;
  setTimeout(() => { if (dragged === was) dragged = null; });       // after the click of this press
});
function number(path, line, text, side) {
  if (line == null) return make("span", "wb-n");
  const button = make("button", "wb-n", line);
  button.type = "button";
  button.tabIndex = -1;
  button._line = {path, line, text, side};
  button.setAttribute("aria-label", t("comment", {n: line}));
  button.addEventListener("pointerdown", event => {
    if (event.pointerType !== "mouse" || event.button) return;
    event.preventDefault();                              // numbers, not a selection of text
    dragged = {from: button, box: button.closest(".wb-code"), picked: [button]};
  });
  button.addEventListener("click", event => {
    if (dragged?.opened) return;
    const since = event.shiftKey && lastPicked?.isConnected && lastPicked !== button && lastPicked._line.side === side
      && lastPicked.closest(".wb-code") === button.closest(".wb-code") && between(lastPicked, button);
    commentOn(since || [button]);
  });
  return button;
}
// The words of a line, with its colours when its language is known. `at`: which of the rows it is (workbench-diff.js).
function words(text, html, at) {
  const node = make("span", "wb-text", html === undefined ? text : null);
  node._at = at;
  if (html !== undefined) node.innerHTML = html;           // code-colour.js escaped it
  return node;
}
const CLASS = {"+": "is-add", "-": "is-del", "@": "is-hunk", " ": ""};
function drawRows(rows, path) {
  const box = make("div", "wb-code");
  box._path = path;
  box.tabIndex = 0;
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", path);
  const html = views.paintRows(rows, views.languageOf(path)) || [];
  if (view.split && !panel.sheet()) return drawSplit(box, rows, path, html);
  for (const [i, [kind, old, now, text]] of rows.entries()) {
    const row = make("div", "wb-row " + CLASS[kind]);
    if (kind === "@") row.append(make("span", "wb-hunk", text || "⋯"));
    else {
      const first = make("span", "wb-n", old ?? "");
      if (kind === "-") row.append(number(path, old, text, "-"), make("span", "wb-n"));
      else row.append(first, number(path, now, text, "+"));
      row.append(make("span", "wb-mark", kind), words(text, html[i], i));
    }
    box.append(row);
  }
  return box;
}
// HX-89: the tree of the changed files and the search in their lines, over the cards in `cards`.
export const readingOf = (cards, more) => reading({make, iconButton, stats, t, open: saved("tree", false), keep: on => save("tree", on),
  async reveal(path) { const held = cards().get(path); await held?.reveal(); return held?.box; }, ...more});
// Two columns: a run of removed lines beside the run of added ones that follows it.
function drawSplit(box, rows, path, html) {
  box.classList.add("is-split");
  const half = (cell, line, text, side, at) => {
    const part = make("div", "wb-half " + (cell === " " ? "" : CLASS[cell] || "is-void"));
    if (cell) part.append(number(path, line, text, side), words(text, html[at], at));
    return part;
  };
  let i = 0;
  while (i < rows.length) {
    const [kind, old, now, text] = rows[i];
    const row = make("div", "wb-row");
    if (kind === "@") { row.classList.add("is-hunk"); row.append(make("span", "wb-hunk", text || "⋯")); box.append(row); i++; continue; }
    if (kind === " ") { row.append(half(" ", old, text, "-", i), half(" ", now, text, "+", i)); box.append(row); i++; continue; }
    const gone = [], come = [];
    while (rows[i]?.[0] === "-") gone.push([...rows[i], i++]);
    while (rows[i]?.[0] === "+") come.push([...rows[i], i++]);
    for (let k = 0; k < Math.max(gone.length, come.length); k++) {
      const pair = make("div", "wb-row"), a = gone[k], b = come[k];
      pair.append(a ? half("-", a[1], a[3], "-", a[4]) : half(""), b ? half("+", b[2], b[3], "+", b[4]) : half(""));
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

// One changed file: its name and counts, and its lines when it opens. `read` brings the lines; `drawn` adds to them (HX-66).
export function fileCard(file, {open, read, visit, keep, drawn}) {
  const box = make("section", "wb-file"), head = make("div", "wb-file-head");
  box.dataset.file = file.path;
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
  let filling = null;
  box.append(head, inner);
  const fill = () => filling = lines();
  async function lines() {
    if (!inner.childElementCount) inner.replaceChildren(make("p", "wb-note", "…"));
    try {
      const got = await read(file.path);
      if (inner.querySelector(".wb-comment textarea")?.value.trim()) return;
      const code = !got.binary && got.rows.length ? drawRows(got.rows, file.path) : null;
      inner.replaceChildren(code || make("p", "wb-note", got.note || t(got.binary ? "binary" : got.only_spaces ? "only_spaces" : "empty_file")));
      if (code) drawn?.(code, file.path);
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
  // `reveal`: open, and its lines drawn.
  keep?.({box, reload: () => { if (open.has(file.path)) fill(); }, set, head, reveal() { if (!open.has(file.path)) { open.add(file.path); set(true); } return filling; }});
  set(open.has(file.path));
  return box;
}

// --------------------------------------------------------------- Terminal
// HX-23: xterm.js is big, so it loads the first time a terminal is asked for.
export function terminalModule() {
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
  import(new URL("workbench-web.js" + here.search, here).href).then(async ({mount}) => {
    view = await mount(body, {make, iconButton, failure, ask, t, folder: panel.folder, sheet: () => panel.sheet(), close: () => panel.close()});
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

// ----------------------------------------------------------------- Subagents
// HX-61: what each subagent of this conversation says and does. Its file loads the first time.
surface("agents", {title: t("agents"), icon: "bot", mount(body) {
  let view = null, shown = false;
  import(new URL("workbench-agents.js" + here.search, here).href).then(({mount}) => {
    view = mount(body, {make, iconButton, failure, ask, t, thread: () => window.HuoThread?.() || ""});
    if (shown) view.show(panel.take());
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Subagents view failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(panel.take()); },
    hide() { shown = false; view?.hide(); },
    close() { view?.hide(); },
  };
}});

// ---------------------------------------------------------------- Context
// HX-06: what Huo puts before the first message of this conversation. Its file loads the first time.
surface("context", {title: t("context"), icon: "layers", mount(body) {
  let view = null, shown = false;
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

// ---------------------------------------------------------------- Helpers
// HX-112: the home of the helper this conversation is of. Its file loads the first time.
surface("helper", {title: t("helper"), icon: "helpers", mount(body) {
  let view = null, shown = false;
  import(new URL("workbench-aide.js" + here.search, here).href).then(({mount}) => mount(body, {csrf: document.querySelector('meta[name="huo-csrf"]')?.content || ""})).then(its => {
    view = its;
    if (shown) view.show();
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Helpers view failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(); },
    hide() { shown = false; view?.hide(); },
    close() { view?.hide(); },
  };
}});

// ---------------------------------------------------------------- Changes
surface("changes", {title: t("changes"), icon: "diff", mount(body) {
  const bar = make("div", "wb-bar"), sub = make("div", "wb-sub"), list = make("div", "wb-list");
  const scope = make("select", "wb-scope");
  scope.setAttribute("aria-label", t("changes"));
  const scopes = [["working", t("scope_working")], ["turn", t("scope_turns")], ["branch", t("scope_branch")], ["commits", t("scope_commits")]];
  scope.append(...scopes.map(([value, name]) => new Option(name, value)));
  scope.value = saved("scope", "working");
  if (!scope.value) scope.value = "working";
  // HX-65: what he chose in each one: a turn (0, the latest), a commit ("", their list) and the
  // other side of the comparison (null, the main branch).
  const chose = {turn: 0, commit: "", base: null, exact: false, pending: saved("pending", true)};
  let turns = null, picking = false, of = "";
  const which = () => ({folder: panel.folder(), scope: scope.value === "commits" ? "commit" : scope.value, thread: window.HuoThread?.() || "", spaces: view.spaces,
    ...(scope.value === "turn" && chose.turn ? {at: chose.turn} : {}), ...(scope.value === "commits" ? {at: chose.commit} : {}),
    ...(scope.value === "branch" ? {at: chose.base?.ref || "", exact: chose.exact, committed: !chose.pending} : {})});
  const listing = () => scope.value === "commits" && !chose.commit || scope.value === "turn" && picking;
  const total = make("span", "wb-total");
  const open = new Set(), cards = new Map();
  let data = null, turn = 0;
  const all = iconButton("expand", t("expand"), () => {
    const wide = !inSight().every(f => open.has(f.path));
    open.clear();
    if (wide) inSight().slice(0, 40).forEach(f => open.add(f.path));
    draw();
  });
  const again = () => { data = null; open.clear(); load(false); };
  const looks = iconButton("sliders", t("looks"), () => window.HuoMenu.open(looks, t("looks"), [
    {text: t("wrap"), icon: "wrap", on: view.wrap, run: () => { view.wrap = !view.wrap; save(WRAP, view.wrap); list.classList.toggle("no-wrap", !view.wrap); }},
    ...(panel.sheet() ? [] : [{text: t("split"), icon: "columns", on: view.split, run: () => { view.split = !view.split; save(SPLIT, view.split); draw(); }}]),
    {text: t("only_code"), icon: "code", on: view.code, run: () => { view.code = !view.code; save("code", view.code); draw(); }},
    {text: t("no_spaces"), icon: "space", on: !view.spaces, run: () => { view.spaces = !view.spaces; save("spaces", view.spaces); data = null; load(false); }},
    ...(scope.value === "branch" ? [null, {text: t("base_pending"), icon: "edit", on: chose.pending, run: () => { chose.pending = !chose.pending; save("pending", chose.pending); again(); }},
      {text: t("base_exact"), icon: "columns", on: chose.exact, run: () => { chose.exact = !chose.exact; again(); }}] : [])]));
  looks.setAttribute("aria-haspopup", "menu");
  const patch = path => ask("patch", {...which(), path});
  const read = readingOf(() => cards, {read: patch, root: () => list, scroller: () => list}), both = make("div", "wb-read"), beside = make("div", "wb-beside");
  bar.append(scope, total, make("span", "wb-gap"), iconButton("reload", t("refresh"), () => load()), ...read.buttons, all, looks);
  body.addEventListener("keydown", read.keys);
  const extra = make("div", "wb-actions");
  // HX-21: the Git button, in its own file; without it the changes are still read.
  const git = import(new URL("workbench-git.js" + here.search, here).href).then(({gitBar}) => {
    const made = gitBar(extra, {make, iconButton, ask, stats, t, folder: panel.folder, changed: () => load(false)});
    made.look();
    return made;
  }).catch(error => { console.warn("Git button failed to load:", error?.name); });
  let past = null;
  const history = () => past ||= Promise.all(["workbench-history.js", "branches.js"].map(name => import(new URL(name + here.search, here).href)))
    .then(([{lists}, {since}]) => lists({make, failure, ask, t, since, folder: panel.folder, thread: () => window.HuoThread?.() || "", commit: () => seen}))
    .catch(error => { past = null; throw error; });
  let seen = "";                                    // the commit he was reading, marked in the list
  beside.append(read.tree, list);
  both.append(beside);
  body.append(bar, extra, sub, read.bar, both);
  sub.hidden = true;
  list.classList.toggle("no-wrap", !view.wrap);
  function to(value, more = {}, look = true) {
    Object.assign(chose, {turn: 0, commit: ""}, more);
    scope.value = value;
    save("scope", value);
    picking = false;
    data = null;
    open.clear();
    sub.hidden = true;
    list.replaceChildren(make("p", "wb-note", "…"));
    return look && load();
  }
  scope.addEventListener("change", () => to(scope.value));

  async function load(state = true) {
    const mine = ++turn, chat = window.HuoThread?.() || "";
    if (chat !== of) { of = chat; chose.turn = 0; picking = false; }          // a turn is of one conversation
    if (state) git.then(made => made?.look());
    list.setAttribute("aria-busy", "true");
    all.hidden = total.hidden = listing();
    if (listing()) read.files(null);
    try {
      if (scope.value === "commits" || scope.value === "turn") {
        const part = await history();
        if (mine !== turn) return;
        if (scope.value === "commits" && !chose.commit) {
          sub.hidden = true;
          await part.commits(list, sha => { seen = chose.commit = sha; again(); });
          return;
        }
        if (scope.value === "turn") turns = await part.turns();
        if (mine !== turn) return;
        if (picking) { part.turnList(list, turns, chose.turn, one => { chose.turn = one.id; picking = false; again(); }); above(part); return; }
      }
      const next = await ask("changes", which());
      if (mine !== turn) return;
      // The same answer keeps the page as he left it: open files, the scroll, a comment.
      if (JSON.stringify(next) !== JSON.stringify(data)) { data = next; cards.clear(); draw(); }
      else { for (const card of cards.values()) card.reload?.(); read.files(inSight()); }
      above(past && await past);
      document.dispatchEvent(new CustomEvent("huo:changes", {detail: data}));
    } catch (error) {
      if (mine !== turn) return;
      data = null;
      read.files(null);
      list.replaceChildren(failure(error.message, () => load()));
      if (scope.value === "turn") above(past && await past.catch(() => null));        // silent: what failed is on the page already
    } finally { if (mine === turn) list.removeAttribute("aria-busy"); }
  }
  // HX-65: the line that says which turn, which commit or since when, and changes it.
  function above(part) {
    const kept = sub.contains(document.activeElement) ? document.activeElement.dataset.part : "";
    const parts = {turn: turnLine, commits: commitLine, branch: baseLine}[scope.value]?.(part) || [];
    sub.replaceChildren(...parts);
    sub.hidden = !parts.length;
    if (kept) sub.querySelector(`[data-part="${kept}"]:not(:disabled), button`)?.focus();
  }
  const piece = (node, name) => { node.dataset.part = name; return node; };
  function chooser(icon, words, side, label, run) {
    const button = piece(make("button", "wb-sub-pick"), "pick");
    button.type = "button";
    button.title = label;
    button.append(window.HuoIcon.el(icon), make("span", "wb-sub-name", words), ...(side ? [make("span", "wb-past-at", side)] : []), window.HuoIcon.el("down"));
    button.addEventListener("click", () => run(button));
    return button;
  }
  function turnLine(part) {
    const good = (turns || []).filter(one => one.saved), at = Math.max(0, chose.turn ? good.findIndex(one => one.id === chose.turn) : 0), one = good[at];
    if (!turns?.length) return [];
    const go = (name, label, to) => {
      const button = piece(iconButton(name, label, () => { chose.turn = to.id; picking = false; again(); }), name);
      button.disabled = !to || picking;
      return button;
    };
    const pick = chooser("clock", one && !picking ? t("turn_n", {n: one.n}) + (one.text ? ": " + one.text : "") : t("turn_all"), "", t("turn_all"), () => { picking = !picking; again(); });
    pick.setAttribute("aria-expanded", String(picking));
    if (one) pick.title = part.when(one.at) + (one.text ? "\n" + one.text : "");
    const back = one?.message && !picking ? [piece(iconButton("undo", t("turn_back"), event => window.HuoRewind(one.message, event.currentTarget)), "undo")] : [];
    return [pick, go("left", t("turn_older"), good[at + 1]), go("right", t("turn_newer"), good[at - 1]), ...back];
  }
  function commitLine() {
    const one = data?.commit;
    if (!one) return chose.commit ? [iconButton("left", t("commits_back"), () => to("commits"))] : [];
    const words = make("div", "wb-sub-commit"), about = make("span", "wb-past-about");
    about.append(make("code", "", one.sha.slice(0, 8)), make("span", "wb-past-who", one.author), make("span", "", new Date(one.at * 1000).toLocaleString(document.documentElement.lang || undefined, {dateStyle: "medium", timeStyle: "short"})));
    words.append(make("strong", "", one.subject), about);
    const more = piece(iconButton("more", t("commit_more"), () => window.HuoMenu.open(more, t("commit_more"), [
      {text: t("commit_compare"), icon: "diff", run: () => to("branch", {base: {ref: one.sha, name: one.sha.slice(0, 8)}})},
      {text: t("commit_branch"), icon: "branch", run: () => window.HuoBranches.open(more, {name: one.sha, say: one.sha.slice(0, 8)})},
      ...(one.url ? [{text: t("commit_view"), icon: "outside", run: () => window.open(one.url, "_blank", "noopener")}] : [])])), "more");
    more.setAttribute("aria-haspopup", "menu");
    return [piece(iconButton("left", t("commits_back"), () => to("commits")), "left"), words,
      piece(iconButton("copy", t("commit_copy"), () => window.BatonNotify.copyAndTell(one.sha)), "copy"), more];
  }
  function baseLine() {
    if (!data?.git) return [];
    const name = chose.base?.name || data.base;
    if (!name) return [];
    return [chooser("branch", t(chose.exact ? "base_as" : "base_since", {name}), "", t("base_pick"), button => window.HuoBranches.open(button, {title: t("base_pick"),
      value: chose.base?.ref || "", auto: t("base_auto", {name: chose.base ? data.main || "" : data.base}), pick: one => { chose.base = one; again(); }}))];
  }
  // "Only code": without the tests and what a program writes. They are counted apart, never dropped in silence.
  const inSight = () => (data?.files || []).filter(f => !view.code || !f.aside);
  function aside(n) {
    const note = make("p", "wb-note wb-aside", n === 1 ? t("aside_one") : t("aside", {n})), show = make("button", "btn ghost small", t("aside_show"));
    show.type = "button";
    show.addEventListener("click", () => { view.code = false; save("code", false); draw(); });
    note.append(show);
    return note;
  }
  function draw() {
    if (!data) return;
    const writing = list.querySelector(".wb-comment textarea");
    if (writing?.value.trim()) return;           // never under a comment he is writing
    const top = list.scrollTop, files = inSight(), away = data.files.length - files.length, sum = key => files.reduce((n, f) => n + f[key], 0);
    total.replaceChildren(away ? stats(sum("ins"), sum("del")) : stats(data.ins, data.del));
    const label = t(files.length && files.every(f => open.has(f.path)) ? "collapse" : "expand");
    all.title = label;
    all.setAttribute("aria-label", label);
    const said = data.commit && (data.commit.body || data.commit.merge) ? [make("p", "wb-commit-text", data.commit.body || t("commit_merge"))] : [];
    if (!data.git || !data.count) {
      read.files(null);
      list.replaceChildren(...said, make("p", "wb-note", t(data.git ? "none" : "no_git")));
      return;
    }
    list.replaceChildren(...said, ...files.map(card), ...(away ? [aside(away)] : []));
    if (data.more) list.append(make("p", "wb-note", t("more", {n: data.more})));
    list.scrollTop = top;
    read.files(files);
  }
  const card = file => fileCard(file, {open, read: patch, drawn: read.drawn,
    visit: path => panel.pick("file:" + path), keep: held => cards.set(file.path, held)});
  let opening = null;
  // What opened the tab: a message's turn, a branch to compare with, or a commit to make.
  async function asked(what) {
    if (what.against) return to("branch", {base: what.against});
    if (what.latest) return to("turn");                                 // HX-89: a turn of his ended (workbench-loader.js)
    if (what.commit) { await to("working"); return (await git)?.commit(); }
    to("turn", {}, false);
    const mine = ++turn;
    try {
      const own = (await (await history()).turns()).find(one => one.messages.includes(what.message));
      if (mine !== turn) return;
      of = window.HuoThread?.() || "";
      chose.turn = own?.id || 0;
      if (own?.saved) load(); else list.replaceChildren(make("p", "wb-note", t("err_turn_none")));
    } catch (error) { if (mine === turn) list.replaceChildren(failure(error.message, () => asked(what))); }
  }
  return {
    // What was asked may be for the tab that opens next. And this one is shown twice when the panel
    // opens with it: the second time does not undo the first.
    show() { const what = ["against", "commit", "message", "latest"].some(name => panel.asked?.[name]) && panel.take(); if (what) opening = asked(what).finally(() => { opening = null; }); else if (opening) return; else if (!data && !listing()) load(); else if (listing() && !list.querySelector(".wb-past")) load(); },
    refresh(moved) { if (moved) { Object.assign(chose, {turn: 0, commit: "", base: null}); picking = false; seen = ""; open.clear(); data = null; } load(); },
  };
}});

// ------------------------------------------------------------------ Files
surface("files", {title: t("files"), icon: "folder", mount(body) {
  const bar = make("div", "wb-bar"), list = make("div", "wb-list wb-tree");
  const search = make("input", "wb-search");
  search.type = "search";
  search.placeholder = t("search");
  search.setAttribute("aria-label", t("search"));
  bar.append(search, iconButton("text-search", t("find"), () => { panel.asked = {focus: true, q: search.value.trim()}; panel.pick("find"); }),
    ...(window.HuoEditor ? [iconButton("outside", t("outside"), event => panel.outside("", 0, event.currentTarget))] : []),          // HX-92: on this computer only
    iconButton("reload", t("refresh"), () => load()));
  body.append(bar, list);
  let timer = 0, turn = 0, filled = false;
  // HX-92: dragged to the message, it is mentioned there as from "@" (chat-common.js).
  const drags = (row, path) => {
    row.draggable = true;
    row.addEventListener("dragstart", event => {
      event.stopPropagation();
      event.dataTransfer.effectAllowed = "copy";
      event.dataTransfer.setData("text/x-huo-path", path);
      event.dataTransfer.setData("text/plain", path);
    });
  };
  const opened = new Set();
  function fileRow(path, name, depth, info = {}) {
    const row = make("button", "wb-entry" + (info.ignored ? " is-ignored" : ""));
    row.type = "button";
    row.style.setProperty("--depth", depth);
    row.append(window.HuoIcon.el(info.secret ? "lock" : "file"), make("span", "wb-base", name));
    if (info.dirname) row.append(make("span", "wb-dir", info.dirname));
    row.addEventListener("click", () => panel.pick("file:" + path));
    drags(row, path);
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
      drags(row, full + "/");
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

// ----------------------------------------------------------- Inside the files
// HX-72: the text of all of them. Its file loads the first time.
surface("find", {title: t("find"), icon: "text-search", mount(body) {
  let view = null, shown = false;
  import(new URL("workbench-find.js" + here.search, here).href).then(({mount}) => {
    view = mount(body, {make, iconButton, failure, ask, addToMessage, languageOf: views.languageOf, t, folder: panel.folder, visit(path, line) {
      panel.asked = {line};
      panel.pick("file:" + path);
      panel.strip.querySelector("[aria-selected=true]")?.focus();       // the arrows go back to the list
    }});
    if (shown) view.show(panel.take());
  }).catch(error => body.append(failure(t("failed"))) || console.warn("Search failed to load:", error?.name));
  return {
    show() { shown = true; view?.show(panel.take()); },
    hide() { shown = false; },
    refresh(moved) { view?.refresh(moved); },
    close() { view?.close(); },
  };
}});

// ------------------------------------------------------------- Pull requests
// HX-66: those of the folder's repository, and its issues, as on their page. Its files load the first time.
surface("pulls", {title: t("pulls"), icon: "pr", mount(body) {
  let view = null, shown = false, moved = false;
  const root = make("div", "pl-root"), sheet = make("link");
  root.append(make("p", "wb-note", "…"));
  body.append(root);
  sheet.rel = "stylesheet";
  sheet.href = new URL("pulls.css" + here.search, here).href;
  if (!document.querySelector(`link[href="${sheet.href}"]`)) document.head.append(sheet);
  import(new URL("pulls.js" + here.search, here).href).then(({mount}) => {
    view = mount(root, {csrf: document.querySelector("[data-chat-root]").dataset.csrf, folder: panel.folder, follow: window.HuoPulls});
    const asked = panel.take();
    if (asked?.pull) view.open(asked.pull);
    if (!shown) view.hide();
  }).catch(error => root.replaceChildren(failure(t("failed"))) || console.warn("Pull requests failed to load:", error?.name));
  return {
    show() {
      shown = true;
      if (moved) view?.moved();
      moved = false;
      view?.show();
      const asked = view && panel.take();
      if (asked?.pull) view.open(asked.pull);
    },
    hide() { shown = false; view?.hide(); },
    refresh(on) { if (on && shown) view?.moved(); else moved ||= on; },
    close() { view?.hide(); },
  };
}});

// ---------------------------------------------------------------- one file
const csrf = () => document.querySelector("[data-chat-root]").dataset.csrf;
// `held` (HX-92): it is not of the folder. `path` is then what he reads, and `at` what is asked for.
function fileView(body, path, held = null) {
  const bar = make("div", "wb-bar"), list = make("div", "wb-list");
  const name = make("span", "wb-path"), cut = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\")) + 1;
  const folder = held ? () => held.key : panel.folder, at = held?.name || path, sent = held?.icon === "clip";
  name.title = path;
  if (held) {
    const why = make("span", "wb-loose");
    why.title = t(sent ? "attached_tag" : "outside_tag");
    why.append(window.HuoIcon.el(sent ? "clip" : "lock"), make("span", "sr-only", why.title));
    name.append(why);
  }
  name.append(make("span", "wb-dir", path.slice(0, cut)), make("span", "wb-base", path.slice(cut)));
  let got = null, drawn = null, whole = false, editing = null, asked = 0;
  const raw = more => "/api/workbench/raw?" + new URLSearchParams({folder: folder(), path: at, ...more});
  const copy = iconButton("copy", t("copy"), () => window.BatonNotify.copyAndTell(got?.text || ""));
  const wrap = toggle("wrap", t("wrap"), view.wrap, on => { view.wrap = on; save(WRAP, on); list.classList.toggle("no-wrap", !on); });
  const looks = toggle("eye", t("drawn"), view.drawn, on => { view.drawn = on; save("drawn", on); draw(); });
  const edit = iconButton("edit", t("edit"), () => write());
  const more = iconButton("more", t("file_more"), () => window.HuoMenu.open(more, t("file_more"), [
    ...(window.HuoEditor && !held ? [{text: window.HuoEditor.label(), icon: "outside", run: () => window.HuoEditor.open(path)}] : []),
    {text: t("download"), icon: "download", run: () => { const link = make("a"); link.href = raw({download: "1"}); link.download = path.slice(cut); link.click(); }},
    ...(sent ? [] : [{text: t("copy_path"), icon: "copy", run: () => window.BatonNotify.copyAndTell(path)}])]));
  more.setAttribute("aria-haspopup", "menu");
  copy.hidden = wrap.hidden = looks.hidden = edit.hidden = true;
  bar.append(name, make("span", "wb-gap"), looks, edit, ...(sent ? [] : [iconButton("at", t("mention"), () => addToMessage("`" + path + "` "))]), copy, wrap, more);
  body.append(bar, list);
  const tools = {make, t, folder, loose: !!held};

  async function load() {
    list.classList.toggle("no-wrap", !view.wrap);
    if (editing) return;                                 // never under what he is writing
    try {
      const next = await ask("file", {folder: folder(), path: at, whole});
      const key = JSON.stringify(next);
      if (editing || key === drawn || list.querySelector(".wb-comment textarea")?.value.trim()) return;
      drawn = key;
      got = next;
      draw();
    } catch (error) { drawn = null; list.replaceChildren(failure(error.message, load)); }
  }
  function draw() {
    const text = got.kind === "text", top = list.scrollTop;
    copy.hidden = !text;
    looks.hidden = !got.as;
    edit.hidden = !got.mark;
    wrap.hidden = !text || (!!got.as && view.drawn && !asked);
    if (got.kind === "image" && !got.cut) {
      const image = make("img", "wb-image");
      image.alt = path;
      image.tabIndex = 0;
      image.setAttribute("role", "button");
      image.src = "/api/workbench/image?" + new URLSearchParams({folder: folder(), path: at, v: got.size});
      list.replaceChildren(image);
      return;
    }
    const seen = (!text || (view.drawn && got.as && !asked)) && views.render(got, at, tools);
    if (seen) { list.replaceChildren(seen, ...(got.cut ? [make("p", "wb-note", t("cut"))] : [])); list.scrollTop = top; return; }
    if (!text) { list.replaceChildren(make("p", "wb-note", t(got.cut ? "cut" : "binary"))); return; }
    if (!got.text) { list.replaceChildren(make("p", "wb-note", t("empty_file"))); return; }
    const code = make("div", "wb-code is-file"), lines = got.text.replace(/\n$/, "").split("\n"), html = views.paintLines(lines, views.languageOf(path)) || [];
    code.tabIndex = 0;
    code.setAttribute("role", "region");
    code.setAttribute("aria-label", path);
    lines.forEach((line, i) => {
      const row = make("div", "wb-row");
      row.append(number(path, i + 1, line, "+"), words(line, html[i]));
      code.append(row);
    });
    list.replaceChildren(code);
    if (got.cut) {
      const note = make("p", "wb-note", t("cut"));
      if (got.more) {
        const all = make("button", "btn ghost small", t("whole"));
        all.type = "button";
        all.addEventListener("click", () => { whole = true; load(); });
        note.append(" ", all);
      }
      list.append(note);
    }
    list.scrollTop = top;
  }

  // HX-56: a small change from here, saved only over the file he saw.
  function write() {
    if (editing || !got?.mark) return;
    const form = make("form", "wb-edit"), area = make("textarea"), foot = make("div", "wb-comment-bar");
    const ok = make("button", "btn small", t("save")), stop = make("button", "btn ghost small", t("cancel")), note = make("p", "wb-edit-note");
    const from = got.text, tab = /^\t/m.test(from) ? "\t" : /^ {2}\S/m.test(from) ? "  " : "    ";
    let mark = got.mark, leaves = false;
    area.value = from;
    area.spellcheck = false;
    area.setAttribute("autocapitalize", "off");
    area.setAttribute("aria-label", path);
    note.setAttribute("role", "alert");
    note.hidden = true;
    stop.type = "button";
    foot.append(stop, ok);
    form.append(area, note, foot);
    editing = {dirty: () => area.value !== from};
    const top = list.scrollTop;
    [looks, edit, copy, wrap].forEach(one => { one.hidden = true; });
    list.replaceChildren(form);
    area.scrollTop = top;
    area.focus();
    area.setSelectionRange(0, 0);
    const end = () => { editing = null; drawn = null; load(); };
    stop.addEventListener("click", end);
    area.addEventListener("keydown", event => {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); if (!editing.dirty()) end(); else leaves = true; return; }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") { event.preventDefault(); event.stopPropagation(); form.requestSubmit(); return; }
      // Tab writes a tab; after Escape it leaves the box, for who moves with the keyboard.
      if (event.key === "Tab" && !event.shiftKey && !leaves) { event.preventDefault(); area.setRangeText(tab, area.selectionStart, area.selectionEnd, "end"); }
      leaves = false;
    });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      ok.disabled = true;
      try {
        await ask.post("workbench/file", {folder: panel.folder(), path, text: area.value, mark}, csrf());
        window.BatonNotify.toast(t("saved"), {kind: "ok"});
        end();
        document.dispatchEvent(new CustomEvent("huo:saved"));
      } catch (error) {
        ok.disabled = false;
        note.textContent = error.message;
        note.hidden = false;
        if (error.status !== 409) return;
        // Somebody else wrote it meanwhile: his text stays; saving again is his decision.
        const now = await ask("file", {folder: panel.folder(), path}).catch(() => null);
        if (now?.mark) { mark = now.mark; ok.textContent = t("save_over"); }
      }
    });
  }

  // HX-55: opened at a line, from an answer or the terminal.
  async function reveal(line) {
    await first;
    asked = line;
    if (got?.as) draw();
    const row = list.querySelectorAll(".wb-row")[line - 1];
    if (!row && got?.more && !whole) { whole = true; await load(); return reveal(line); }      // HX-72: past where it was cut
    if (!row) return;
    list.querySelectorAll(".is-said").forEach(one => one.classList.remove("is-said"));
    row.classList.add("is-said");
    row.scrollIntoView({block: "center"});
    asked = 0;
  }
  const first = load();
  let warned = false;
  return {
    refresh: load,
    show() { const what = panel.take(); if (what?.line) reveal(what.line); },
    leave() {
      if (!editing?.dirty() || warned) return true;
      warned = true;
      window.BatonNotify.toast(t("unsaved"), {kind: "bad"});
      setTimeout(() => { warned = false; }, 6000);
      return false;
    },
  };
}
