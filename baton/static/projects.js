// HX-68: the dialog of his projects, as T3 Code's "Add project" and its settings of one: a folder of this computer, a clone
// of GitHub's, a new one, what each has of its own, and putting it on GitHub. Loaded by projects-loader.js when it opens.
// Names, paths and what git says come from outside: always set as text.
const here = new URL(import.meta.url), csrf = document.querySelector('meta[name="huo-csrf"]').content;
const AT = "/api/chat-projects", DRAWN = ["folder", "code", "globe", "bot", "terminal", "book", "rocket", "gamepad", "music", "camera", "chart", "flask", "wrench", "leaf", "heart",
  "home", "map", "cart", "shield", "phone", "cloud", "cube", "star", "spark"];
const PICTURE = /\.(png|jpe?g|gif|webp|svg|ico)$/i;
let T = null, box = null, title = null, body = null, foot = null, backTo = null, data = null, turn = 0;
const t = (key, words = {}) => (T[key] || key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
const icon = name => window.HuoIcon.el(name);
const tell = (text, more) => window.BatonNotify.toast(text, {kind: "ok", ...more});

function make(tag, cls, ...parts) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.append(...parts.filter(part => part != null && part !== false));
  return node;
}
function press(cls, act, ...parts) {
  const node = make("button", cls, ...parts);
  node.type = "button";
  node.addEventListener("click", act);
  return node;
}
function field(name, input, hint) {
  const label = make("label", "cp-field", make("span", "cp-label", name), input);
  if (hint) { hint.classList.add("cp-hint"); label.append(hint); }
  return label;
}
function input(value, more = {}) {
  const node = make("input");
  Object.assign(node, {type: "text", value: value || "", autocomplete: "off", spellcheck: false, ...more});
  node.autocapitalize = "none";
  return node;
}
async function call(path, what) {
  const response = await fetch(path, what === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(what)});
  const got = await response.json().catch(() => ({}));       // silent: the status says it
  if (!response.ok) throw Object.assign(new Error(typeof got.detail === "string" ? got.detail : t("failed")), {data: got});
  return got;
}
let styled = null;
// The look of a dialog like this one, once for the page. The MCP servers (HX-69) are written in another of them.
function look() {
  if (styled) return styled;
  const sheet = make("link");
  sheet.rel = "stylesheet";
  sheet.href = new URL("projects.css" + here.search, here).href;
  styled = new Promise(done => { sheet.onload = sheet.onerror = done; });
  document.head.append(sheet);
  return styled;
}
export {make, press, field, input, problem, look};
async function words() {
  if (T) return;
  const [got] = await Promise.all([fetch(AT + "/words" + here.search).then(r => r.json()), look()]);
  T = got;
}
async function load() { data = await call(AT); data.projects.forEach(dress); }
const dress = p => window.HuoProjects.put(p.key, {name: p.name || (p.local ? p.label : ""), icon: p.icon, start: p.start, hidden: p.hidden});
const one = key => data.projects.find(p => p.key === key);
const called = p => p.name || p.label;
const join = (folder, name) => folder + (folder.endsWith("/") || folder.endsWith("\\") ? "" : folder.includes("\\") ? "\\" : "/") + name;

// ------------------------------------------------------------------ the dialog
function build() {
  box = make("dialog", "cp");
  title = make("h2", "cp-title");
  title.id = "cp-title";
  title.tabIndex = -1;
  box.setAttribute("aria-labelledby", title.id);
  const back = press("cp-icon", () => backTo?.(), icon("left")), shut = press("cp-icon", () => box.close(), icon("x"));
  back.dataset.back = "";
  back.title = t("back"); shut.title = t("close");
  back.setAttribute("aria-label", back.title); shut.setAttribute("aria-label", shut.title);
  body = make("div", "cp-body");
  foot = make("div", "cp-foot");
  box.append(make("header", "cp-head", back, title, shut), body, foot);
  // Escape goes back one step, and closes from the first.
  box.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !backTo) return;
    event.preventDefault();
    event.stopPropagation();
    backTo();
  });
  box.addEventListener("click", event => { if (event.target === box) box.close(); });
  box.addEventListener("close", () => { turn++; backTo = null; });
  document.body.append(box);
}
function show(name, parts, {back = null, buttons = [], focus = null, aside = null} = {}) {
  turn++;
  backTo = back;
  title.textContent = name;
  box.querySelector(".cp-saved")?.remove();
  if (aside) title.after(aside);
  box.querySelector("[data-back]").hidden = !back;
  body.replaceChildren(...parts.filter(Boolean));
  body.scrollTop = 0;
  foot.replaceChildren(...buttons.filter(Boolean));
  foot.hidden = !foot.childElementCount;
  (focus || body.querySelector("input:not([type=radio]):not([type=checkbox]), .cp-row") || foot.querySelector("button:not(:disabled)") || title).focus();
  return turn;
}
function problem() {
  const node = make("p", "cp-problem");
  node.setAttribute("role", "alert");
  node.hidden = true;
  node.say = text => { node.textContent = text || ""; node.hidden = !text; };
  return node;
}
// A press that waits: once at a time, and what went wrong in its place.
function busy(button, wrong, act) {
  return async () => {
    if (button.disabled) return;
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    wrong.say("");
    const mine = turn;
    try { await act(); } catch (error) { if (mine === turn) wrong.say(error.message); else window.BatonNotify.toast(error.message, {kind: "bad"}); }
    button.disabled = false;
    button.removeAttribute("aria-busy");
  };
}
const go = key => { location.href = window.HuoProjects.chat(key); };

export async function open(view = "sources", options = {}) {
  await words();
  if (!box) build();
  await load();
  const from = options.from || document.activeElement;
  if (!box.open) {
    box.showModal();
    box.addEventListener("close", () => { (from?.isConnected ? from : options.again?.())?.focus({preventScroll: true}); }, {once: true});
  }
  if (["settings", "publish"].includes(view) && !one(options.key)) { box.close(); throw new Error("gone"); }
  ({sources, settings, publish, make: fresh, clone, folder: () => folder(sources)}[view] || sources)(options.key);
}

// ------------------------------------------------------------------ where one comes from
function row(mark, name, about, act, tail) {
  return press("cp-row", act, mark, make("span", "cp-row-text", make("strong", "", name), about ? make("small", "", about) : null), tail || icon("right"));
}
function sources() {
  const going = data.clones.map(cloning);
  if (!data.roots.length) { show(t("add"), [make("p", "cp-note", t("no_roots"))]); return; }
  show(t("add"), [
    going.length ? make("div", "cp-going", ...going) : null,
    make("div", "cp-rows", row(icon("compose"), t("new"), t("new_hint"), () => fresh()), row(icon("folder"), t("local"), t("local_hint"), () => folder(sources)),
      row(icon("pull"), t("github"), t("github_hint"), () => clone()))]);
}
function cloning(c) {
  const name = c.state === "running" ? t("cloning", {repo: c.repo}) : c.state === "done" ? t("ready", {repo: c.repo}) : c.state === "cancelled" ? t("stopped", {repo: c.repo}) : t("not_cloned", {repo: c.repo});
  return row(icon(c.state === "running" ? "pull" : c.state === "done" ? "check" : "warn"), name, c.state === "running" ? [c.stage, c.percent != null ? c.percent + " %" : ""].filter(Boolean).join(" · ") : c.error,
    () => c.state === "done" ? done(c.key, c.repo, c.large ? t("large") : "") : watch(c));
}

let at = null;                                             // where he was looking the last time
// The folders of his roots. With `pick`, the place where a new one goes; without it, the one he adds.
function folder(back, pick) {
  at ||= {root: data.roots[0].key, path: ""};
  const find = input("", {type: "search", placeholder: t("find")}), list = make("div", "cp-list"), trail = make("nav", "cp-trail"), wrong = problem();
  const git = make("input"), gitRow = make("label", "cp-check", git, make("span", "", t("git_start")));
  const add = press("btn", null, ""), hint = make("p", "cp-note", pick ? "" : t("pick"));
  let got = null;
  git.type = "checkbox";
  find.setAttribute("aria-label", t("find"));
  list.setAttribute("role", "group");
  const mine = show(pick ? t("where") : t("local"), [trail, find, list, wrong, gitRow], {back, buttons: [hint, add], focus: find});
  add.addEventListener("click", busy(add, wrong, async () => {
    if (pick) { pick({...at, full: got.here.full}); return; }
    if (got.here.key) { go(got.here.key); return; }
    await added(at, got.here, git.checked);
  }));
  function crumbs() {
    const parts = at.path ? at.path.split("/") : [], root = data.roots.find(r => r.key === at.root), first = data.roots.length > 1 ? make("select") : press("cp-crumb", () => enter(""), root.name);
    if (data.roots.length > 1) {
      first.setAttribute("aria-label", t("where"));
      data.roots.forEach(r => first.add(new Option(r.name, r.key, false, r.key === at.root)));
      first.addEventListener("change", () => { at = {root: first.value, path: ""}; look(); });
    }
    trail.replaceChildren(first, ...parts.flatMap((name, n) => [make("span", "cp-sep", "/"), press("cp-crumb", () => enter(parts.slice(0, n + 1).join("/")), name)]));
    trail.scrollLeft = trail.scrollWidth;
  }
  function enter(path) { at = {root: at.root, path}; find.value = ""; look(); }
  async function look() {
    crumbs();
    list.setAttribute("aria-busy", "true");
    const asked = JSON.stringify(at);
    try { got = await call(`${AT}/browse?` + new URLSearchParams(at)); wrong.say(""); }
    catch (error) {
      if (mine !== turn || asked !== JSON.stringify(at)) return;
      if (at.path) { enter(at.path.split("/").slice(0, -1).join("/")); return; }       // it is gone since the last time
      wrong.say(error.message);
      return;
    }
    if (mine !== turn || asked !== JSON.stringify(at)) return;
    list.removeAttribute("aria-busy");
    draw();
    if (!matchMedia("(pointer: coarse)").matches) find.focus();
  }
  function draw() {
    const words = find.value.trim().toLowerCase(), rows = got.folders.filter(f => f.name.toLowerCase().includes(words));
    list.replaceChildren(...rows.map(f => {
      const node = row(icon(f.git ? "foldergit" : "folder"), f.name, f.repo, () => enter(f.path), f.key ? make("span", "cp-tag", t("already")) : icon("right"));
      if (!f.git || f.key || pick) return node;
      const quick = press("btn ghost small", null, t("use", {name: ""}).trim());
      quick.setAttribute("aria-label", t("use", {name: f.name}));
      quick.addEventListener("click", busy(quick, wrong, () => added({root: at.root, path: f.path}, f, false)));
      return make("div", "cp-line", node, quick);
    }), ...(rows.length ? [] : [make("p", "cp-note", t("empty"))]), ...(got.more ? [make("p", "cp-note", t("more", {n: got.more}))] : []));
    add.textContent = pick ? t("here") : got.here.key ? t("open") : t("use", {name: got.here.can ? got.here.name : ""}).trim();
    add.disabled = !pick && !got.here.can && !got.here.key;
    hint.hidden = !add.disabled;
    gitRow.hidden = !!pick || !got.here.can || got.here.git || !!got.here.key;
  }
  find.addEventListener("input", () => got && draw());
  find.addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); list.querySelector(".cp-row")?.click(); }
    else if (event.key === "Backspace" && !find.value && at.path) enter(at.path.split("/").slice(0, -1).join("/"));
  });
  look();
}
// Arrows go through any list of the dialog, from its field too.
document.addEventListener("keydown", event => {
  if (!box?.open || !["ArrowDown", "ArrowUp"].includes(event.key) || !event.target.matches?.(".cp-row, .cp input[type=text], .cp input[type=search]")) return;
  const rows = [...body.querySelectorAll(".cp-row")], n = rows.indexOf(event.target), next = rows[n + (event.key === "ArrowDown" ? 1 : -1)];
  if (!rows.length) return;
  event.preventDefault();
  if (next) next.focus(); else if (event.key === "ArrowUp") body.querySelector("input")?.focus();
});
async function added(where, folder, git) {
  const made = await call(AT + "/add", {root: where.root, path: where.path, git});
  await changed(made.key);
  done(made.key, folder.name);
}

// Where a new one goes: a line that says it, and the folders to choose another.
function place(form, again) {
  if (!form.root) Object.assign(form, {root: data.roots[0].key, path: "", full: data.roots[0].path});
  const line = make("div", "cp-place", make("code", "", form.full), press("btn ghost small", () => {
    const was = at;
    at = {root: form.root, path: form.path};
    folder(() => { at = was; again(form); }, chosen => { at = was; again(Object.assign(form, chosen)); });
  }, t("change")));
  line.firstChild.title = form.full;
  return make("div", "cp-field", make("span", "cp-label", t("where")), line);
}

function fresh(kept) {
  const form = kept && typeof kept === "object" ? kept : {name: ""}, name = input(form.name, {maxLength: 60, placeholder: t("new_ph")}), makes = make("small"), wrong = problem(), create = press("btn", null, t("create"));
  const sync = () => {
    form.name = name.value;
    const slug = name.value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9._-]+/g, "-").replace(/-{2,}/g, "-").replace(/^[-._]+|[-._]+$/g, "");
    makes.textContent = slug ? t("makes", {path: join(form.full, slug)}) : "";
    create.disabled = !slug;
  };
  const where = place(form, fresh);
  create.addEventListener("click", busy(create, wrong, async () => {
    const made = await call(AT + "/new", {name: name.value, root: form.root, path: form.path});
    await changed(made.key);
    done(made.key, name.value.trim(), made.note, true);
  }));
  name.addEventListener("input", sync);
  name.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); create.click(); } });
  show(t("new"), [field(t("name"), name, makes), where, wrong], {back: sources, buttons: [create], focus: name});
  sync();
}

let mineOnGitHub = null;
function clone(kept) {
  const form = kept && typeof kept === "object" ? kept : {repo: "", name: null}, repo = input(form.repo, {maxLength: 200, placeholder: t("repo_ph")}), name = input("", {maxLength: 100}), wrong = problem();
  const start = press("btn", null, t("clone")), list = make("div", "cp-list"), yours = make("section", "cp-yours", make("h3", "cp-label", t("yours")), list);
  const guess = () => (repo.value.trim().replace(/\/$/, "").replace(/\.git$/, "").match(/\/([^/]+)$/) || [])[1] || "";
  const where = place(form, clone);
  yours.hidden = true;
  const sync = () => {
    form.repo = repo.value;
    name.placeholder = guess();
    name.value = form.name ?? "";
    start.disabled = !guess();
    draw();
  };
  function draw() {
    if (!mineOnGitHub) return;
    const words = repo.value.trim().replace("https://github.com/", "").toLowerCase(), known = new Set(data.projects.map(p => p.key));
    const rows = mineOnGitHub.filter(r => r.repo.toLowerCase().includes(words)).slice(0, 60);
    yours.hidden = false;
    list.replaceChildren(...rows.map(r => {
      const there = known.has(r.repo.toLowerCase());
      return row(icon("foldergit"), r.repo.split("/")[1], r.repo.split("/")[0], () => {
        if (there) { go(r.repo.toLowerCase()); return; }
        repo.value = r.repo; form.name = null; sync(); start.focus();
      }, there ? make("span", "cp-tag", t("already")) : make("span"));
    }), ...(rows.length ? [] : [make("p", "cp-note", t("yours_none"))]));
  }
  start.addEventListener("click", busy(start, wrong, async () => {
    try { watch(await call(AT + "/clone", {repo: repo.value, name: name.value.trim(), root: form.root, path: form.path})); }
    catch (error) {
      if (error.data?.there) wrong.after(press("btn ghost small cp-there", () => go(error.data.there), t("open")));
      throw error;
    }
  }));
  repo.addEventListener("input", () => { form.name = null; body.querySelector(".cp-there")?.remove(); wrong.say(""); sync(); });
  name.addEventListener("input", () => { form.name = name.value; });
  repo.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); start.click(); } });
  show(t("github"), [field(t("repo"), repo), where, field(t("folder"), name), make("p", "cp-note", t("clone_note")), wrong, yours], {back: sources, buttons: [start], focus: repo});
  sync();
  if (!mineOnGitHub) call("/api/pulls/repos").then(got => { mineOnGitHub = got.repos; if (list.isConnected) draw(); }).catch(() => { /* silent: without a token he writes the address */ });
}

// A clone under way: here, and in a toast when he closes the dialog before it ends.
function watch(c) {
  const bar = make("div", "cp-bar", make("span")), said = make("p", "cp-note"), stop = press("btn ghost", null, t("cancel")), hide = press("btn", () => box.close(), t("meanwhile")), wrong = problem();
  bar.setAttribute("role", "progressbar");
  bar.setAttribute("aria-label", t("cloning", {repo: c.repo}));
  said.setAttribute("role", "status");
  stop.addEventListener("click", busy(stop, wrong, () => call(`${AT}/clones/${c.id}/cancel`, {})));
  const mine = show(t("cloning", {repo: c.repo}), [make("code", "cp-path", c.where), bar, said, wrong], {back: async () => { await load(); sources(); }, buttons: [stop, hide], focus: hide});
  const seen = () => mine === turn && box.open;
  const draw = () => {
    said.textContent = [c.stage, c.percent != null ? c.percent + " %" : ""].filter(Boolean).join(" · ");
    bar.classList.toggle("is-waiting", c.percent == null);
    bar.firstChild.style.width = (c.percent ?? 30) + "%";
    if (c.percent == null) bar.removeAttribute("aria-valuenow"); else bar.setAttribute("aria-valuenow", c.percent);
  };
  let told = false;
  async function follow() {
    while (c.state === "running") {
      if (seen()) draw();
      else if (!told) { told = true; tell(t("going", {repo: c.repo}), {kind: "info"}); }
      await new Promise(next => setTimeout(next, 600));
      try { c = (await call(AT + "/clones")).clones.find(each => each.id === c.id) || {...c, state: "failed", error: ""}; }
      catch { /* silent: asked again; the page says when there is no connection */ }
    }
    if (c.state === "done") await changed(c.key);
    const read = () => call(`${AT}/clones/${c.id}/forget`, {}).catch(() => null);      // silent: it goes by itself later
    if (!seen()) {
      if (c.state === "done") tell(t("ready", {repo: c.repo}), {ms: 12000, action: {label: t("open"), onClick: () => go(c.key)}});
      else if (c.state === "failed") window.BatonNotify.toast(`${t("not_cloned", {repo: c.repo})}. ${c.error}`, {kind: "bad", ms: 15000});
      return;
    }
    read();
    if (c.state === "done") { done(c.key, c.repo.split("/")[1], c.large ? t("large") : ""); return; }
    const why = c.state === "failed" ? problem() : make("p", "cp-note", t("nothing_left"));
    show(c.state === "cancelled" ? t("stopped", {repo: c.repo}) : t("not_cloned", {repo: c.repo}), [why], {back: () => clone({repo: c.repo, name: null}), buttons: [press("btn", () => clone({repo: c.repo, name: null}), t("back"))]});
    if (c.state === "failed") why.say(c.error);
  }
  follow();
}

function done(key, name, note, isNew) {
  const p = one(key), chat = press("btn", () => go(key), icon("compose"), t("chat"));
  show(t("made", {name}), [make("div", "cp-made", window.HuoProjects.mark(p?.label || name, key), make("code", "cp-path", p?.path || "")), note ? make("p", "cp-note", note) : null],
    {buttons: [isNew && !note ? press("btn ghost", () => publish(key), icon("publish"), t("publish")) : null, press("btn ghost", () => settings(key), t("settings")), chat], focus: chat});
}

// ------------------------------------------------------------------ what it has of its own
// The rest of the page hears of it: the list of conversations, the folder of a new one, the settings page.
async function changed(key, project) {
  if (project === undefined) { await load(); project = one(key) || null; }
  else if (data) data.projects = data.projects.map(p => p.key === key ? project : p);
  if (project) dress(project);
  document.dispatchEvent(new CustomEvent("huo:projects", {detail: {key, project}}));
}
const save = async (key, what) => { const got = await call(AT, {key, ...what}); await changed(key, got.project); return got.project; };

function select(options, value, change) {
  const node = make("select");
  options.forEach(([key, text]) => node.add(new Option(text, key)));
  if (![...node.options].some(o => o.value === value)) node.add(new Option(value.split("|").pop(), value));
  node.value = value;
  node.addEventListener("change", () => change(node.value));
  return node;
}
function toggle(name, about, on, change) {
  const node = make("input"), hint = make("small", "", about || "");
  node.type = "checkbox";
  node.setAttribute("role", "switch");
  node.checked = on;
  node.addEventListener("change", () => change(node.checked).catch(() => { node.checked = !node.checked; }));
  return make("label", "cp-toggle", make("span", "", name, about ? hint : null), node);
}

function settings(key, at = "") {
  let p = one(key);
  const wrong = problem(), said = make("span", "cp-saved"), ask = make("div", "cp-ask");
  said.setAttribute("role", "status");
  ask.setAttribute("role", "alertdialog");
  ask.hidden = true;
  const keep = async what => {
    wrong.say("");
    try { p = await save(key, what); said.textContent = t("saved"); setTimeout(() => { said.textContent = ""; }, 2000); }
    catch (error) { if (!error.data?.ask) wrong.say(error.message); throw error; }
  };
  const quiet = promise => promise.catch(() => null);         // silent: `keep` has said it
  const name = input(p.name, {maxLength: 60, placeholder: p.label}), mark = press("cp-face", () => face(key), window.HuoProjects.mark(p.label, key));
  mark.title = t("icon");
  mark.setAttribute("aria-label", t("icon"));
  name.setAttribute("aria-label", t("name"));
  name.addEventListener("change", () => quiet(keep({name: name.value})));
  const starts = make("section", "cp-part"), line = make("div", "cp-grid");
  starts.append(make("h3", "", t("starts")), make("p", "cp-note", t("starts_hint")), line, ask);
  const now = () => ({...p.start});
  async function begin(next, sure) {
    try { await keep({start: next, ...(sure ? {sure: true} : {})}); ask.hidden = true; draw(); }
    catch (error) {
      draw();
      if (!error.data?.ask) return;
      const yes = press("btn small", () => begin(next, true), t("sure_yes"));
      ask.replaceChildren(make("p", "", error.data.ask), make("div", "cp-ask-buttons", press("btn ghost small", () => { ask.hidden = true; line.querySelector("[data-perms]").focus(); }, t("sure_no")), yes));
      ask.setAttribute("aria-label", t("perms"));
      ask.hidden = false;
      yes.previousElementSibling.focus();
    }
  }
  const labels = {};
  function draw() {
    const s = p.start, levels = data.levels[s.agent || "claude-code"] || {}, usual = ["", t("usual")];
    const perms = p.kind === "folder" ? levels.host.map(l => ["|" + l, t("perm_" + l)])
      : ["confirm", "host"].flatMap(m => (levels[m] || []).map(l => [m + "|" + l, `${t("perm_" + m)}: ${t("perm_" + l)}`])).concat([["full|", t("perm_full")]]);
    const agent = select([usual, ...data.agents.map(a => [a.agent, a.name])], s.agent || "", value => begin({...now(), agent: value, model: "", effort: ""}));
    const model = select([["", t("agent_own")], ...(s.model ? [[s.model, labels[s.model] || s.model]] : [])], s.model || "", value => begin({...now(), model: value, effort: ""}));
    const effort = select([usual], s.effort || "", value => begin({...now(), effort: value}));
    const chosen = s.mode === "full" ? "full|" : s.mode || s.asks ? `${s.mode || (p.kind === "folder" ? "" : "confirm")}|${s.asks || data.usual}` : "";
    const permits = select([usual, ...perms], chosen, value => { const [mode, asks] = value.split("|"); begin({...now(), mode, asks: asks || ""}); });
    const where = select([usual, ["folder", t("place_folder")], ["copy", t("place_copy")]], s.place || "", value => begin({...now(), place: value}));
    permits.dataset.perms = "";
    model.disabled = !s.agent;
    const efforts = field(t("effort"), effort);
    efforts.hidden = !s.model;
    line.replaceChildren(field(t("agent"), agent), field(t("model"), model), efforts, field(t("perms"), permits), ...(p.kind ? [] : [field(t("place"), where)]));
    if (s.agent) call("/api/agent-models?" + new URLSearchParams({agent: s.agent, keep: s.model || ""})).then(got => {
      if (!model.isConnected) return;
      Object.assign(labels, got.labels);
      model.replaceChildren(new Option(t("agent_own"), ""), ...got.groups.flatMap(g => g.models).map(m => new Option(got.labels[m] || m, m)));
      model.value = s.model || "";
      const each = (got.efforts || {})[s.model] || [];
      efforts.hidden = !each.length;
      effort.replaceChildren(new Option(t("usual"), ""), ...each.map(e => new Option(e, e)));
      effort.value = s.effort || "";
    }).catch(() => { /* silent: the choice he had stays */ });
  }
  draw();

  const parts = [];
  if (p.local || p.github) {
    const git = make("section", "cp-part", make("h3", "", "GitHub"));
    if (p.linked) git.append(make("div", "cp-offer", make("p", "", t("link_hint", {repo: p.linked})), link(key, wrong)));
    else if (p.local) git.append(make("div", "cp-offer", make("p", "", t("publish_hint")), press("btn ghost small", () => publish(key), icon("publish"), t("publish"))));
    else if (!p.home) {
      const last = make("p", "cp-note"), update = press("btn ghost small", null, icon("reload"), t("update"));
      const say = one => { last.textContent = one ? `${one.text} ${new Date(one.at * 1000).toLocaleTimeString(document.documentElement.lang, {hour: "2-digit", minute: "2-digit"})}` : ""; };
      last.setAttribute("role", "status");
      say(p.last);
      update.addEventListener("click", busy(update, wrong, async () => { last.textContent = t("updating"); try { last.textContent = (await call(AT + "/update", {key})).text; } catch (error) { last.textContent = ""; throw error; } }));
      git.append(make("div", "cp-offer", make("div", "", make("p", "", t("up_to_date")), last), update), toggle(t("follow"), t("follow_hint"), p.follow, on => keep({follow: on})));
    }
    if (git.childElementCount > 1) parts.push(git);
  }
  // HX-89: how the texts Huo writes for git are here; what is left as usual follows Settings.
  if (p.local || p.github) {
    const texts = p.texts || {}, rules = make("textarea"), usual = select([["", t("usual")], ["on", t("yes")], ["off", t("no")]], texts.conventional || "", () => write());
    const write = () => quiet(keep({texts: {rules: rules.value, conventional: usual.value}}));
    Object.assign(rules, {rows: 3, maxLength: 600, value: texts.rules || "", placeholder: t("rules_ph")});
    rules.addEventListener("change", write);
    parts.push(make("section", "cp-part", make("h3", "", t("texts")), make("p", "cp-note", t("texts_hint")), field(t("rules"), rules), field(t("conventional"), usual)));
  }
  const keys = p.github ? secrets(key, wrong, at === "secrets") : null;
  if (keys) parts.push(keys);
  const prefix = input(p.prefix, {maxLength: 40, placeholder: "huo/"});
  prefix.addEventListener("change", () => quiet(keep({prefix: prefix.value})));
  const sparse = make("textarea", "cp-lines");           // HX-90
  Object.assign(sparse, {value: p.sparse, rows: Math.min(8, Math.max(2, p.sparse.split("\n").length + 1)), maxLength: 12000, spellcheck: false, placeholder: "/src/\n*.md"});
  sparse.addEventListener("change", () => quiet(keep({sparse: sparse.value})));
  const words = input(p.words, {maxLength: 400, placeholder: t("words_place")});
  words.addEventListener("change", () => quiet(keep({words: words.value})));
  const lists = make("section", "cp-part", p.kind ? null : field(t("prefix"), prefix), p.kind ? null : field(t("sparse"), sparse, make("small", "", t("sparse_hint"))), data.voice ? field(t("words"), words, make("span", "", t("words_hint"))) : null, toggle(t("first"), "", p.pinned, on => keep({pinned: on})),
    make("div", "cp-offer", make("div", "", make("p", "", t(p.hidden ? "out_group" : "out")), make("p", "cp-note", t("out_hint"))),
      press("btn ghost small", () => out(key, !p.hidden, wrong), t(p.hidden ? "put_back" : "out"))));
  show(t("settings_of", {name: called(p)}), [make("div", "cp-who", mark, make("div", "", name, make("code", "cp-path", p.path))), wrong, starts, ...parts, lists], {focus: title, aside: said});
}
// HX-140: the keys its tasks get. Only their names come to the page; a value goes from here once and never comes back.
function secrets(key, wrong, back) {
  const list = make("div", "cp-secrets"), ask = make("div", "cp-ask"), add = press("btn ghost small", () => secret(key), icon("plus"), t("secret_add"));
  const part = make("section", "cp-part", make("h3", "", t("secrets")), make("p", "cp-note", t("secrets_hint")), list, ask, add);
  ask.setAttribute("role", "alertdialog");
  ask.hidden = add.hidden = true;
  const day = at => new Date(at * 1000).toLocaleDateString(document.documentElement.lang, {day: "numeric", month: "short", year: "numeric"});
  function sure(name, from) {
    const no = press("btn ghost small", () => { ask.hidden = true; from.focus(); }, t("cancel")), yes = press("btn small", null, t("secret_yes"));
    yes.addEventListener("click", busy(yes, wrong, async () => { draw(await call(AT + "/secrets/remove", {key, name})); add.focus(); }));
    ask.replaceChildren(make("p", "", t("secret_sure", {name})), make("div", "cp-ask-buttons", no, yes));
    ask.setAttribute("aria-label", t("secret_remove", {name}));
    ask.hidden = false;
    no.focus();
  }
  function draw(got) {
    ask.hidden = true;
    add.hidden = !got.on;
    list.replaceChildren(...got.secrets.map(one => {
      const name = one.name, change = press("btn ghost small", () => secret(key, name), t("change")), bin = press("cp-icon", () => sure(name, bin), icon("trash"));
      change.setAttribute("aria-label", t("secret_change", {name}));
      bin.title = t("secret_remove", {name});
      bin.setAttribute("aria-label", bin.title);
      return make("div", "cp-secret", icon("key"), make("div", "cp-row-text", make("code", "", name), make("small", one.opens ? "" : "cp-stop", one.opens ? t("secret_since", {day: day(one.at)}) : t("secret_closed"))), change, bin);
    }), ...(got.on ? [] : [make("p", "cp-note", t("secrets_off"))]));
  }
  call(AT + "/secrets?" + new URLSearchParams({key})).then(got => {
    draw(got);
    if (back && part.isConnected) { part.scrollIntoView({block: "center"}); add.focus({preventScroll: true}); }
  }).catch(error => { list.replaceChildren(make("p", "cp-problem", error.message)); });
  return part;
}
function secret(key, name = "") {
  const wrong = problem(), back = () => settings(key, "secrets"), named = input(name, {maxLength: 64, placeholder: "STRIPE_KEY", readOnly: Boolean(name)});
  const value = input("", {type: "password", maxLength: 4100, autocomplete: "new-password"}), send = press("btn", null, t("secret_save"));
  const go = busy(send, wrong, async () => {
    await call(AT + "/secrets", {key, name: named.value, value: value.value});
    value.value = "";
    tell(t("saved"));
    back();
  });
  send.addEventListener("click", go);
  for (const one of [named, value]) one.addEventListener("keydown", event => { if (event.key === "Enter" && !event.isComposing) { event.preventDefault(); go(); } });
  show(name ? t("secret_change", {name}) : t("secret_new"), [field(t("name"), named), field(t("secret_value"), value), make("p", "cp-note", t("secrets_kept")), wrong],
    {back, focus: name ? value : named, buttons: [press("btn ghost", back, t("cancel")), send]});
}
function link(key, wrong) {
  const use = press("btn ghost small", null, t("link"));
  use.addEventListener("click", busy(use, wrong, async () => { const got = await call(AT + "/link", {key}); await moved(key, got.key); settings(got.key); }));
  return use;
}
async function out(key, hide, wrong) {
  try {
    const p = await save(key, {hidden: hide});
    if (!hide) { settings(key); return; }
    box.close();
    tell(t("out_done", {name: called(p)}), {action: {label: t("undo"), onClick: () => save(key, {hidden: false}).catch(error => window.BatonNotify.toast(error.message, {kind: "bad"}))}});
  } catch (error) { wrong.say(error.message); }
}
// It has another key now: what the page keeps by the old one is of a project that is not there.
async function moved(old, key) {
  window.HuoProjects.put(old, null);
  await changed(key);
  box.addEventListener("close", () => document.dispatchEvent(new CustomEvent("huo:project-moved", {detail: {old, key}})), {once: true});
}

function face(key) {
  let p = one(key);
  const wrong = problem(), seen = make("div", "cp-face is-big"), text = input(p.icon.kind === "letters" ? p.icon.text || "" : "", {maxLength: 2}), colours = make("div", "cp-colours"), drawings = make("div", "cp-drawings");
  const find = input("", {type: "search", placeholder: t("find")}), pictures = make("div", "cp-pictures");
  const set = async next => { try { p = await save(key, {icon: next}); wrong.say(""); draw(); } catch (error) { wrong.say(error.message); } };
  const hue = () => p.icon.hue !== undefined ? {hue: p.icon.hue} : {};
  function draw() {
    seen.replaceChildren(window.HuoProjects.mark(p.label, key));
    const now = Number(seen.firstChild.dataset.hue);
    colours.replaceChildren(...[0, 1, 2, 3, 4, 5].map(n => {
      const node = press("cp-colour thread-mono", () => set(p.icon.kind && p.icon.kind !== "file" ? {...p.icon, hue: n} : {kind: "letters", text: text.value, hue: n}));
      node.dataset.hue = n;
      node.setAttribute("aria-label", t("colour", {n: n + 1}));
      node.setAttribute("aria-pressed", String(p.icon.kind !== "file" && now === n));
      return node;
    }));
    drawings.replaceChildren(...DRAWN.map(name => {
      const node = press("cp-drawing", () => set({kind: "drawn", name, ...hue()}), icon(name));
      node.title = name;
      node.setAttribute("aria-label", name);
      node.setAttribute("aria-pressed", String(p.icon.kind === "drawn" && p.icon.name === name));
      return node;
    }));
    for (const node of pictures.querySelectorAll("button")) node.setAttribute("aria-pressed", String(p.icon.path === node.dataset.path));
  }
  let asked = 0;
  async function look() {
    const mine = ++asked, words = find.value.trim() ? [find.value.trim()] : ["icon", "logo", "favicon"];
    const got = await Promise.all(words.map(q => call("/api/workbench/search?" + new URLSearchParams({folder: key, q})).catch(() => ({files: []}))));       // silent: no pictures to offer
    if (mine !== asked || !pictures.isConnected) return;
    const paths = [...new Set(got.flatMap(g => g.files || []).map(f => typeof f === "string" ? f : f.path))].filter(path => PICTURE.test(path)).slice(0, 12);
    pictures.replaceChildren(...paths.map(path => {
      const node = press("cp-drawing", () => set({kind: "file", path}), window.HuoProjects.mark("", key, {kind: "file", path}));
      node.dataset.path = node.title = path;
      node.setAttribute("aria-label", path);
      node.setAttribute("aria-pressed", String(p.icon.path === path));
      return node;
    }), ...(paths.length ? [] : [make("p", "cp-note", t("picture_none"))]));
  }
  let timer = 0;
  find.setAttribute("aria-label", t("find"));
  find.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 250); });
  text.addEventListener("change", () => set({kind: "letters", text: text.value, ...hue()}));
  show(t("icon"), [make("div", "cp-who", seen, make("div", "", field(t("letters"), text)), press("btn ghost small", () => { text.value = ""; set(null); }, t("icon_auto"))), colours,
    make("h3", "cp-label", t("drawings")), drawings, make("h3", "cp-label", t("picture")), find, pictures, wrong], {back: () => settings(key), focus: title});
  draw();
  look();
}

// ------------------------------------------------------------------ on GitHub
async function publish(key) {
  const mine = show(t("publish"), [make("p", "cp-note", "…")], {back: () => settings(key), focus: title});
  let look;
  try { look = await call(AT + "/publish?" + new URLSearchParams({key})); } catch (error) { look = {why: "failed", text: error.message}; }
  if (mine !== turn) return;
  const wrong = problem(), back = () => settings(key);
  if (look.why) {
    show(t("publish"), [make("p", "cp-stop", look.text)], {back, focus: title});
    return;
  }
  const name = input(look.name, {maxLength: 100}), send = press("btn", null, ""), choice = make("div", "cp-choice"), account = make("span", "cp-account", `github.com/${look.account}/`);
  choice.setAttribute("role", "radiogroup");
  choice.setAttribute("aria-label", t("pub_as"));
  let openly = false;
  const radios = [["private", "lock"], ["public", "globe"]].map(([kind, mark]) => {
    const node = make("input");
    Object.assign(node, {type: "radio", name: "cp-kind", value: kind, checked: kind === "private"});
    node.addEventListener("change", () => { openly = kind === "public"; sync(); });
    return make("label", "cp-kind", node, icon(mark), make("span", "", make("strong", "", t("pub_" + kind)), make("small", "", t(`pub_${kind}_hint`))));
  });
  choice.append(...radios);
  const sync = () => {
    send.replaceChildren(icon(openly ? "globe" : "lock"), t(openly ? "pub_go_public" : "pub_go"));
    send.disabled = !name.value.trim();
  };
  name.addEventListener("input", sync);
  name.setAttribute("aria-label", t("name"));
  send.addEventListener("click", busy(send, wrong, async () => {
    const got = await call(AT + "/publish", {key, name: name.value.trim(), public: openly});
    if (got.key !== key) await moved(key, got.key);
    const see = make("a", "btn ghost", icon("outside"), t("pub_see"));
    see.href = got.url;
    see.target = "_blank";
    see.rel = "noopener noreferrer";
    show(t(openly ? "published_public" : "published"), [make("code", "cp-path", got.url), got.problem ? make("p", "cp-stop", got.problem) : null],
      {buttons: [see, press("btn", () => go(got.key), icon("compose"), t("chat"))]});
  }));
  show(t("publish"), [make("div", "cp-field", make("span", "cp-label", t("name")), make("div", "cp-full", account, name)), choice,
    make("p", "cp-note", t(look.commits === 1 ? "pub_goes_one" : "pub_goes", {branch: look.branch, n: look.commits}) + (look.changed ? " " + t("pub_stays") : "")), wrong], {back, buttons: [send], focus: name});
  sync();
}

// ------------------------------------------------------------------ all of them, on /settings
export async function mount(node) {
  await words();
  const wrong = problem(), list = make("div", "cp-all");
  node.replaceChildren(wrong, list);
  const about = p => {
    const s = p.start;
    return [data.agents.find(a => a.agent === s.agent)?.name, s.model, s.mode && t("perm_" + s.mode), s.asks && s.asks !== "each" && t("perm_" + s.asks), s.place === "copy" && t("place_copy")].filter(Boolean).join(" · ");
  };
  const line = p => {
    const said = about(p), tail = make("span", "cp-tail", p.pinned ? icon("pin") : null, icon("right"));
    const node = row(window.HuoProjects.mark(p.label, p.key), called(p), p.path, () => open("settings", {key: p.key, from: node, again: () => [...list.querySelectorAll(".cp-row")].find(r => r.dataset.key === p.key)}), tail);
    node.dataset.key = p.key;
    if (said) node.querySelector(".cp-row-text").append(make("small", "cp-own", said));
    return node;
  };
  const draw = () => {
    const shown = data.projects.filter(p => !p.hidden), out = data.projects.filter(p => p.hidden);
    const group = out.length ? make("details", "cp-gone", make("summary", "", `${t("out_group")} · ${out.length}`), ...out.map(line)) : null;
    if (group) group.open = !!list.querySelector(".cp-gone[open]");
    list.replaceChildren(...shown.map(line), ...(group ? [group] : []));
  };
  const again = async () => { try { await load(); draw(); wrong.say(""); } catch (error) { wrong.say(error.message); } };
  document.addEventListener("huo:projects", () => { if (data) draw(); });
  await again();
}
