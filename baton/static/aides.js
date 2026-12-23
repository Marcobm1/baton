// HX-108: his helpers (baton/routes/aides.py): the job of each one, what it proposes (HX-110), what it does by itself (HX-109),
// its conversations by how they stand and what it remembers. The address says which one is open and whether it is being written, so Back works. How each conversation
// stands comes worked out by the server: here nothing is decided, only drawn.
const root = document.querySelector("[data-aides]"), fresh = document.querySelector("[data-new-aide]");
const read = id => JSON.parse(document.getElementById(id).textContent), T = read("hp-strings"), lang = document.documentElement.lang || "en";
const t = (key, words = {}) => (T[key] ?? key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
const wide = matchMedia("(min-width: 900px)"), SOON = 5000, LATER = 20000;
const MARK = {needs: ["ask", "is-asks"], working: ["circle-dashed", "is-going is-turning"], waiting: ["clock", "is-quiet"], done: ["circle-check", "is-done"]};
const STANDS = Object.keys(MARK);

const {icons, most, starts, ...started} = read("hp-first");
let data = started, offers = null, form = null, writing = null, timer = 0, asked = 0;
let looking = "", wrong = null, unfolded = false;            // HX-110: whose look is being opened, why it was not, and whether he sees what he dismissed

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
function button(text, run, cls = "btn ghost small") {
  const node = make("button", cls, text);
  node.type = "button";
  node.addEventListener("click", run);
  return node;
}
const tell = (text, kind = "ok") => window.BatonNotify.toast(text, {kind});
const doing = run => async () => { try { await run(); } catch (error) { tell(error.message, "bad"); } };
const ago = seconds => window.HuoAgo.text(Math.max(0, Date.now() / 1000 - seconds));
function took(seconds) {
  const m = Math.floor(Math.max(0, Date.now() / 1000 - seconds) / 60), h = Math.floor(m / 60);
  return m < 1 ? "< 1 min" : m < 60 ? `${m} min` : h < 48 ? `${h} h ${m % 60} min` : `${Math.floor(h / 24)} d`;
}
function clock(seconds) {
  const at = new Date(seconds * 1000), today = at.toDateString() === new Date().toDateString();
  return at.toLocaleString(lang, {hour: "2-digit", minute: "2-digit", ...(today ? {} : {weekday: "short", day: "numeric", month: "short"})});
}
async function api(path = "", body) {
  const response = await fetch("/api/aides" + path, {credentials: "same-origin", cache: "no-store",
    ...(body ? {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": root.dataset.csrf}} : {})});
  const got = await response.json().catch(() => ({}));        // silent: the status says it failed
  if (!response.ok) throw Object.assign(new Error(typeof got.detail === "string" ? got.detail : t("failed")), {status: response.status});
  return got;
}
async function change(path, body) {
  const got = await api(path, body);
  asked++;                                         // a look at the server that began before this one says less
  data = got;
  draw();
  if (got.one?.id === place().id) soon(); else refresh();
}
// Draws again only what changed, so that a look at the server moves nothing under his hand.
const drawn = new WeakMap();
function put(box, ...nodes) {
  const parts = nodes.flat().filter(Boolean), said = parts.map(node => node.outerHTML).join("");
  if (drawn.get(box) === said) return;
  const had = box.contains(document.activeElement) ? document.activeElement : null, on = had?.getAttribute("href"), key = had?.dataset.key;
  drawn.set(box, said);
  box.replaceChildren(...parts);
  if (on || key) box.querySelector(on ? `a[href="${CSS.escape(on)}"]` : `[data-key="${CSS.escape(key)}"]`)?.focus({preventScroll: true});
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
  history[replace ? "replaceState" : "pushState"]({}, "", address(to));
  draw(true);
}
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
  fresh.hidden = !data.aides.length || !!at.edit || at.asked && !wide.matches;
  if (at.edit) return write(at.edit === "new" ? null : known(at.id));
  form = null;
  if (!data.aides.length) {
    const none = make("div", "fl-none"), first = link({edit: "new"}, "btn");
    first.append(icon("plus"), t("new"));
    none.append(icon("helpers"), make("h3", "", t("none_title")), make("p", "", t("none")), first);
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
    const list = make("ul", "fl-list"), one = make("section", "fl-one");
    list.setAttribute("aria-label", t("title"));
    one.tabIndex = -1;
    box.append(list, one);
    root.replaceChildren(box);
  }
  box.classList.toggle("has-one", at.asked);
  put(box.firstChild, data.aides.map(aide => row(aide, aide.id === at.id)));
  detail(box.lastChild, known(at.id));
  if (moved && data.one?.id !== at.id) refresh();
  if (moved && at.asked && !wide.matches) box.lastChild.focus({preventScroll: true});
}

// A folder of this computer by its name; a repository as it is.
const named = label => /^([A-Za-z]:|[\\/])/.test(label) ? label.split(/[\\/]/).filter(Boolean).pop() : label;

// ------------------------------------------------------------------ the list
function tile(aide) {
  const box = make("span", "hp-tile");
  box.append(icon(aide.icon));
  return box;
}
function row(aide, current) {
  const item = make("li"), a = link({id: aide.id}), how = aide.stands;
  if (current) a.setAttribute("aria-current", "true");
  const offers = aide.proposed && how !== "needs" && how !== "working";
  const said = offers ? t(aide.proposed === 1 ? "proposed_1" : "proposed_n", {n: aide.proposed}) : !how ? t("quiet") : how === "needs" ? t(aide.n.needs === 1 ? "needs_1" : "needs_n", {n: aide.n.needs}) : how === "done" ? `${t("done")} · ${ago(aide.last)}` : t(how);
  a.append(tile(aide), make("strong", "", aide.name), make("small", how === "needs" || offers ? "is-asks" : "", said));
  item.append(a);
  return item;
}

// ------------------------------------------------------------------ one of them
function detail(box, aide) {
  if (!aide) { drawn.delete(box); box.replaceChildren(); writing = null; return; }
  if (box.dataset.id !== aide.id || !box.querySelector(".hp-work")) {
    box.dataset.id = aide.id;
    writing = wrong = null;
    unfolded = false;
    const parts = ["hp-head", "hp-props", "hp-times", "hp-work", "hp-memory"].map(name => make(name === "hp-head" ? "div" : "section", name));
    box.replaceChildren(...parts);
    box.scrollTop = 0;
  }
  box.setAttribute("aria-label", aide.name);
  const [head, props, times, work, memory] = box.children, one = data.one?.id === aide.id ? data.one : null;
  put(head, title(aide));
  const more = head.querySelector("[data-more]");
  more.onclick = () => window.HuoMenu.open(more, `${t("more")}: ${aide.name}`, [
    {text: t("edit"), icon: "edit", run: () => go({id: aide.id, edit: "1"})}, null,
    {text: t("delete"), icon: "trash", danger: true, run: doing(async () => {
      if (!window.confirm(t("delete_sure", {name: aide.name}))) return;
      data = await api(`/${aide.id}/delete`, {});
      go({}, true);
    })}]);
  const job = head.querySelector(".hp-job"), whole = head.querySelector("[data-whole]");
  whole.hidden = job.classList.contains("is-whole") || job.scrollHeight <= job.clientHeight + 1;
  whole.onclick = () => { job.classList.add("is-whole"); whole.hidden = true; };
  if (!one) return;
  proposes(props, aide, one.proposals);
  byItself(times, aide, one.times);
  put(work, ...works(one));
  remembers(memory, aide, one.memory);
}
function title(aide) {
  const back = link({}, "btn ghost small fl-back"), head = make("header", "fl-title"), name = make("h3", "", aide.name), chat = make("a", "btn small", t("chat")), more = make("button", "hp-more");
  back.append(icon("left"), t("back"));
  chat.href = aide.href;
  chat.prepend(icon("plus"));
  more.type = "button";
  more.dataset.more = "";
  more.title = t("more");
  more.setAttribute("aria-label", `${t("more")}: ${aide.name}`);
  more.setAttribute("aria-haspopup", "menu");
  more.append(icon("more"));
  head.append(tile(aide), name, chat, more);
  const meta = make("p", "fl-meta"), mark = make("span", "agent-mark");
  mark.dataset.mark = {"claude-code": "Cc", codex: "Cx", gemini: "G", opencode: "Oc"}[aide.agent] || "";
  const who = make("span", "", aide.agent_name);
  who.prepend(mark);
  meta.append(who, ...[aide.model_name, aide.gone ? "" : named(aide.folder), aide.asks === "full" ? aide.asks_name : t("asks", {what: aide.asks_name.toLowerCase()})].filter(Boolean).map(text => make("span", "", text)));
  const whole = button(t("whole"), () => {}, "hp-whole");
  whole.dataset.whole = "";
  return [back, head, make("p", "hp-job", aide.job), whole, meta, aide.gone ? make("p", "rt-hint warn", t("gone")) : null];
}
// ------------------------------------------------------------------ what it proposes
// A look only reads and may take minutes: the server says when it is over. "Start" opens a conversation with the text in the box.
function proposes(box, aide, p) {
  const keyed = (key, text, cls = "btn ghost small") => { const node = make("button", cls, text); node.type = "button"; node.dataset.key = key; return node; };
  const head = make("div", "hp-line"), going = looking === aide.id || p.since, press = keyed(going ? "stop" : "look", t(going ? "look_stop" : "look")), out = [head];
  head.append(make("h4", "", t("props")));
  if (!p.can) out.push(make("p", "rt-hint", t("err_reader")));
  else if (going || !aide.gone) { press.prepend(icon(going ? "stop" : "search")); head.append(press); }
  if (going) {
    const line = make("p", "hp-going", p.since ? `${t("looking")} · ${took(p.since)}` : t("looking"));
    line.prepend(icon(...MARK.working));
    line.setAttribute("role", "status");
    out.push(line);
  } else if (wrong) {
    const line = make("p", "hp-wrong", wrong.text);
    line.setAttribute("role", "alert");
    out.push(line);
    if (wrong.here) out.push(keyed("here", t("look_here"), "btn ghost small hp-here"));
  } else if (p.wrong) out.push(make("p", "rt-hint warn", `${t("look_failed", {when: ago(p.at)})} ${p.wrong}`));
  if (p.open.length) {
    const list = make("ul", "hp-by hp-offers");
    list.append(...p.open.map(one => {
      const item = make("li"), words = make("div"), start = make("a", "btn ghost small", t("start")), foot = make("div", "hp-acts"), no = keyed(one.id + "-no", t("dismiss"));
      words.append(make("strong", "", one.title), make("small", "", one.why));
      if (one.link) {
        const to = make("a", "", "#" + (one.link.match(/\/(?:pull|issues)\/(\d+)/)?.[1] || "GitHub"));
        Object.assign(to, {href: one.link, target: "_blank", rel: "noopener noreferrer"});
        words.lastChild.append(" ", to);
      }
      start.href = `/chat?aide=${aide.id}&proposal=${one.id}`;
      start.title = one.ask;
      start.setAttribute("aria-label", `${t("start")}: ${one.title}`);
      no.setAttribute("aria-label", `${t("dismiss")}: ${one.title}`);
      foot.append(no, start);
      item.append(words, foot);
      return item;
    }));
    out.push(list);
  } else if (p.can && !going && !wrong && !p.wrong) out.push(make("p", "rt-hint", p.at ? t("looked_none", {when: ago(p.at)}) : t("props_none")));
  if (p.dismissed.length) {
    const fold = keyed("fold", t("dismissed_n", {n: p.dismissed.length}), "hp-whole");
    fold.setAttribute("aria-expanded", String(unfolded));
    out.push(fold);
    if (unfolded) {
      const list = make("ul", "hp-by hp-no");
      list.append(...p.dismissed.map(one => {
        const item = make("li"), back = keyed(one.id + "-back", t("bring_back"));
        back.setAttribute("aria-label", `${t("bring_back")}: ${one.title}`);
        item.append(make("strong", "", one.title), back);
        return item;
      }));
      out.push(list);
    }
  }
  put(box, ...out);
  const decide = (id, what) => change(`/${aide.id}/proposals/${id}`, {do: what});
  box.onclick = event => {
    const [id, what] = (event.target.closest("button")?.dataset.key || "").split("-");
    if (id === "look" || id === "here") look(aide, id === "here");
    else if (id === "stop") doing(() => change(`/${aide.id}/look`, {do: "stop"}))();
    else if (id === "fold") { unfolded = !unfolded; draw(); }
    else if (what === "back") doing(() => decide(id, "back"))();
    else if (what === "no") doing(async () => {
      await decide(id, "dismiss");
      if (document.activeElement === document.body) (box.querySelector("[data-key$='-no']") || box.querySelector("[data-key='look']"))?.focus({preventScroll: true});
      window.BatonNotify.undo(t("dismissed"), doing(() => decide(id, "back")));
    })();
  };
}
async function look(aide, here) {
  if (looking) return;
  looking = aide.id;
  wrong = null;
  draw();
  try { await change(`/${aide.id}/look`, {do: "now", here}); } catch (error) {
    if (place().id === aide.id) wrong = {text: error.message, here: error.status === 403 && !here};
  }
  looking = "";
  if (!form) draw();
}

// ------------------------------------------------------------------ what it does by itself
// Its form takes the place of the rows. While he writes there, a look at the server does not touch it.
function byItself(box, aide, times) {
  if (writing) return;
  const wanted = times.find(x => x.id === new URLSearchParams(location.search).get("when"));
  if (wanted) { history.replaceState({}, "", address({id: aide.id})); return plan(box, aide, wanted); }
  const head = make("div", "hp-line"), add = make("button", "btn ghost small", t("time_add")), list = make("ul", "hp-by");
  add.type = "button";
  add.dataset.key = "add";
  add.prepend(icon("plus"));
  head.append(make("h4", "", t("times")), add);
  list.append(...times.map(timed));
  put(box, head, times.length ? list : make("p", "rt-hint", t("times_none")));
  const act = (x, what) => doing(async () => {
    if (what === "run") tell(t("time_going"));
    await change(`/${aide.id}/times/${x.id}`, {do: what});
  });
  box.onclick = event => {
    const press = event.target.closest("button"), [id, what] = (press?.dataset.key || "").split("-"), x = times.find(one => one.id === id);
    if (id === "add") plan(box, aide);
    else if (x && what === "on") act(x, x.on ? "off" : "on")();
    else if (x) window.HuoMenu.open(press, `${t("more")}: ${x.title}`, [
      ...(x.starts === "days" && !x.held ? [{text: t("run_now"), icon: "play", run: act(x, "run")}] : []),
      {text: t("edit"), icon: "edit", run: () => plan(box, aide, x)}, null, {text: t("delete"), icon: "trash", danger: true, run: act(x, "delete")}]);
  };
}
function timed(x) {
  const item = make("li", x.on ? "" : "is-off"), words = make("div"), on = make("button", "rt-switch"), more = make("button", "hp-more");
  words.title = x.text;
  words.append(make("strong", "", x.title), make("small", "", [x.look && x.text && t("t_look"), x.when, x.next && t("next", {when: x.next})].filter(Boolean).join(" · ")));
  if (x.last) words.append(make("small", x.bad ? "is-bad" : "", x.last));
  on.type = more.type = "button";
  on.dataset.key = x.id + "-on";
  more.dataset.key = x.id + "-more";
  on.setAttribute("role", "switch");
  on.setAttribute("aria-checked", String(x.on));
  on.setAttribute("aria-label", x.title);
  on.title = t(x.on ? "turn_off" : "turn_on");
  on.append(make("span"));
  more.title = t("more");
  more.setAttribute("aria-label", `${t("more")}: ${x.title}`);
  more.setAttribute("aria-haspopup", "menu");
  more.append(icon("more"));
  item.append(words, on, more);
  return item;
}
function plan(box, aide, x) {
  const opens = x && x.starts !== "days";
  const now = {id: x?.id || "", look: !!x?.look, text: x?.text || "", starts: x?.starts || "days", days: [...(x?.days || [0, 1, 2, 3, 4])], at: [...(x?.at || ["09:00"])], cap: opens ? x.cap : 10}, was = JSON.stringify(now);
  const mine = writing = {aide: aide.id, changed: () => JSON.stringify(now) !== was};
  const holder = make("form", "fl-edit rt-form hp-plan"), text = make("textarea"), when = make("div", "rt-when"), bad = make("p", "hp-wrong"), foot = make("div", "fl-bar"), ok = make("button", "btn small", t("save"));
  const close = () => { writing = null; if (data.one?.id === aide.id) byItself(box, aide, data.one.times); box.querySelector(`[data-key="${now.id ? now.id + "-more" : "add"}"]`)?.focus({preventScroll: true}); };
  Object.assign(text, {value: now.text, maxLength: 5000, rows: 3});
  text.addEventListener("input", () => { now.text = text.value; });
  const starts = aide.repo || opens ? field(t("t_starts"), choose(["days", "pr", "issue"].map(key => [key, t("t_" + key)]), now.starts, value => { now.starts = value; whenever(); })) : null;
  function hours(focus = -1) {
    const line = make("div", "rt-row"), more = button(t("more_times"), () => { now.at.push("13:00"); whenever(now.at.length - 1); });
    now.at.forEach((at, n) => {
      const one = make("span", "rt-time"), input = make("input"), less = button("", () => { now.at.splice(n, 1); whenever(Math.max(0, n - 1)); }, "rt-x");
      Object.assign(input, {type: "time", value: at, required: true});
      input.setAttribute("aria-label", t("time"));
      input.addEventListener("input", () => { now.at[n] = input.value; });
      less.title = t("less_time");
      less.setAttribute("aria-label", less.title);
      less.append(icon("x"));
      one.append(input, ...(now.at.length > 1 ? [less] : []));
      line.append(one);
      if (n === focus) setTimeout(() => input.focus());
    });
    more.prepend(icon("plus"));
    if (now.at.length < 12) line.append(more);
    return line;
  }
  function whenever(focus) {
    if (now.starts !== "days") {
      const most = make("input");
      Object.assign(most, {type: "number", min: 1, max: 700, value: now.cap, required: true});
      most.addEventListener("input", () => { now.cap = most.value; });
      return when.replaceChildren(make("p", "rt-hint", t("t_opened")), field(t("cap"), most, "hp-most"));
    }
    const days = make("fieldset", "recurring-days");
    days.append(make("legend", "", t("days")), ...[0, 1, 2, 3, 4, 5, 6].map(day => {
      const one = make("label", "", t("day_" + day)), pick = make("input");
      Object.assign(pick, {type: "checkbox", checked: now.days.includes(day)});
      pick.addEventListener("change", () => { now.days = [0, 1, 2, 3, 4, 5, 6].filter(d => d === day ? pick.checked : now.days.includes(d)); });
      one.prepend(pick);
      return one;
    }));
    when.replaceChildren(hours(focus), days);
  }
  // What it is: a message that begins a conversation, or a look (HX-110), with nothing it has to be told.
  const told = field(t("t_text"), text), does = data.one.proposals.can && !opens || now.look ? field(t("t_does"), choose([["say", t("t_say")], ["look", t("t_look")]], now.look ? "look" : "say", value => { now.look = value === "look"; which(); })) : null;
  function which() {
    told.firstChild.data = t(now.look ? "t_focus" : "t_text");
    text.required = !now.look;
    text.placeholder = t(now.look ? "t_focus_ph" : "t_text_ph");
    if (starts) starts.hidden = now.look;
    if (now.look && now.starts !== "days") { now.starts = "days"; starts.querySelector("select").value = "days"; }
    whenever();
  }
  which();
  bad.setAttribute("role", "alert");
  bad.hidden = true;
  ok.type = "submit";
  foot.append(ok, button(t("cancel"), close));
  holder.setAttribute("aria-label", t("times"));
  holder.append(...[does, told, starts, when, bad, foot].filter(Boolean));
  holder.addEventListener("submit", async event => {
    event.preventDefault();
    if (ok.getAttribute("aria-busy")) return;
    ok.setAttribute("aria-busy", "true");
    try {
      const got = await api(`/${aide.id}/times`, now);
      asked++;
      data = got;
      if (writing === mine) close();
      draw();
      soon();
      tell(t("saved"));
    } catch (error) {
      bad.textContent = error.message;
      bad.hidden = false;
    }
    ok.removeAttribute("aria-busy");
  });
  box.onclick = null;
  drawn.delete(box);
  box.replaceChildren(make("h4", "", t("times")), holder);
  text.focus({preventScroll: !x});
}

function works(one) {
  const out = [make("h4", "", t("work"))];
  if (!one.work.length) return [...out, make("p", "rt-hint", t("no_work"))];
  STANDS.forEach(how => {
    const rows = one.work.filter(r => r.stands === how);
    if (!rows.length) return;
    const list = make("ul", "hp-rows");
    list.setAttribute("aria-label", t(how));
    list.append(...rows.map(r => {
      const item = make("li"), a = make("a");
      a.href = r.href;
      a.append(icon(...MARK[how]), make("strong", "", r.title || t("chat")), pull(r.pull) || "", make("small", how === "needs" ? "is-asks" : "", said(r, how)));
      item.append(a);
      return item;
    }));
    out.push(make("h5", "", t(how)), list);
  });
  if (one.more) out.push(make("p", "rt-hint", t("older", {n: one.more})));
  return out;
}
function said(r, how) {
  if (how === "needs") return t("why_" + r.state);
  if (how === "working") return r.since ? took(r.since) : "";
  if (how === "done") return ago(r.updated_at);
  return r.away ? t("until", {when: clock(r.away)}) : r.waits ? t("waits_" + r.waits) : ago(r.updated_at);
}
function pull(one) {
  if (!one) return null;
  const mark = make("span", "hp-pull");
  mark.dataset.how = one.state;
  mark.title = `${one.repo}#${one.number} · ${t("pull_" + one.state)}`;
  mark.setAttribute("role", "img");
  mark.setAttribute("aria-label", mark.title);
  mark.append(icon(one.state === "open" ? "pr" : "pr-" + one.state), String(one.number));
  return mark;
}

// What it remembers is his: he can change any of it. While he writes, a look at the server does not touch it.
function remembers(box, aide, memory) {
  let area = box.querySelector("textarea");
  if (area && box.dataset.id === aide.id && (area.value !== area.defaultValue || box.dataset.sha === memory.sha256 + memory.accepted)) return;
  box.dataset.id = aide.id;
  box.dataset.sha = memory.sha256 + memory.accepted;
  const foot = make("div", "fl-bar"), head = make("h4", "", t("memory")), moved = memory.text && !memory.accepted;
  area = make("textarea");
  area.defaultValue = memory.text;
  area.maxLength = memory.most;
  area.placeholder = t("memory_none");
  area.title = memory.path;
  area.setAttribute("aria-label", t("memory"));
  area.rows = 2;
  const save = button(t(moved ? "memory_accept" : "save"), doing(async () => {
    const got = await api(`/${aide.id}/memory`, {text: area.value, was: memory.sha256});
    area.defaultValue = area.value;
    if (data.one?.id === aide.id) data.one.memory = got.memory;
    remembers(box, aide, got.memory);
    tell(t("saved"));
  }), "btn small"), undo = button(t("cancel"), () => { area.value = area.defaultValue; look(); });
  const look = () => {
    const changed = area.value !== area.defaultValue;
    save.textContent = t(moved && !changed ? "memory_accept" : "save");
    save.hidden = !changed && !moved;
    undo.hidden = !changed;
    foot.hidden = save.hidden;
  };
  area.addEventListener("input", look);
  foot.append(save, undo);
  look();
  box.replaceChildren(...[head, moved ? make("p", "rt-hint warn", t("memory_moved")) : null, area, foot].filter(Boolean));
}

// ------------------------------------------------------------------ writing one
function leave() {
  if ((form || writing)?.changed() && !window.confirm(t("f_lose"))) return false;
  form = writing = null;
  return true;
}
function field(label, node, cls = "", hint = "") {
  const holder = make("label", cls, label);
  holder.append(node);
  if (hint) holder.append(make("span", "rt-hint", hint));
  return holder;
}
// `rows`: [value, text]. What it has and is not offered any more stays, to be seen.
function choose(rows, value, run) {
  const node = make("select"), all = value && !rows.some(r => r[0] === value) ? [[value, value], ...rows] : rows;
  node.append(...all.map(([key, text]) => new Option(text, key)));
  node.value = value || all[0]?.[0] || "";
  if (run) node.addEventListener("change", () => run(node.value));
  return node;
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
    agent: aide?.agent || offers.usual || offers.agents[0]?.id || "", model: aide?.model || "", effort: aide?.effort || "", asks: aide?.asks || "each"};
  // HX-111: one to begin from fills what he has not written himself. Filling it is not writing: leaving then asks nothing.
  let was = JSON.stringify(now), filled = {name: "", icon: icons[0], job: ""};
  const from = aide ? null : starts.find(one => one.id === new URLSearchParams(location.search).get("from"));
  function fill(one) {
    const clean = JSON.stringify(now) === was;
    for (const key of Object.keys(filled)) if (!now[key].trim() || now[key] === filled[key]) now[key] = one[key];
    filled = {name: one.name, icon: one.icon, job: one.job};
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
    holder.append(pick, icon(one));
    return holder;
  }));
  const begin = aide ? null : make("fieldset", "hp-begin");
  begin?.append(make("legend", "", t("starts")), ...starts.map(one => {
    const press = button(one.name, () => {
      fill(one);
      name.value = now.name;
      job.value = now.job;
      marks.querySelector(`[value="${CSS.escape(now.icon)}"]`).checked = true;
      begin.querySelectorAll("button").forEach(other => other.setAttribute("aria-pressed", String(other === press)));
    });
    press.prepend(icon(one.icon));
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
  box.append(make("h3", "", aide ? aide.name : t("new")), ...(begin ? [begin] : []), field(t("f_name"), name), marks, field(t("f_job"), job, "", t("f_job_hint")),
    field(t("f_project"), choose(offers.projects.map(p => [p.key, named(p.label)]), now.folder, value => { now.folder = value; })), who, wrong, foot);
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
  if (!leave()) { history.pushState({}, "", address(form ? {id: form.id, edit: form.id ? "1" : "new"} : {id: writing.aide})); return; }
  if (location.href === to) draw(true);
});
window.addEventListener("beforeunload", event => { if ((form || writing)?.changed()) event.preventDefault(); });
wide.addEventListener("change", () => { if (!form) draw(true); });

draw(true);
soon();
