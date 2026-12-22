// HX-65: the list of branches, as T3 Code's picker: find, switch, create, and for each one a new
// branch from it, a copy apart, a comparison or its end. The same list chooses where a copy starts
// and what Changes compares with (`pick`). Loaded by workbench-loader.js the first time it opens.
//   open(button, {folder, pick: ({ref, name}) => …, auto: "text of the first row", value: ref, name: ref})
// Names come from a repository an agent writes in: always set as text.
const strings = JSON.parse(document.getElementById("wb-strings").textContent);
const t = (key, words = {}) => (strings["wb_" + key] || key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
const phone = () => matchMedia("(max-width: 899px)").matches, touch = () => matchMedia("(pointer: coarse)").matches;
const icon = name => window.HuoIcon.el(name);

function make(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
function press(cls, act, ...parts) {
  const node = make("button", cls);
  node.type = "button";
  node.append(...parts);
  node.addEventListener("click", act);
  return node;
}
async function call(path, options) {
  const response = await fetch("/api/workbench/" + path, {credentials: "same-origin", cache: "no-store", ...options});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : t("failed")), {ways: data.ways || []});
  return data;
}
const post = (path, body) => call(path, {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}});
const tell = text => window.BatonNotify.toast(text, {kind: "ok"});

// "3 d", in the page's language.
export function since(at) {
  const s = Math.max(60, Date.now() / 1000 - at), [n, unit] = s < 3600 ? [s / 60, "minute"] : s < 86400 ? [s / 3600, "hour"]
    : s < 86400 * 60 ? [s / 86400, "day"] : s < 86400 * 730 ? [s / 2629800, "month"] : [s / 31557600, "year"];
  return new Intl.NumberFormat(document.documentElement.lang || undefined, {style: "unit", unit, unitDisplay: "short", maximumFractionDigits: 0}).format(Math.floor(n));
}
// The end of a name is what tells two branches apart: it is never cut.
export function named(name) {
  const box = make("span", "br-name"), cut = name.length > 22 ? name.length - 9 : name.length;
  box.title = name;
  box.append(make("span", "", name.slice(0, cut)));
  if (cut < name.length) {                                 // read aloud in one piece
    box.append(make("span", "", name.slice(cut)));
    [...box.children].forEach(part => part.setAttribute("aria-hidden", "true"));
    box.append(make("span", "sr-only", name));
  }
  return box;
}

let box = null, from = null, asked = null, turn = 0, timer = 0, busy = false, kept = null;      // kept: the last list, shown while the new one comes

function build() {
  box = make("div", "br-pop");
  box.setAttribute("popover", "manual");
  box.setAttribute("role", "dialog");
  box.tabIndex = -1;
  document.body.append(box);
  box.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      if (box.dataset.view === "list") close(); else list();
      return;
    }
    if (event.key === "Tab") {                              // it stays inside, as in a dialog
      const all = [...box.querySelectorAll("button:not(:disabled), input")], at = all.indexOf(document.activeElement);
      if (event.shiftKey ? at <= 0 : at === all.length - 1) { event.preventDefault(); all.at(event.shiftKey ? -1 : 0)?.focus(); }
      return;
    }
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (!step) return;
    const rows = [...box.querySelectorAll(".br-pick, .br-do")], at = rows.indexOf(document.activeElement.closest(".br-row")?.querySelector(".br-pick") || document.activeElement);
    event.preventDefault();
    (at + step < 0 || (at < 0 && step < 0) ? box.querySelector("input") : rows[Math.min(at + step, rows.length - 1)])?.focus();
  });
  document.addEventListener("pointerdown", event => {
    if (from && !box.contains(event.target) && !from.contains(event.target)) close(false);
  }, true);
  addEventListener("resize", () => from && place());
}
function place() {
  if (phone()) { box.style.removeProperty("left"); box.style.removeProperty("top"); return; }
  const r = from.getBoundingClientRect(), h = box.offsetHeight, w = box.offsetWidth;
  const below = innerHeight - r.bottom - 12, top = h > below && r.top > below ? Math.max(8, r.top - h - 4) : r.bottom + 4;
  box.style.top = top + "px";
  box.style.left = Math.max(8, Math.min(r.left, innerWidth - w - 8)) + "px";
}
export function close(back = true) {
  if (!from) return;
  const was = from;
  from = null;
  turn++;
  clearTimeout(timer);
  box.hidePopover();
  was.setAttribute("aria-expanded", "false");
  if (back && was.isConnected) was.focus({preventScroll: true});
}
export function open(button, options) {
  if (!box) build();
  if (from) { const same = from === button; close(same); if (same) return; }
  from = button;
  asked = options;
  box.setAttribute("aria-label", options.pick ? options.title || t("br_title") : t("br_title"));
  box.replaceChildren();
  box.showPopover();
  button.setAttribute("aria-expanded", "true");
  if (options.name) name({ref: options.name, name: options.say || options.name}); else list();
}

// What takes the place of the list for a moment: one branch, a name, a question.
function view(kind, title, ...parts) {
  const head = make("div", "br-head"), back = press("wb-icon", () => list(), icon("left"));
  back.setAttribute("aria-label", t("br_back"));
  back.title = t("br_back");
  head.append(back, typeof title === "string" ? make("strong", "", title) : title);
  box.dataset.view = kind;
  box.replaceChildren(head, ...parts);
  place();
}

// ------------------------------------------------------------------ the list
function list() {
  const find = make("input", "br-find"), rows = make("div", "br-list"), foot = make("div", "br-foot");
  box.dataset.view = "list";
  find.type = "search";
  find.placeholder = t(asked.pick ? "br_pick" : "br_search");
  find.setAttribute("aria-label", find.placeholder);
  find.autocapitalize = "none";
  find.spellcheck = false;
  box.replaceChildren(find, rows, foot);
  const which = asked.folder + (asked.pick ? "\nboth" : "");
  const look = async () => {
    const mine = ++turn, words = find.value.trim();
    box.classList.add("is-busy");
    try {
      const got = await call("branches?" + new URLSearchParams({folder: asked.folder, q: words, both: !!asked.pick}));
      if (mine !== turn) return;
      if (!words) kept = {of: which, got};
      const at = [...rows.querySelectorAll(".br-pick")].indexOf(document.activeElement);
      draw(rows, foot, got, words, look);
      rows.querySelectorAll(".br-pick")[at]?.focus();
    } catch (error) {
      if (mine === turn) rows.replaceChildren(make("p", "br-note", error.message));
    }
    if (mine !== turn) return;
    box.classList.remove("is-busy");
    place();
  };
  find.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 140); });
  find.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    clearTimeout(timer);
    look().then(() => { if (find.value.trim()) rows.querySelector(".br-pick")?.click(); });
  });
  if (kept?.of === which) draw(rows, foot, kept.got, "", look); else rows.append(make("p", "br-note", "…"));
  place();
  if (touch()) box.focus(); else find.focus();
  look();
}

function draw(rows, foot, got, words, look) {
  const out = [];
  if (asked.pick) {
    if (asked.auto && !words) out.push(row(press("br-pick" + (asked.value ? "" : " is-on"), () => chosen(null), icon(asked.value ? "branch" : "check"), make("span", "br-name", asked.auto))));
    if (got.commit) out.push(row(press("br-pick", () => chosen(got.commit), icon("commit"), make("span", "br-name", got.commit.subject), make("code", "br-side", got.commit.name))));
  }
  for (const one of got.items) {
    const on = asked.pick ? asked.value === one.ref : one.current, side = make("span", "br-side");
    const badges = [one.current && "current", one.default && "default", one.held && "held", one.remote && !one.default && "remote"].filter(Boolean);
    if (one.ahead || one.behind) {
      const sides = make("span", "wb-count", (one.ahead ? "↑" + one.ahead : "") + (one.ahead && one.behind ? " " : "") + (one.behind ? "↓" + one.behind : ""));
      sides.title = t("br_sides", {ahead: one.ahead, behind: one.behind});
      sides.setAttribute("aria-label", sides.title);
      side.append(sides);
    }
    if (badges.length) side.append(make("span", "br-badge", badges.map(name => t("br_" + name)).join(" · ")));
    side.append(make("span", "br-at", since(one.at)));
    const pick = press("br-pick" + (on ? " is-on" : ""), () => asked.pick ? chosen(one) : one.current ? close() : go("switch", {ref: one.ref}, one), icon(on ? "check" : "branch"), named(one.name), side);
    if (on) pick.setAttribute("aria-current", "true");
    if (asked.pick) { out.push(row(pick)); continue; }
    const more = press("wb-icon", () => about(one, got), icon("more"));
    more.setAttribute("aria-label", t("br_more", {name: one.name}));
    out.push(row(pick, more));
  }
  // What he wrote is no branch yet: spaces are not for names, so they become "-".
  const fresh = words.replace(/\s+/g, "-");
  if (!asked.pick && fresh && !got.items.some(one => one.name === fresh))
    out.push(row(press("br-pick", () => go("create", {name: fresh}, null), icon("plus"), make("span", "br-name", t("br_create", {name: fresh})),
      make("span", "br-side", t("br_from", {name: got.current || got.here})))));
  if (!out.length) out.push(make("p", "br-note", t("br_none")));
  if (got.more) out.push(make("p", "br-note", t("br_rest", {n: got.more})));
  rows.replaceChildren(...out);
  foot.hidden = !got.origin;
  const bring = press("br-fetch", async () => {
    bring.disabled = true;
    bring.lastChild.textContent = t("br_fetching");
    try {
      const done = await post("git", {folder: asked.folder, action: "fetch", prune: true});
      if (!done.done.length) window.BatonNotify.toast(strings["wb_err_" + done.why] || t("failed"), {kind: "bad"});
    } catch (error) { window.BatonNotify.toast(error.message, {kind: "bad"}); }
    if (from && box.contains(bring)) look();
  }, icon("reload"), make("span", "", t("br_fetch")));
  foot.replaceChildren(bring, ...(got.fetched ? [make("span", "br-at", t("br_ago", {when: since(got.fetched)}))] : []));
}
function row(...parts) {
  const line = make("div", "br-row");
  line.append(...parts);
  return line;
}
function chosen(one) {
  const {pick} = asked;
  close();
  pick(one && {ref: one.ref, name: one.name});
}

// ------------------------------------------------------------------ one branch
const act = (name, text, run, cls = "") => press("br-do " + cls, run, icon(name), make("span", "", text));
function about(one, got) {
  const all = make("div", "br-list"), copies = isRepo();
  if (!one.current) all.append(act("branch", t("br_switch"), () => go("switch", {ref: one.ref}, one)));
  all.append(act("plus", t("br_new"), () => name(one)));
  if (copies) all.append(act("foldergit", t("br_copy"), () => apart(one)));
  if (!one.current) all.append(act("diff", t("br_compare"), () => { close(false); window.HuoPanel.open("changes", {against: {ref: one.ref, name: one.name}}); }));
  all.append(act("copy", t("br_copy_name"), () => { window.BatonNotify.copyAndTell(one.name); close(); }));
  if (!one.remote && !one.current && !one.default) {
    const gone = act("trash", one.merged || one.held ? t("br_delete") : t("br_kept", {main: got.default}), () => sure(one, got), "is-danger");
    gone.disabled = !one.merged;
    all.append(gone);
  }
  view("one", named(one.name), all);
  all.querySelector("button").focus();
}
function name(start) {
  const form = make("form", "br-form"), field = make("input", "br-find"), done = make("button", "btn small", t("br_make"));
  field.setAttribute("aria-label", t("br_name"));
  field.placeholder = t("br_name");
  field.maxLength = 200;
  field.required = true;
  field.autocapitalize = "none";
  field.spellcheck = false;
  form.append(field, done);
  form.addEventListener("submit", event => {
    event.preventDefault();
    go("create", {name: field.value.trim().replace(/\s+/g, "-"), ref: start.ref}, start, form);
  });
  view("name", t("br_from", {name: start.name}), form);
  field.focus();
}
function sure(one, got) {
  const yes = press("btn danger small", async () => {
    yes.disabled = true;
    try {
      const gone = await post("branches", {folder: asked.folder, action: "delete", name: one.name});
      kept = null;
      // Said here, not in a notice: the list covers those on a phone.
      const said = make("div", "br-foot br-said"), undo = press("br-fetch", async () => {
        undo.disabled = true;
        try { await post("branches", {folder: asked.folder, action: "create", name: gone.name, ref: gone.sha, go: false}); list(); }
        catch (error) { said.replaceChildren(alertText(error.message)); }
      }, icon("undo"), make("span", "", t("br_undo")));
      said.setAttribute("role", "status");
      said.append(make("span", "", t("br_deleted", {name: one.name})), undo);
      list();
      box.querySelector(".br-list").before(said);
    } catch (error) { refuse(error, one); }
  }, t("br_delete"));
  const bar = make("div", "br-bar");
  bar.append(press("btn ghost small", () => list(), t("cancel")), yes);
  view("ask", t("br_delete_ask", {name: one.name}), make("p", "br-text", t("br_delete_text", {main: got.default})), bar);
  bar.firstChild.focus();
}

// ------------------------------------------------------------------ doing it
async function go(action, body, one, form) {
  if (busy) return;
  const opener = from, folder = asked.folder;
  busy = true;
  box.querySelectorAll("button, input").forEach(each => { each.disabled = true; });
  box.classList.add("is-busy");
  try {
    const done = await post("branches", {folder, action, ...body});
    if (from === opener) close();
    document.dispatchEvent(new CustomEvent("huo:branch", {detail: {folder, branch: done.branch, moved: true}}));
    tell(t(done.carried ? "br_carried" : "br_now", {name: done.branch, n: done.carried}));
  } catch (error) {
    box.querySelectorAll("button, input").forEach(each => { each.disabled = false; });
    if (from !== opener) window.BatonNotify.toast(error.message, {kind: "bad"});
    else if (form && !error.ways.length) {                 // the name is what is wrong: it stays to be corrected
      form.querySelector(".br-text")?.remove();
      form.append(alertText(error.message));
      form.querySelector("input").focus();
    } else refuse(error, one, body);
  } finally {
    busy = false;
    box.classList.remove("is-busy");
  }
}
function alertText(text) {
  const line = make("p", "br-text is-warn", text);
  line.setAttribute("role", "alert");
  return line;
}
// It stayed where it was: why, and the safe ways on.
function refuse(error, one, body = {}) {
  const bar = make("div", "br-bar");
  if (error.ways?.includes("commit")) bar.append(press("btn small", () => { close(false); window.HuoPanel.open("changes", {commit: true}); }, t("br_way_commit")));
  if (error.ways?.includes("copy") && isRepo()) bar.append(press("btn small" + (bar.children.length ? " ghost" : ""), () => apart(one || {}, body.name), t("br_way_copy")));
  view("refused", one?.name ? named(one.name) : body.name || t("br_title"), alertText(error.message), ...(bar.children.length ? [bar] : []));
  (bar.firstChild || box.querySelector("button")).focus();
}
const isRepo = () => [...document.querySelectorAll("[data-oc-folder] option")].some(each => each.value === asked.folder && each.hasAttribute("data-repo"));
// A copy is made with the first message of a conversation: from one already started, a new one opens.
// To go on with a branch its own takes that name, unless it is the main one or a task has it.
function apart(one, called) {
  const {folder} = asked;
  if (called === undefined) called = !one.name || one.default || one.held ? "" : one.remote ? one.name.slice(one.name.indexOf("/") + 1) : one.name;
  close(false);
  if (window.HuoThread?.()) document.querySelector("[data-new]")?.click();
  window.HuoCopy.from(folder, one.ref ? one : null, called);
}
