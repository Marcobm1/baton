// HX-80: his workflows (baton/routes/flows.py): what waits for him, every run beside the one that is open, and the
// workflows themselves. The address says what is shown, so Back works and a notice opens its run. The editor is a
// script of its own (flow-editor.js) and comes when it is opened.
const here = new URL(import.meta.url), root = document.querySelector("[data-flows]"), views = document.querySelector("[data-views]");
const read = id => JSON.parse(document.getElementById(id).textContent), T = read("fl-strings"), lang = document.documentElement.lang || "en";
const t = (key, words = {}) => (T[key] ?? key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
const wide = matchMedia("(min-width: 900px)"), SOON = 2500, LATER = 15000;
const NEEDS = ["asking", "paused"], ALIVE = ["queued", "going", ...NEEDS];
const MARK = {queued: ["clock", "is-quiet"], going: ["circle-dashed", "is-going is-turning"], asking: ["ask", "is-asks"], paused: ["warn", "is-paused"], done: ["circle-check", "is-done"], stopped: ["circle-slash", "is-quiet"]};
const LINE = {ok: ["circle-check", "is-ok"], failed: ["circle-x", "is-failed"], skipped: ["circle-slash", "is-quiet"], asks: ["ask", "is-asks"], waits: ["clock", "is-quiet"]};
const KIND = {agent: "chat", command: "terminal", ask: "ask", if: "split", wait: "clock", stop: "stop"};

let data = read("fl-first"), one = null, shown = "", kept = {}, timer = 0, editor = null;

// ------------------------------------------------------------------ small pieces
function make(tag, cls = "", text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function icon(name, cls = "") {
  const node = window.HuoIcon.el(name);
  if (cls) node.classList.add(...cls.split(" "));
  return node;
}
function button(text, run, {cls = "btn ghost small", mark, label} = {}) {
  const node = make("button", cls, text);
  node.type = "button";
  if (mark) node.prepend(icon(mark));
  if (label) { node.setAttribute("aria-label", label); node.title = label; }
  node.addEventListener("click", run);
  return node;
}
const upper = text => text && text[0].toUpperCase() + text.slice(1);
const tell = (text, kind = "ok") => window.BatonNotify.toast(text, {kind});
function ago(seconds) {
  const node = make("time", "", window.HuoAgo.text(Math.max(0, Date.now() / 1000 - seconds)));
  node.dateTime = new Date(seconds * 1000).toISOString();
  node.title = new Date(seconds * 1000).toLocaleString(lang);
  return node;
}
function took(seconds) {
  const s = Math.max(0, Math.round(seconds)), m = Math.floor(s / 60), h = Math.floor(m / 60);
  return s < 60 ? `${s} s` : m < 60 ? `${m} min` : h < 48 ? `${h} h ${m % 60} min` : `${Math.floor(h / 24)} d`;
}
function clock(seconds) {
  const at = new Date(seconds * 1000), today = at.toDateString() === new Date().toDateString();
  return at.toLocaleString(lang, {hour: "2-digit", minute: "2-digit", ...(today ? {} : {weekday: "short", day: "numeric", month: "short"})});
}
async function api(path, body) {
  const response = await fetch("/api/workflows" + path, {credentials: "same-origin", cache: "no-store",
    ...(body ? {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": root.dataset.csrf}} : {})});
  const got = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof got.detail === "string" ? upper(got.detail) : t("failed_load"));
  return got;
}
const ident = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("");
// What he does and can fail says so and leaves things as they were.
const doing = run => async () => { try { await run(); } catch (error) { tell(error.message, "bad"); } };

// ------------------------------------------------------------------ where he is
function place() {
  const q = new URLSearchParams(location.search), run = q.get("run") || "", edit = q.get("edit") || "";
  const asked = ["needs", "all", "flows"].includes(q.get("view")) ? q.get("view") : "";
  return {run, edit, view: edit ? "flows" : asked || (run ? "all" : waiting().length ? "needs" : data.runs.length ? "all" : "flows")};
}
const address = to => location.pathname + "?" + new URLSearchParams(Object.entries(to).filter(([, value]) => value));
function go(to, replace = false) {
  if (editor && !editor.leave()) return;
  editor = null;
  history[replace ? "replaceState" : "pushState"]({}, "", address(to));
  draw(true);
}
function link(to, cls = "") {
  const node = make("a", cls);
  node.href = address(to);
  node.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    go(to);
  });
  return node;
}
const waiting = () => data.runs.filter(r => NEEDS.includes(r.state)).sort((a, b) => a.changed - b.changed);

function draw(moved = false) {
  const at = place();
  views.replaceChildren(...["needs", "all", "flows"].map(view => {
    const tab = link({view}), n = waiting().length;
    tab.textContent = t(view);
    if (view === "needs" && n) tab.append(make("span", "fl-count", n));
    if (view === at.view) tab.setAttribute("aria-current", "page");
    return tab;
  }));
  if (at.edit) return edit(at.edit);
  if (at.view === "flows") return own();
  runs(at, moved);
}

// ------------------------------------------------------------------ the runs
function runs(at, moved) {
  const rows = at.view === "needs" ? waiting() : data.runs, run = at.run || (wide.matches && rows[0]?.id) || "";
  if (!rows.length && !run) {
    const none = make("div", "fl-none");
    none.append(icon("flow"), make("p", "", t(at.view === "needs" ? "none_needs" : "none_runs")));
    if (!data.flows.length) none.append(button(t("to_flows"), () => go({view: "flows"}), {cls: "btn small"}));
    root.replaceChildren(none);
    return;
  }
  let box = root.querySelector(".fl-runs");
  if (!box) {
    box = make("div", "fl-runs");
    const list = make("ul", "fl-list"), detail = make("section", "fl-one");
    list.setAttribute("aria-label", t("runs"));
    detail.setAttribute("aria-label", t("run"));
    detail.tabIndex = -1;
    box.append(list, detail);
    root.replaceChildren(box);
    shown = "";
  }
  box.classList.toggle("has-one", !!at.run);
  const list = box.firstChild, focus = list.contains(document.activeElement);
  list.replaceChildren(...rows.map(r => row(r, at.view, r.id === run)));
  if (focus) list.querySelector("[aria-current]")?.focus({preventScroll: true});
  if (one?.id !== run) one = null;
  detail(box.lastChild, run);
  if (moved || !one) refresh();
  if (moved && at.run && !wide.matches) box.lastChild.focus({preventScroll: true});
}
function row(r, view, current) {
  const item = make("li"), a = link({view, run: r.id});
  if (current) a.setAttribute("aria-current", "true");
  const what = r.state === "going" ? t("step_of", {n: r.at + 1, of: r.of, name: r.step}) : r.state === "asking" ? r.step : upper(r.why) || t("s_" + r.state);
  a.append(icon(...MARK[r.state]), make("strong", "", r.name), ago(r.ended || r.created), make("small", "", [r.about.number ? `#${r.about.number} ${r.about.title}` : "", t("s_" + r.state), what === t("s_" + r.state) ? "" : what].filter(Boolean).join(" · ")));
  item.append(a);
  return item;
}

function detail(box, run) {
  const text = JSON.stringify(one);
  if (one && shown === text) return;
  const note = box.querySelector("textarea");
  if (note) kept.note = note.value;                          // what he was writing stays through a new drawing
  const typing = document.activeElement === note, back = document.activeElement?.dataset?.key, open = new Set(Array.from(box.querySelectorAll("details[open]"), d => d.dataset.key)), top = box.scrollTop;
  if (!one) { shown = ""; box.replaceChildren(...(run ? [] : [quiet(t("pick"))])); return; }
  if (kept.line !== one.asks || kept.run !== one.id) kept = {run: one.id, line: one.asks, note: "", picked: ""};
  shown = text;
  box.replaceChildren(...[backLink(), title(), one.given.length ? given() : null, one.asks ? question() : one.state === "paused" ? paused() : null, steps()].filter(Boolean));
  box.querySelectorAll("details").forEach(d => { d.open = open.has(d.dataset.key); });
  box.scrollTop = top;
  if (typing) box.querySelector("textarea")?.focus();
  else if (back) box.querySelector(`[data-key="${CSS.escape(back)}"]`)?.focus({preventScroll: true});
}
function quiet(text) {
  const box = make("div", "fl-none");
  box.append(icon("flow"), make("p", "", text));
  return box;
}
const backLink = () => { const a = link({view: place().view}, "btn ghost small fl-back"); a.append(icon("left"), t("back")); return a; };

function title() {
  const head = make("header", "fl-title"), text = make("div"), meta = make("p", "fl-meta"), r = one;
  const state = make("span", MARK[r.state][1].split(" ")[0], t("s_" + r.state));
  meta.append(state, r.began.href ? Object.assign(make("a", "", r.began.text), {href: r.began.href}) : make("span", "", r.began.text), ago(r.created));
  if (r.about.url) {
    const about = Object.assign(make("a", "", `${r.about.repo}#${r.about.number} ${r.about.title}`), {href: r.about.url, target: "_blank", rel: "noopener noreferrer"});
    about.prepend(icon(r.about.kind === "pr" ? "pr" : "issue"));
    meta.append(about);
  }
  text.append(make("h3", "", r.name), meta);
  if (r.outside) text.append(make("p", "rt-hint", t("outside")));
  if (!ALIVE.includes(r.state) && r.why) text.append(make("p", "rt-hint", upper(r.why)));
  head.append(text);
  if (r.presses.includes("stop")) head.append(press("stop", "stop"));
  return head;
}
function given() {
  const box = make("details", "fl-given"), list = make("dl");
  box.dataset.key = "given";
  one.given.forEach(v => list.append(make("dt", "", v.label), make("dd", "", v.text || t("empty"))));
  box.append(make("summary", "", t("given")), list);
  return box;
}
function press(what, mark, cls = "btn ghost small") {
  const id = one.id;
  const node = button(t(what), doing(async () => {
    if (what === "stop" && !window.confirm(t("stop_sure"))) return;
    one = await api("/runs/" + id, {do: what});
    await after(id);
  }), {cls, mark});
  node.dataset.key = what;
  return node;
}
function paused() {
  const box = make("div", "fl-ask"), bar = make("div", "fl-bar");
  box.setAttribute("role", "group");
  box.append(make("p", "is-paused", upper(one.why)));
  one.presses.filter(p => p !== "stop").forEach((p, i) => bar.append(press(p, {again: "reload", allow: "play"}[p], i ? "btn ghost small" : "btn small")));
  box.append(bar);
  return box;
}
function question() {
  const line = one.lines.find(x => x.id === one.asks), box = make("div", "fl-ask"), choices = make("div", "fl-choices"), bar = make("div", "fl-bar");
  const said = make("p", "fl-said", line.text);
  said.tabIndex = 0;
  box.append(said);
  line.choices.forEach((choice, i) => {
    const node = button(choice, () => pick(choice), {cls: ""});
    node.prepend(make("kbd", "", i + 1));
    node.setAttribute("aria-pressed", String(kept.picked === choice));
    node.dataset.choice = choice;
    node.dataset.key = "choice-" + i;
    choices.append(node);
  });
  box.append(choices);
  if (line.takes_note) {
    const note = make("textarea");
    note.rows = 1;
    note.maxLength = 4000;
    note.value = kept.note || "";
    note.placeholder = t("note");
    note.setAttribute("aria-label", t("note"));
    note.addEventListener("keydown", event => { if (event.key === "Escape") { note.blur(); event.stopPropagation(); } });
    box.append(note);
  }
  const send = button(t("answer"), doing(answer), {cls: "btn small"});
  send.dataset.key = "answer";
  bar.append(send, make("span", "rt-hint is-keys", t("hint", {n: line.choices.length})));
  if (line.until) bar.append(make("span", "rt-hint", t("l_until", {time: clock(line.until)})));
  box.append(bar);
  return box;
}
function pick(choice) {
  kept.picked = choice;
  root.querySelectorAll("[data-choice]").forEach(node => node.setAttribute("aria-pressed", String(node.dataset.choice === choice)));
}
async function answer() {
  if (!kept.picked) return tell(t("pick_first"), "info");
  const id = one.id;
  one = await api("/runs/" + id, {do: "answer", line: one.asks, choice: kept.picked, note: root.querySelector(".fl-ask textarea")?.value || ""});
  await after(id);
}
// Working through what waits for him, an answer brings the next one.
async function after(id) {
  const at = place(), rows = waiting().map(r => r.id), next = rows.filter(r => r !== id)[Math.max(0, rows.indexOf(id))] || rows.find(r => r !== id);
  data = await api("");
  if (at.view === "needs" && next && wide.matches) go({view: "needs", run: next}, true);
  else draw();
  soon();
}

function steps() {
  const box = make("section", "fl-steps"), list = make("ol");
  one.lines.forEach(x => list.append(line(x)));
  one.coming.forEach(s => {
    const item = make("li", "is-coming");
    item.append(icon(KIND[s.do]), make("strong", "", s.name));
    list.append(item);
  });
  box.append(make("h4", "", t("steps")), list);
  return box;
}
function line(x) {
  const item = make("li"), meta = make("p", "fl-meta"), moving = !x.ended && !LINE[x.state], add = (text, cls) => meta.append(make("span", cls || "", text));
  const mark = x.do === "if" && x.state === "ok" ? ["split", "is-quiet"] : x.live === "approval" || x.live === "question" ? ["ask", "is-asks"] : LINE[x.state] || ["circle-dashed", "is-going is-turning"];
  item.append(icon(...mark), make("strong", "", x.name), x.do === "if" ? make("span") : make("time", "", took((x.ended || Date.now() / 1000) - x.began)));
  if (x.waits && !x.ended) add(t("l_held", {why: x.waits}));
  else if (mark[0] === "ask" && x.do === "agent") add(t("l_approval"), "is-asks");
  else if (moving || x.state === "skipped" || x.state === "asks") add(t("l_" + x.state));
  else if (x.state === "waits") add(t("l_waits", {time: clock(x.until)}));
  else if (x.state === "failed") add(upper(x.wrong) || t("l_failed"), "is-failed");
  if (x.late && x.do === "ask") add(t("l_late"));
  if (x.do === "ask" && x.result) add(x.result);
  if (x.do === "if" && x.way) add(t(x.met ? "w_yes" : "w_no", {what: t("w_" + x.way, {name: x.goes, n: x.time, most: x.most})}));
  if (x.command) meta.append(make("code", "", x.command));
  if (x.exit !== undefined) add(t("exit", {n: x.exit}));
  if (x.said) add(x.said);
  if (x.link) {
    const a = Object.assign(make("a", "", `${t("open_chat")} · ${x.agent}`), {href: x.link});
    a.prepend(icon("chat"));
    meta.append(a);
  }
  if (meta.childNodes.length) item.append(meta);
  const out = x.do === "ask" ? x.note && {name: t("your_note"), text: x.note} : x.result && {name: t("result"), text: x.result};
  if (out) {
    const box = make("details", "fl-out"), head = make("summary"), first = out.text.split("\n").find(s => s.trim()) || "";
    box.dataset.key = "line-" + x.id;
    head.setAttribute("aria-label", `${out.name}: ${x.name}`);
    head.append(icon("right"), make("span", "", first.slice(0, 200)));
    const all = make("pre", x.do === "command" ? "is-printed" : "", out.text);
    all.tabIndex = 0;
    box.append(head, all);
    item.append(box);
  }
  return item;
}

// ------------------------------------------------------------------ the workflows
function own() {
  const box = make("div", "fl-own"), bar = make("div", "fl-bar");
  bar.append(button(t("new"), () => go({view: "flows", edit: "new"}), {cls: "btn small", mark: "plus"}),
    button(t("brief"), doing(async () => window.BatonNotify.copyAndTell((await api("/options")).brief)), {mark: "copy"}), make("span", "rt-hint", t("brief_why")));
  box.append(bar);
  if (data.flows.length) {
    const list = make("ul", "recurring-list");
    data.flows.forEach(f => list.append(flow(f)));
    box.append(list);
  } else box.append(quiet(t("none_flows")), examples());
  root.replaceChildren(box);
}
function examples() {
  const box = make("nav", "fl-examples rt-examples"), list = make("ul");
  box.setAttribute("aria-label", t("examples"));
  box.append(make("p", "small muted", t("examples")), list);
  api("/examples").then(o => o.examples.forEach((x, i) => {
    const item = make("li");
    item.append(button(x.name, () => go({view: "flows", edit: "example-" + i}), {cls: "", mark: ["issue", "ask", "clock"][i]}));
    list.append(item);
  })).catch(error => list.replaceChildren(make("li", "rt-hint", error.message)));
  options().catch(() => {});                                 // silent: the editor asks again, and says what fails. The models take a while the first time
  return box;
}
let offered = null, editing = "";
const options = () => offered ||= api("/options").catch(error => { offered = null; throw error; });

function flow(f) {
  const item = make("li", "recurring-row"), main = make("div", "rt-main"), head = make("h3"), chain = make("p", "fl-chain"), control = make("div", "fl-control");
  item.id = "flow-" + f.id;
  head.append(icon("flow"), make("span", "", f.name));
  f.steps.forEach((s, i) => { if (i) chain.append(icon("right")); chain.append(make("span", "", s.name)); });
  main.append(head, chain);
  f.starts.forEach(s => {
    const a = Object.assign(make("a", "rt-chat", s.when + (s.on ? "" : " · " + t("off"))), {href: "/tasks/recurring#tpl-" + s.id}), p = make("p", "rt-state");
    p.append(a);
    main.append(p);
  });
  const more = button("", () => window.HuoMenu.open(more, t("menu"), [
    {text: t("by_itself"), icon: "recurring", run: () => { location.href = `/tasks/recurring?flow=${f.id}#recurring-form`; }},
    {text: t("duplicate"), icon: "layers", run: () => go({view: "flows", edit: "copy-" + f.id})},
    {text: t("copy_text"), icon: "copy", run: doing(async () => window.BatonNotify.copyAndTell((await api("/" + f.id)).text))},
    null,
    {text: t("delete"), icon: "trash", danger: true, run: doing(async () => {
      if (!window.confirm(t("delete_sure", {name: f.name}))) return;
      await api(`/${f.id}/delete`, {});
      data = await api("");
      draw();
      tell(t("deleted"));
    })}]), {cls: "fl-round", mark: "more", label: `${t("menu")}: ${f.name}`});
  more.setAttribute("aria-haspopup", "menu");
  more.setAttribute("aria-expanded", "false");
  const change = button(t("edit"), () => go({view: "flows", edit: f.id})), start = button(t("start"), () => begin(f), {mark: "play"});
  change.setAttribute("aria-label", `${t("edit")}: ${f.name}`);
  start.setAttribute("aria-label", `${t("start")}: ${f.name}`);
  control.append(start, change, more);
  item.append(main, control);
  return item;
}
// The key is of this opening of the question: a press that is sent twice begins one run.
function begin(f) {
  const key = ident(), start = async values => {
    const {id} = await api(`/${f.id}/start`, {values, key});
    data = await api("");
    tell(t("started"));
    go({view: "all", run: id});
  };
  if (!f.start.length) return doing(() => start({}))();
  const dialog = make("dialog", "fl-dialog"), form = make("form"), bar = make("div", "fl-bar"), send = button(t("start"), () => {}, {cls: "btn small", mark: "play"});
  dialog.setAttribute("aria-label", f.name);
  form.append(make("h3", "", f.name));
  f.start.forEach(v => {
    const label = make("label", "", v.label), field = make("textarea");
    field.name = v.name;
    field.rows = 2;
    field.maxLength = 8000;
    field.value = v.default;
    label.append(field);
    form.append(label);
  });
  send.type = "submit";
  bar.append(button(t("cancel"), () => dialog.close()), send);
  form.append(bar);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    send.disabled = true;
    await doing(async () => { await start(Object.fromEntries(new FormData(form))); dialog.close(); })();
    send.disabled = false;
  });
  dialog.append(form);
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);                              // not in what is drawn again
  dialog.showModal();
}

async function edit(which) {
  if (editor) return;                                        // it is open: a new look at the runs does not touch it
  editing = which;
  root.replaceChildren(make("p", "rt-hint", "…"));
  const mine = editor = {leave: () => true};
  try {
    const [{open}, offers] = await Promise.all([import(new URL("flow-editor.js" + here.search, here).href), options()]);
    const [from, id] = /^(?:copy|example)-/.test(which) ? which.split("-") : ["", which];
    const flow = which === "new" ? {name: "", at_once: 1, start: [], steps: []} : from === "example" ? structuredClone(offers.examples[id]) : (await api("/" + id)).flow;
    if (from === "copy") flow.name = t("copy_of", {name: flow.name}).slice(0, 80);
    if (editor !== mine) return;                             // he went somewhere else meanwhile
    editor = open({t, make, icon, button, api, tell, doing, upper, KIND}, root, {flow, id: from || which === "new" ? "" : id, offers,
      done: async saved => {
        editor = null;
        offered = null;
        if (saved) { data = await api(""); tell(t("saved")); }
        go({view: "flows"});
      }});
  } catch (error) {
    editor = null;
    root.replaceChildren(quiet(error.message));
  }
}

// ------------------------------------------------------------------ what changes while he looks
async function refresh() {
  clearTimeout(timer);
  try {
    const at = place(), run = at.view === "flows" ? "" : at.run || root.querySelector(".fl-list [aria-current]")?.getAttribute("href").match(/run=([\w-]+)/)?.[1];
    const [all, detail] = await Promise.all([api(""), run ? api("/runs/" + run) : null]);
    const same = JSON.stringify(all) === JSON.stringify(data);
    data = all;
    if (detail) one = detail;
    if (!same || detail && JSON.stringify(detail) !== shown) draw();
  } catch (error) {
    if (!one) root.querySelector(".fl-one")?.replaceChildren(quiet(error.message));      // the next look says it again, or not
  }
  soon();
}
function soon() {
  clearTimeout(timer);
  if (!document.hidden) timer = setTimeout(refresh, data.runs.some(r => ["queued", "going"].includes(r.state)) ? SOON : LATER);
}
document.addEventListener("visibilitychange", () => document.hidden ? clearTimeout(timer) : refresh());
window.addEventListener("popstate", () => {
  if (editor && !editor.leave()) return history.pushState({}, "", address({view: "flows", edit: editing}));
  editor = null;
  draw(true);
});
wide.addEventListener("change", () => draw());

document.addEventListener("keydown", event => {
  const on = event.target;
  if (event.defaultPrevented || place().view === "flows" || document.querySelector("dialog[open]") || on.closest?.("input, textarea, select, [popover]")) return;
  const list = Array.from(root.querySelectorAll(".fl-list a")), by = window.HuoKey.is(event, "flow_down") ? 1 : window.HuoKey.is(event, "flow_up") ? -1 : 0;
  if (by && list.length) {
    const at = list.findIndex(a => a.hasAttribute("aria-current")), to = list[Math.max(0, Math.min(list.length - 1, at + by))];
    event.preventDefault();
    history.replaceState({}, "", to.href);
    draw(true);
    root.querySelector(".fl-list [aria-current]")?.scrollIntoView({block: "nearest"});
    return;
  }
  const choices = root.querySelectorAll("[data-choice]"), n = Number(window.HuoKey.name(event));
  if (n >= 1 && choices[n - 1]) {
    event.preventDefault();
    pick(choices[n - 1].dataset.choice);
  } else if (choices.length && kept.picked && window.HuoKey.is(event, "send") && (!on.closest("a, button, summary") || on.dataset.choice === kept.picked)) {
    event.preventDefault();
    doing(answer)();
  }
});

draw(true);
soon();
