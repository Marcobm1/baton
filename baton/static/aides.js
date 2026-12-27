// HX-108: the page of his helpers (baton/routes/aides.py): the list, the one that is open (aide-home.js) and the form of one.
// The address says which one is open and whether it is being written, so Back works.
const from = new URL(import.meta.url), use = name => import(new URL(name + from.search, from).href);
const {make, icon, face, button, field, choose, named, tell, tile, standing, brief, words, server} = await use("aide-parts.js"), {home} = await use("aide-home.js"), {skills} = await use("aide-skills.js");
const root = document.querySelector("[data-aides]"), fresh = document.querySelector("[data-new-aide]"), advice = document.querySelector("[data-ask-aide]");
const read = id => JSON.parse(document.getElementById(id).textContent), t = words(read("hp-strings")), api = server(root.dataset.csrf, t);
const wide = matchMedia("(min-width: 900px)"), SOON = 5000, LATER = 20000, LINK = 2000;        // LINK: PROMPT_LIMIT of prompt_links.py

const {icons, most, starts, ...started} = read("hp-first");
let data = started, offers = null, form = null, timer = 0, asked = 0, view = null;

async function change(path, body, before) {
  const got = await api(path, body);
  asked++;                                         // a look at the server that began before this one says less
  data = got;
  before?.();
  draw();
  if (got.one?.id === place().id) soon(); else refresh();
}

// ------------------------------------------------------------------ where he is
const known = id => data.aides.find(one => one.id === id);
function place() {
  const q = new URLSearchParams(location.search), id = q.get("id") || "", edit = q.get("edit") || "";
  return {asked: !!known(id), id: known(id) ? id : wide.matches && data.aides[0]?.id || "", edit: edit === "new" || known(id) && edit ? edit : ""};
}
const address = to => location.pathname + (Object.values(to).some(Boolean) ? "?" + new URLSearchParams(Object.entries(to).filter(([, value]) => value)) : "");
function go(to, replace = false) {
  if (!leave()) return;
  const previous = place().id;
  history[replace ? "replaceState" : "pushState"]({}, "", address(to));
  draw(true);
  if (!wide.matches && previous && !to.id && !to.edit) {
    root.querySelector(`.fl-list a[href="${CSS.escape(address({id: previous}))}"]`)?.focus();
  }
}
root.addEventListener("keydown", event => {
  if (event.key !== "Escape" || event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
      wide.matches || form || view?.writing() || !place().asked || document.querySelector("dialog[open], :popover-open") ||
      event.target.closest("input, textarea, select, [contenteditable], [aria-expanded=true]")) return;
  event.preventDefault();
  go({});
});
function link(to, cls = "") {
  const node = make("a", cls);
  node.href = address(to);
  return node;
}
// Every link of this page that stays in it, wherever it was drawn.
document.addEventListener("click", event => {
  const a = event.target.closest?.("a[href]");
  if (!a || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || a !== fresh && !root.contains(a)) return;
  const to = new URL(a.href);
  if (to.pathname !== location.pathname || to.origin !== location.origin) return;
  event.preventDefault();
  go(Object.fromEntries(to.searchParams));
});

function draw(moved = false) {
  const at = place();
  fresh.hidden = advice.hidden = !data.aides.length || !!at.edit || at.asked && !wide.matches;
  if (at.edit) return write(at.edit === "new" ? null : known(at.id));
  form = null;
  if (!data.aides.length) {
    const none = make("div", "fl-none"), first = link({edit: "new"}, "btn"), both = make("div", "hp-both"), other = advice.cloneNode(true);       // HX-120
    first.append(icon("plus"), t("new"));
    other.hidden = false;
    other.classList.remove("small");
    both.append(first, other);
    none.append(icon("helpers"), make("h3", "", t("none_title")), make("p", "", t("none")), both);
    const some = make("section", "hp-starts"), list = make("ul");
    list.append(...starts.map(one => {
      const item = make("li"), a = link({edit: "new", from: one.id}), words = make("span");
      words.append(make("strong", "", one.name), make("small", "", one.line));
      a.append(tile(one), words);
      item.append(a);
      return item;
    }));
    some.append(make("h4", "", t("starts")), list);
    root.replaceChildren(none, some);
    return;
  }
  let box = root.querySelector(".fl-runs");
  if (!box) {
    box = make("div", "fl-runs hp-box");
    const all = make("ul", "fl-list"), one = make("section", "fl-one hp-home");
    all.setAttribute("aria-label", t("title"));
    one.tabIndex = -1;
    box.append(all, one);
    view = home(one, {t, api, change, go, form: () => form, removed: got => { data = got; go({}, true); }});
    root.replaceChildren(box);
  }
  box.classList.toggle("has-one", at.asked);
  list(box.firstChild, at.id);
  view.draw(known(at.id), data.one);
  if (moved && data.one?.id !== at.id) refresh();
  if (moved && at.asked && !wide.matches) box.lastChild.focus({preventScroll: true});
}

// ------------------------------------------------------------------ the list
let listed = "";
function list(box, open) {
  const rows = data.aides.map(aide => {
    const item = make("li"), a = link({id: aide.id}), said = make("span", "hp-said"), n = aide.n.working || 0;
    if (aide.id === open) a.setAttribute("aria-current", "true");
    said.append(make("strong", "", aide.name), make("small", aide.stands === "needs" ? "is-asks" : "", standing(aide, t)));
    a.append(tile(aide), said, make("time", "", n || !aide.last ? "" : brief(aide.last, t)));
    item.append(a);
    return item;
  }), now = rows.map(row => row.outerHTML).join("");
  if (now === listed && box.children.length) return;
  const on = box.contains(document.activeElement) ? document.activeElement.getAttribute("href") : "";
  listed = now;
  box.replaceChildren(...rows);
  if (on) box.querySelector(`a[href="${CSS.escape(on)}"]`)?.focus({preventScroll: true});
}

// ------------------------------------------------------------------ writing one
function leave() {
  const writing = form || view?.writing();
  if (writing?.changed() && !window.confirm(t("f_lose"))) return false;
  form = null;
  view?.drop();
  return true;
}
async function write(aide) {
  const mine = form = {id: aide?.id || "", changed: () => false};
  if (!offers) {
    root.replaceChildren();
    try { offers = await api("/options"); } catch (error) {
      if (form !== mine) return;
      const none = make("div", "fl-none"), back = link(aide ? {id: aide.id} : {}, "btn ghost small");
      back.textContent = t("back");
      none.append(icon("warn"), make("p", "", error.message), back);
      root.replaceChildren(none);
      return;
    }
    if (form !== mine) return;
  }
  const now = {id: aide?.id || "", name: aide?.name || "", icon: aide?.icon || icons[0], job: aide?.job || "", folder: aide?.folder_key || offers.projects[0]?.key || "",
    agent: aide?.agent || offers.usual || offers.agents[0]?.id || "", model: aide?.model || "", effort: aide?.effort || "", asks: aide?.asks || "each",
    skills: (aide?.skills || []).map(one => ({...one}))};
  // HX-111: one to begin from fills what he has not written himself. Filling it is not writing: leaving then asks nothing.
  let was = JSON.stringify(now), filled = {name: "", icon: icons[0], job: ""}, given = "[]";
  const from = aide ? null : starts.find(one => one.id === new URLSearchParams(location.search).get("from"));
  function fill(one) {
    const clean = JSON.stringify(now) === was;
    for (const key of Object.keys(filled)) if (!now[key].trim() || now[key] === filled[key]) now[key] = one[key];
    filled = {name: one.name, icon: one.icon, job: one.job};
    if (JSON.stringify(now.skills) === given) now.skills = one.skills.map(its => ({...its}));
    given = JSON.stringify(one.skills);
    if (clean) was = JSON.stringify(now);
  }
  if (from) fill(from);
  mine.changed = () => JSON.stringify(now) !== was;
  const box = make("form", "fl-edit hp-edit"), name = make("input"), job = make("textarea"), who = make("div", "hp-who"), wrong = make("p", "hp-wrong"), foot = make("div", "fl-bar"), ok = make("button", "btn", t("save"));
  const write = (node, key, words) => { Object.assign(node, words); node.value = now[key]; node.addEventListener("input", () => { now[key] = node.value; }); };
  write(name, "name", {maxLength: most.name, placeholder: t("f_name_ph"), required: true, autocomplete: "off"});
  write(job, "job", {maxLength: most.job, placeholder: t("f_job_ph"), required: true, rows: 5});
  const marks = make("fieldset", "hp-icons");
  marks.append(make("legend", "", t("f_icon")), ...icons.map(one => {
    const holder = make("label"), pick = make("input");
    Object.assign(pick, {type: "radio", name: "icon", value: one, checked: one === now.icon});
    holder.title = t("i_" + one);
    pick.setAttribute("aria-label", holder.title);
    pick.addEventListener("change", () => { now.icon = one; });
    holder.append(pick, face(one));
    return holder;
  }));
  const helped = aide ? null : help(), talked = aide ? make("p", "hp-help") : null;
  if (aide) {                 // HX-134: in a conversation of its own he says what should change, and it comes back on a card
    const go = make("a", "btn ghost small", t("f_talk"));
    go.href = "/chat?" + new URLSearchParams({aide: aide.id, prompt: t("f_talk_text")});
    go.prepend(icon("spark"));
    talked.append(go, make("small", "", t("f_talk_hint")));
  }
  // HX-123: what he wrote goes to the chat, where an agent answers with the whole helper on a card. A text too long for a link needs no help.
  function help() {
    const row = make("p", "hp-help"), go = make("a", "btn ghost small"), to = new URL(advice.href), one = to.searchParams.get("prompt"), first = now.folder;
    const rest = all => JSON.stringify({...all, job: "", folder: ""}), point = () => {
      const words = now.job.trim(), said = words ? [t("f_help_text"), words, ...(now.folder === first ? [] : [`${t("f_project")}: ${now.folder}`])].join("\n\n") : one;
      row.hidden = said.length > LINK;
      to.searchParams.set("prompt", said);
      go.href = to.href;
    };
    go.append(icon("spark"), t("f_help"));
    go.addEventListener("click", event => { if (!event.ctrlKey && !event.metaKey && !event.shiftKey && rest(now) === rest(JSON.parse(was))) form = null; });
    job.addEventListener("input", point);
    row.point = point;
    row.append(go, make("small", "", t("f_help_hint")));
    point();
    return row;
  }
  const begin = aide ? null : make("fieldset", "hp-begin"), knows = skills(now, {t, most, folder: () => now.folder});
  begin?.append(make("legend", "", t("starts")), ...starts.map(one => {
    const press = button(one.name, () => {
      fill(one);
      name.value = now.name;
      job.value = now.job;
      knows.draw();
      helped?.point();
      marks.querySelector(`[value="${CSS.escape(now.icon)}"]`).checked = true;
      begin.querySelectorAll("button").forEach(other => other.setAttribute("aria-pressed", String(other === press)));
    });
    press.prepend(face(one.icon));
    press.title = one.line;
    press.setAttribute("aria-pressed", String(one === from));
    return press;
  }));
  // The models are the agent's and the efforts the model's: another one of these draws them again.
  function whose(on = "") {
    const agent = offers.agents.find(a => a.id === now.agent), models = agent?.models || {}, efforts = models[now.model] || [];
    if (agent && !agent.asks.includes(now.asks)) now.asks = "each";
    const set = (key, clears = []) => value => { now[key] = value; clears.forEach(k => { now[k] = ""; }); whose(key); };
    const parts = {agent: field(t("f_agent"), choose(offers.agents.map(a => [a.id, a.name]), now.agent, set("agent", ["model", "effort"]))),
      model: field(t("f_model"), choose([["", t("f_usual")], ...Object.keys(models).map(m => [m, offers.names[m] || m])], now.model, set("model", ["effort"]))),
      effort: efforts.length ? field(t("f_effort"), choose([["", t("f_usual")], ...efforts.map(e => [e, offers.efforts[e] || e])], now.effort, set("effort"))) : null,
      asks: field(t("f_asks"), choose((agent?.asks || ["each"]).map(a => [a, offers.asks[a]]), now.asks, set("asks")))};
    who.replaceChildren(...Object.values(parts).filter(Boolean));
    if (on) parts[on]?.querySelector("select").focus();
  }
  whose();
  wrong.setAttribute("role", "alert");
  wrong.hidden = true;
  ok.type = "submit";
  foot.append(ok, Object.assign(link(aide ? {id: aide.id} : {}, "btn ghost"), {textContent: t("cancel")}));
  box.append(make("h3", "", aide ? aide.name : t("new")), ...(begin ? [begin] : []), field(t("f_name"), name), marks, field(t("f_job"), job, "", t("f_job_hint")), ...[helped, talked].filter(Boolean), knows.box,
    field(t("f_project"), choose(offers.projects.map(p => [p.key, named(p.label)]), now.folder, value => { now.folder = value; helped?.point(); })), who, wrong, foot);
  box.addEventListener("submit", async event => {
    event.preventDefault();
    if (ok.getAttribute("aria-busy")) return;
    ok.setAttribute("aria-busy", "true");
    try {
      const {id, ...rest} = await api("", now);
      data = rest;
      form = null;
      go({id}, true);
      tell(t("saved"));
    } catch (error) {
      wrong.textContent = error.message;
      wrong.hidden = false;
    }
    ok.removeAttribute("aria-busy");
  });
  root.replaceChildren(box);
  if (wide.matches || !aide) name.focus();       // on a phone the keyboard would cover what he came to change
}

// ------------------------------------------------------------------ what changes by itself
async function refresh() {
  clearTimeout(timer);
  const mine = ++asked, id = place().id;
  try {
    const got = await api("?id=" + encodeURIComponent(id));
    if (mine !== asked) return;
    data = got;
    if (!form) draw();
  } catch (error) {
    if (mine === asked && !form && data.one?.id !== id) tell(error.message, "bad");      // of a page that is already drawn, the next look says it
  }
  soon();
}
function soon() {
  clearTimeout(timer);
  if (!document.hidden) timer = setTimeout(refresh, data.aides.some(one => one.n.working || one.looking) ? SOON : LATER);
}
document.addEventListener("visibilitychange", () => document.hidden ? clearTimeout(timer) : refresh());
window.addEventListener("popstate", () => {
  const to = location.href;
  if (!leave()) { history.pushState({}, "", address(form ? {id: form.id, edit: form.id ? "1" : "new"} : {id: view.writing().aide})); return; }
  if (location.href === to) draw(true);
});
window.addEventListener("beforeunload", event => { if ((form || view?.writing())?.changed()) event.preventDefault(); });
wide.addEventListener("change", () => { if (!form) draw(true); });

draw(true);
soon();
