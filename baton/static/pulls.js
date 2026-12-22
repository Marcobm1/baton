// HX-66: the pull requests and issues of every repository: the list, one of them, and his presses on it.
// The page (/pulls, /issues) and a tab of the chat's panel mount the same view. What people wrote on
// GitHub is Markdown for the chat's own renderer, which escapes it, or is set as text.
const here = new URL(import.meta.url);
const {make, iconButton, failure, fileCard, stats, readingOf} = await import(new URL("workbench.js" + here.search, here).href);
const W = await fetch("/api/pulls/words" + here.search, {credentials: "same-origin"}).then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
const lang = document.documentElement.lang || "en";
export const t = (key, words = {}) => (W[key] ?? key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
const many = (key, n, words = {}) => t(key + (n === 1 ? "_one" : ""), {n: n.toLocaleString(lang), ...words});
const tell = (text, kind = "ok", more = {}) => window.BatonNotify.toast(text, {kind, ...more});
const LOOK = "huo-pulls", NOTES = "huo-pull-notes:", SEEN = "huo-pull-seen:", EVERY = 60000, SOON = 20000, WEEK = 7 * 86400;

const icon = (name, cls) => { const node = window.HuoIcon.el(name); if (cls) node.classList.add(cls); return node; };
function button(text, cls, run, name) {
  const node = make("button", cls || "btn ghost small", text);
  node.type = "button";
  if (name) node.prepend(icon(name));
  node.addEventListener("click", run);
  return node;
}
function menuButton(text, cls, name, items) {
  const node = button(text, cls, () => window.HuoMenu.open(node, text, items()), name);
  node.setAttribute("aria-haspopup", "menu");
  node.setAttribute("aria-expanded", "false");
  node.append(icon("down"));
  return node;
}
export async function call(path, body, csrf) {
  const response = await fetch(path.startsWith("/") ? path : "/api/pulls/" + path, {credentials: "same-origin", cache: "no-store",
    ...(body ? {method: "POST", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}} : {})});
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : data.detail?.text || t("failed")), {status: response.status});
  return data;
}
function keep(key, value) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(value)); } catch { /* silent: it lasts as long as this page */ }
}
function kept(key, other) {
  try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch { return other; }
}
function when(iso) {
  const node = make("time"), date = new Date(iso), age = Math.max(0, (Date.now() - date) / 1000);
  if (!iso || isNaN(date)) return node;
  node.dateTime = iso;
  node.title = date.toLocaleString(lang);
  if (age < WEEK) { node.dataset.ago = Math.round(age); node.textContent = window.HuoAgo.text(age); }
  else node.textContent = date.toLocaleDateString(lang, {day: "numeric", month: "short", ...(date.getFullYear() === new Date().getFullYear() ? {} : {year: "numeric"})});
  return node;
}
// The words of somebody on GitHub. A block of commands of theirs is never offered to his terminal.
function prose(text, cls = "") {
  const body = make("div", "msg-body pl-prose " + cls);
  window.BatonChat.drawMd(body, text);
  body.querySelectorAll("[data-code-run]").forEach(node => node.remove());
  return body;
}
const mono = text => make("code", "pl-branch", text);
const refOf = one => one.repo + "/" + one.number;
const parts = ref => { const cut = ref.lastIndexOf("/"); return {repo: ref.slice(0, cut), number: Number(ref.slice(cut + 1))}; };
// "https://github.com/o/r/pull/12", "o/r#12" or "o/r/12".
export function named(text) {
  const m = /^(?:https:\/\/github\.com\/)?([\w-]+\/[\w.-]+?)(?:\/(?:pull|issues)\/|#|\/)(\d{1,8})(?:[/?#].*)?$/.exec(text.trim());
  return m ? m[1] + "/" + m[2] : "";
}

const STATE = {open: "pr", draft: "pr-draft", merged: "pr-merged", closed: "pr-closed"}, ISSUE = {open: "issue", done: "circle-check", dropped: "circle-slash"};
const CHECK = {passed: "circle-check", failed: "circle-x", pending: "circle-dashed", waits: "warn", skipped: "circle-slash", none: "circle-slash"};
const glyph = one => icon((one.kind === "issue" ? ISSUE : STATE)[one.state], "is-" + one.state);
function label(one) {
  const chip = make("span", "pl-label"), dot = make("i");
  if (one.color) dot.style.background = "#" + one.color;
  chip.append(dot, make("span", "", one.name));
  return chip;
}
// What a pull request waits for, in words: the first thing in the way.
function waits(one) {
  if (one.state !== "open" && one.state !== "draft") return null;
  if (one.checks === "failed") return ["circle-x", "is-bad", "w_failed"];
  if (one.conflicts) return ["warn", "is-bad", "w_conflicts"];
  if (one.decision === "changes_requested") return ["edit", "is-warn", "w_changes"];
  if (one.state === "draft") return ["pr-draft", "", "s_draft"];
  if (one.asked) return ["eye", "is-warn", "w_you"];
  if (one.checks === "pending") return ["circle-dashed", "is-warn", "w_pending"];
  if (one.decision === "review_required") return ["eye", "", "w_review"];
  if (one.decision === "approved") return ["circle-check", "is-ok", "w_ready"];
  return one.checks === "passed" ? ["circle-check", "is-ok", "w_passed"] : null;
}

// ------------------------------------------------------------------ a question before
// Says what will happen by its name; the focus starts on "Cancel".
function question({title, text, more = [], yes, danger, run}) {
  const box = make("dialog", "worker-dialog wb-dialog pl-dialog"), head = make("h3", "", title), bar = make("div", "worker-dialog-actions"), said = make("p", "wb-warn");
  const no = button(t("cancel"), "btn ghost", () => box.close()), back = document.activeElement;
  head.id = "pl-dialog-title";
  box.setAttribute("aria-labelledby", head.id);
  said.setAttribute("role", "alert");
  said.hidden = true;
  const go = button(yes, "btn" + (danger ? " danger" : ""), async () => {
    go.disabled = true;
    try { await run(); box.close(); } catch (error) { said.textContent = error.message; said.hidden = false; go.disabled = false; }
  });
  bar.append(no, go);
  box.append(head, ...(text ? [make("p", "", text)] : []), ...more, said, bar);
  box.addEventListener("close", () => { box.remove(); if (back?.isConnected) back.focus(); });
  document.body.append(box);
  box.showModal();
  no.focus();
  return {box, go};
}
function writing(placeholder, value = "", rows = 3) {
  const area = make("textarea", "pl-write");
  area.rows = rows;
  area.maxLength = 65536;
  area.placeholder = placeholder;
  area.setAttribute("aria-label", placeholder);
  area.value = value;
  return area;
}
function choice(name, options, chosen, change) {
  const group = make("div", "pl-choices");
  group.setAttribute("role", "radiogroup");
  for (const [value, text, about, off] of options) {
    const row = make("label", "pl-choice"), input = make("input"), words = make("span");
    Object.assign(input, {type: "radio", name, value, checked: value === chosen, disabled: !!off});
    input.addEventListener("change", () => change(value));
    words.append(make("strong", "", text), ...(about ? [make("small", "", about)] : []));
    row.append(input, words);
    group.append(row);
  }
  return group;
}
function ticked(text, on) {
  const row = make("label", "pl-tick"), input = make("input");
  input.type = "checkbox";
  input.checked = on;
  row.append(input, make("span", "", text));
  return [row, input];
}

// ------------------------------------------------------------------ the view
export function mount(root, {csrf, page = false, folder = () => "", follow = null}) {
  const box = make("div", "pl"), side = make("section", "pl-side"), main = make("section", "pl-one");
  const search = make("input", "pl-search"), status = make("p", "pl-status"), rows = make("ul", "pl-rows"), more = button(t("more"), "btn ghost small pl-more", () => load({more: true}));
  const from = new URLSearchParams(page ? location.search : "");
  const saved = kept(LOOK, {}), look = {state: "open", whose: "all", what: "", repo: "", ...saved, q: "", kind: root.dataset.kind || saved.kind || "pr"};
  for (const key of ["state", "whose", "what", "repo", "q"]) if (from.has(key)) look[key] = from.get(key).slice(0, 200);
  if (!page) look.repo = repoHere();
  let data = null, asked = 0, one = null, tab = "summary", current = "", opened = 0, timer = 0, shown = true, problem = "";
  const words = new Map(), openFiles = new Set();
  side.setAttribute("aria-label", t("list"));
  main.setAttribute("aria-label", t("one"));
  main.tabIndex = -1;
  main.hidden = true;
  box.append(side, main);
  root.replaceChildren(box);
  function repoHere() { const key = folder().replace(/@[0-9a-f]{8}$/, ""); return /^[\w-]+\/[\w.-]+$/.test(key) ? key : ""; }

  // ---------------------------------------------------------------- the list
  const kinds = make("div", "pl-kinds");
  for (const [kind, text] of [["pr", t("nav")], ["issue", t("issues")]]) {
    const node = make(page ? "a" : "button", "pl-kind", text);
    if (page) node.href = kind === "pr" ? "/pulls" : "/issues"; else node.type = "button";
    node.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      if (kind === look.kind) return;
      Object.assign(look, {kind, state: "open", whose: "all", what: "", q: ""});
      search.value = "";
      if (page) document.title = document.title.replace(t(kind === "pr" ? "issues" : "nav"), text);
      filters();
      data = null;
      load();
    });
    node.dataset.kind = kind;
    kinds.append(node);
  }
  const top = make("header", "pl-top"), fresh = iconButton("reload", t("refresh"), () => load({fresh: true})), add = iconButton("plus", t("new_issue"), newIssue);
  top.append(kinds, make("span", "wb-gap"), add, fresh);
  search.type = "search";
  search.placeholder = t("search");
  search.maxLength = 200;
  search.value = look.q;
  search.setAttribute("aria-label", t("search"));
  const field = make("label", "pl-field"), bar = make("div", "pl-filters");
  field.append(icon("search"), search);
  status.setAttribute("role", "status");
  side.append(top, field, bar, status, rows, more);
  let typing = 0;
  search.addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(() => { look.q = search.value.trim(); load(); }, 350); });
  search.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") { event.preventDefault(); rows.querySelector(".pl-row")?.focus(); }
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    clearTimeout(typing);
    const ref = named(search.value) || (look.repo && /^#?\d{1,8}$/.test(search.value.trim()) ? look.repo + "/" + search.value.trim().replace("#", "") : "");
    if (ref) { search.value = look.q = ""; open(ref); } else { look.q = search.value.trim(); load(); }
  });
  let repos = null;
  function select(key, options) {
    const node = make("select", "pl-select" + (look[key] && look[key] !== options[0][0] ? " is-on" : ""));
    node.setAttribute("aria-label", t("f_" + key));
    node.append(...options.map(([value, text]) => new Option(text, value, false, value === look[key])));
    node.addEventListener("change", () => { look[key] = node.value; filters(); bar.querySelector(`[data-key="${key}"]`)?.focus(); load(); });
    node.dataset.key = key;
    return node;
  }
  function filters() {
    const pr = look.kind === "pr", of = keys => keys.map(key => [key, t("st_" + key)]);
    if (!pr) { if (look.state === "merged") look.state = "closed"; if (look.whose === "review") look.whose = "all"; look.what = ""; }
    else if (look.whose === "assigned") look.whose = "all";
    const known = [...new Set([...(look.repo ? [look.repo] : []), ...(repos || []).map(r => r.repo)])];
    const which = select("repo", [["", t("all_repos")], ...known.map(repo => [repo, repo])]);
    bar.replaceChildren(select("state", of(pr ? ["open", "merged", "closed", "all"] : ["open", "closed", "all"])),
      select("whose", (pr ? ["all", "mine", "review"] : ["all", "mine", "assigned"]).map(key => [key, t("wh_" + key)])),
      ...(pr ? [select("what", ["", "failing", "changes", "approved", "draft"].map(key => [key, t("wt_" + (key || "all"))]))] : []), which);
    kinds.querySelectorAll(".pl-kind").forEach(node => node.dataset.kind === look.kind ? node.setAttribute("aria-current", "page") : node.removeAttribute("aria-current"));
    add.hidden = pr;
    if (page) {
      keep(LOOK, {kind: look.kind, state: look.state, whose: look.whose, what: look.what, repo: look.repo});
      address(false);
    }
  }
  async function someRepos() {
    if (repos) return repos;
    repos = [];
    try { repos = (await call("repos")).repos; if (!bar.contains(document.activeElement)) filters(); }
    catch (error) { repos = null; console.warn("The repositories could not be listed:", error.message); }
    return repos || [];
  }
  function address(push) {
    if (!page) return;
    const query = new URLSearchParams();
    for (const [key, usual] of [["state", "open"], ["whose", "all"], ["what", ""], ["repo", ""], ["q", ""]]) if (look[key] !== usual) query.set(key, look[key]);
    if (current) query.set("open", current);
    const to = (look.kind === "pr" ? "/pulls" : "/issues") + (query.size ? "?" + query : "");
    if (to !== location.pathname + location.search) history[push ? "pushState" : "replaceState"]({open: current}, "", to);
  }

  async function load({more: further = false, fresh: now = false, quiet = false} = {}) {
    const mine = ++asked;
    if (page && !quiet) address(false);
    if (!quiet) side.setAttribute("aria-busy", "true");
    if (!data && !quiet) { status.textContent = ""; rows.replaceChildren(...Array.from({length: 6}, () => make("li", "pl-ghost"))); more.hidden = true; }
    try {
      const got = await call("list?" + new URLSearchParams({kind: look.kind, state: look.state, whose: look.whose, what: look.what, repo: look.repo, q: look.q,
        after: further ? data.next : "", fresh: now}));
      if (mine !== asked) return;
      data = further ? {...got, items: [...data.items, ...got.items.filter(row => data.items.every(was => refOf(was) !== refOf(row)))]} : got;
      problem = "";
      draw();
    } catch (error) {
      if (mine !== asked) return;
      problem = error.message;
      if (quiet && data) return;                   // the list stays; the next look says more
      data = null;
      status.textContent = "";
      const item = make("li");
      item.append(failure(error.message, () => load({fresh: true})));
      rows.replaceChildren(item);
      more.hidden = true;
    } finally { if (mine === asked) side.removeAttribute("aria-busy"); }
  }
  function draw() {
    const at = rows.contains(document.activeElement) ? document.activeElement.dataset.ref : "";
    status.textContent = many(look.kind === "pr" ? "count_pr" : "count_issue", data.total) + (data.old ? " · " + t("old") : "");
    rows.replaceChildren(...data.items.map(rowOf));
    if (!data.items.length) {
      const none = make("li", "pl-none");
      none.append(icon(look.kind === "pr" ? "pr" : "issue"), make("p", "", t(look.q || look.whose !== "all" || look.what || look.repo || look.state !== "open" ? "none_filter" : look.kind === "pr" ? "none_pr" : "none_issue")));
      rows.append(none);
    }
    more.hidden = !data.next;
    window.HuoAgo.paint();
    if (at) rows.querySelector(`[data-ref="${CSS.escape(at)}"]`)?.focus({preventScroll: true});
  }
  function rowOf(item) {
    const node = make("li"), link = make("a", "pl-row"), first = make("span", "pl-line"), second = make("span", "pl-line is-second"), state = item.kind === "pr" && waits(item);
    link.href = (item.kind === "pr" ? "/pulls" : "/issues") + "?open=" + refOf(item);
    link.dataset.ref = refOf(item);
    if (current === refOf(item)) link.setAttribute("aria-current", "true");
    const mark = glyph(item);
    first.append(make("span", "pl-title", item.title), make("span", "pl-number", "#" + item.number));
    if (item.private) { const lock = icon("lock", "pl-lock"); first.append(lock); }
    if (item.kind === "pr") first.append(stats(item.ins, item.del));
    else if (item.talk) { const said = make("span", "pl-talk", item.talk); said.prepend(icon("chat")); first.append(said); }
    second.append(make("span", "pl-who", item.who));
    if (!look.repo) second.append(make("span", "pl-repo", item.repo));
    second.append(...item.labels.slice(0, 2).map(label), ...(item.labels.length > 2 ? [make("span", "", "+" + (item.labels.length - 2))] : []), make("span", "wb-gap"));
    if (state) { const said = make("span", "pl-waits " + state[1], t(state[2])); said.prepend(icon(state[0])); second.append(said); }
    second.append(when(item.updated));
    const text = make("span", "pl-lines");
    text.append(make("span", "sr-only", t("s_" + item.state) + ": "), first, second);
    link.append(mark, text);
    link.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
      event.preventDefault();
      open(refOf(item));
    });
    node.append(link);
    return node;
  }
  rows.addEventListener("keydown", event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (!step) return;
    event.preventDefault();
    const all = [...rows.querySelectorAll(".pl-row")];
    (all[all.indexOf(document.activeElement) + step] || (step < 0 ? search : null))?.focus();
  });

  async function newIssue() {
    const known = (await someRepos()).filter(r => r.issues).map(r => r.repo), which = make("select"), title = make("input"), text = writing(t("issue_text"), "", 6);
    if (!known.length) { tell(t("no_repos"), "bad"); return; }
    which.append(...known.map(repo => new Option(repo, repo, false, repo === look.repo)));
    which.setAttribute("aria-label", t("f_repo"));
    title.type = "text";
    title.maxLength = 256;
    title.placeholder = t("issue_title");
    title.setAttribute("aria-label", t("issue_title"));
    const asks = question({title: t("new_issue"), more: [which, title, text], yes: t("issue_make"), run: async () => {
      const made = await call(which.value + "/issues", {title: title.value, text: text.value}, csrf);
      tell(t("issue_made", {n: made.number}));
      load({fresh: true, quiet: true});
      open(made.repo + "/" + made.number);
    }});
    const ready = () => { asks.go.disabled = !title.value.trim(); };
    title.addEventListener("input", ready);
    ready();
    title.focus();
  }

  // ---------------------------------------------------------------- one of them
  function open(ref, {push = true} = {}) {
    ref = named(ref);
    if (!ref) return;
    current = ref;
    one = null;
    tab = "summary";
    openFiles.clear();
    files = null;
    box.classList.add("has-one");
    main.hidden = false;
    address(push);
    if (push) opened++;
    mark();
    main.replaceChildren(...headGhost(ref));
    main.scrollTop = 0;
    if (page && getComputedStyle(side).display === "none") scrollTo(0, 0);
    main.focus({preventScroll: true});
    read();
  }
  function shut({pop = false} = {}) {
    if (!current) return;
    if (page && !pop && opened > 0) { history.back(); return; }
    const was = current;
    current = "";
    one = null;
    box.classList.remove("has-one");
    main.hidden = true;
    main.replaceChildren();
    clearTimeout(timer);
    if (!pop) address(false);
    mark();
    rows.querySelector(`[data-ref="${CSS.escape(was)}"]`)?.focus();
  }
  function mark() {
    rows.querySelectorAll(".pl-row").forEach(row => row.dataset.ref === current ? row.setAttribute("aria-current", "true") : row.removeAttribute("aria-current"));
  }
  if (page) window.addEventListener("popstate", () => {
    const ref = named(new URLSearchParams(location.search).get("open") || "");
    opened = Math.max(0, opened - 1);
    if (ref && ref !== current) open(ref, {push: false}); else if (!ref) shut({pop: true});
  });
  const backButton = () => { const node = iconButton("left", t("back"), () => shut()); node.classList.add("pl-back"); return node; };
  function headGhost(ref) {
    const head = make("header", "pl-head"), line = make("div", "pl-crumbs"), {repo, number} = parts(ref);
    line.append(backButton(), make("span", "", repo + " #" + number));
    head.append(make("div", "pl-ghost"), make("div", "pl-ghost"));
    return [line, head];
  }
  const at = () => { const {repo, number} = parts(current); return repo + "/" + number; };
  async function read({fresh: now = false, quiet = false} = {}) {
    const ref = current;
    clearTimeout(timer);
    try {
      const got = await call(at() + (now ? "?fresh=true" : ""));
      if (ref === current) took(got, quiet);
    } catch (error) {
      if (ref !== current || quiet && one) return;
      const line = make("div", "pl-crumbs");
      line.append(backButton());
      main.replaceChildren(line, failure(error.message, () => read({fresh: true})));
    } finally { if (is(ref)) again(); }
  }
  const is = ref => ref.toLowerCase() === current.toLowerCase();      // git writes his repositories in small letters
  const same = (a, b) => JSON.stringify({...a, old: 0}) === JSON.stringify({...b, old: 0});
  const busyWriting = () => [...main.querySelectorAll("textarea, input[type=text]")].some(node => node.value.trim() && node !== main.querySelector(".pl-say textarea")) || document.activeElement?.closest?.(".pl-one textarea");
  function took(got, quiet) {
    if (one && same(got, one)) return;
    const first = !one;
    if (quiet && busyWriting()) {                  // never under what he is writing: he asks for it
      if (!main.querySelector(".pl-news")) {
        const news = make("p", "pl-news", t("news"));
        news.setAttribute("role", "status");
        news.append(button(t("news_show"), "btn ghost small", () => { one = got; paint(); }));
        main.querySelector(".pl-head").after(news);
      }
      return;
    }
    if (one && got.sha !== one.sha) files = null;
    one = got;
    if (current !== refOf(got)) { current = refOf(got); address(false); mark(); }
    paint(first);
    if (!first) load({quiet: true});
  }
  function again() {
    clearTimeout(timer);
    if (!current || !shown) return;
    const soon = one && (one.merge?.why === "unknown" && ["open"].includes(one.state) ? 4000 : one.checks?.state === "pending" ? SOON : EVERY);
    timer = setTimeout(() => { if (!document.hidden) read({quiet: true}); else again(); }, soon || EVERY);
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !shown || !root.isConnected) return;
    load({quiet: true});
    if (current) read({quiet: true});
  });

  async function act(action, body, done) {
    const ref = current, got = await call(at() + "/do/" + action, body || {}, csrf);
    if (done) tell(typeof done === "function" ? done(got.said) : done);
    if (ref === current && got.one) { one = got.one; paint(); again(); }
    load({quiet: true});
    return got.said;
  }
  const press = (action, body, done) => act(action, body, done).catch(error => tell(error.message, "bad"));

  function paint(first = false) {
    const top = main.scrollTop, focus = main.contains(document.activeElement) ? document.activeElement.dataset.keep : "";
    main.replaceChildren(...headOf(), tabsOf(), bodyOf());
    main.scrollTop = first ? 0 : top;
    window.HuoAgo.paint();
    if (focus) main.querySelector(`[data-keep="${CSS.escape(focus)}"]`)?.focus({preventScroll: true});
  }
  function headOf() {
    const head = make("header", "pl-head"), line = make("div", "pl-crumbs"), out = make("a", "pl-out"), pr = one.kind === "pr";
    out.href = one.url;
    out.target = "_blank";
    out.rel = "noopener noreferrer";
    out.title = t("on_github");
    out.append(make("span", "pl-out-repo", one.repo), make("span", "pl-number", "#" + one.number), icon("up-right"));
    line.append(backButton(), out);
    if (one.private) line.append(icon("lock", "pl-lock"));
    line.append(make("span", "wb-gap"));
    const work = menuButton(t("work"), "btn ghost small", "chat", works);
    work.dataset.keep = "work";
    line.append(work);
    if (pr && one.state === "open") {
      const go = button(t("merge"), "btn small", merge, "pr-merged");
      go.dataset.keep = "merge";
      go.disabled = !one.merge.can;
      if (!one.merge.can) go.title = t("mg_" + one.merge.why, {base: one.base});
      line.append(go);
    } else if (pr && one.can.ready) { const go = button(t("ready"), "btn small", () => press("ready", {}, t("ready_done"))); go.dataset.keep = "ready"; line.append(go); }
    const rest = iconButton("more", t("actions"), () => window.HuoMenu.open(rest, t("actions"), actions()));
    rest.setAttribute("aria-haspopup", "menu");
    rest.dataset.keep = "more";
    line.append(rest);
    const title = make("h2", "", one.title), about = make("p", "pl-about"), state = make("span", "pl-state is-" + one.state, t("s_" + one.state));
    state.prepend(glyph(one));
    about.append(state, make("span", "", one.who), when(one.updated));
    if (one.task) { const link = make("a", "", t("its_task")); link.href = "/tasks/" + encodeURIComponent(one.task.id); link.title = one.task.title; about.append(link); }
    if (one.old) about.append(make("span", "", t("old")));
    head.append(title, about);
    if (pr) {
      const branches = make("p", "pl-branches"), from = mono((one.fork ? one.fork.split("/")[0] + ":" : "") + one.head);
      branches.append(mono(one.base), make("span", "", "←"), from, iconButton("copy", t("copy_branch"), () => window.BatonNotify.copyAndTell(one.head)), make("span", "wb-gap"),
        make("span", "", many("files", one.files)), stats(one.ins, one.del));
      head.append(branches);
    }
    return [line, head];
  }
  function tabsOf() {
    const nav = make("div", "wk-tabs pl-tabs");
    nav.setAttribute("role", "tablist");
    if (one.kind !== "pr") { nav.hidden = true; return nav; }
    for (const [id, text] of [["summary", t("tab_summary")], ["commits", t("tab_commits") + " " + (one.commits.length + one.commits_more)], ["code", t("tab_code") + " " + one.files]]) {
      const node = button(text, "wk-tab", () => { tab = id; paint(); });
      node.setAttribute("role", "tab");
      node.setAttribute("aria-selected", String(tab === id));
      node.dataset.keep = "tab-" + id;
      nav.append(node);
    }
    return nav;
  }
  const bodyOf = () => tab === "code" ? code() : tab === "commits" ? commits() : summary();

  function works() {
    const chat = extra => "/chat?" + new URLSearchParams({about: one.repo + "#" + one.number, ...extra}), go = to => () => { location.href = to; };
    const local = one.folder ? null : t("no_folder");
    const refused = run => local ? () => tell(local, "bad") : run;
    return [{text: t("work_chat"), icon: "chat", run: refused(go(chat({folder: one.folder})))},
      {text: t("work_task"), icon: "tasks", run: refused(go("/tasks/new?" + new URLSearchParams(one.kind === "pr" ? {repo: one.folder, pr: one.number} : {repo: one.folder, issue: one.number})))},
      ...(one.kind === "pr" ? [{text: t("work_copy"), icon: "foldergit", run: refused(copy)}] : []), ...(follow?.works(one) || [])];
  }
  // HX-67: a chat in a copy of the repository on its branch. The code of a fork is somebody else's: he is told first.
  function copy() {
    const make = async () => {
      const busy = tell(t("copy_making"), "info", {ms: 600000});      // a large repository takes minutes
      try {
        const made = await call("/api/workbench/copies/pull", {repo: one.repo, number: one.number}, csrf);
        location.href = "/chat?" + new URLSearchParams({about: one.repo + "#" + one.number, folder: made.key});
      } finally { busy.close(); }
    };
    if (one.fork) question({title: t("copy_title", {n: one.number}), text: t("copy_text", {fork: one.fork}), yes: t("copy_yes"), run: make});
    else make().catch(error => tell(error.message, "bad"));
  }
  function actions() {
    const can = one.can, out = [{text: t("copy_link"), icon: "link", run: () => window.BatonNotify.copyAndTell(one.url)}];
    if (can.edit) out.unshift({text: t("edit"), icon: "edit", run: edit});
    if (can.ready && one.state !== "draft") out.push({text: t("ready"), icon: "pr", run: () => press("ready", {}, t("ready_done"))});
    if (can.draft) out.push({text: t("to_draft"), icon: "pr-draft", run: () => press("draft", {}, t("draft_done"))});
    if (can.update) out.push({text: t("update", {base: one.base}), icon: "pull", run: () => press("update", {sha: one.sha}, t("update_done"))});
    if (can.reopen && one.state !== "open" && one.state !== "draft" && one.state !== "merged") out.push({text: t("reopen"), icon: "undo", run: () => press("reopen", {}, t("reopen_done"))});
    if (can.close && (one.state === "open" || one.state === "draft")) out.push(null, {text: t(one.kind === "pr" ? "close_pr" : "close_issue"), icon: one.kind === "pr" ? "pr-closed" : "circle-check", danger: one.kind === "pr", run: () => close()});
    if (can.drop) out.push(null, {text: t("drop", {branch: one.head}), icon: "trash", danger: true, run: drop});
    return out;
  }
  function close(text = "") {
    const pr = one.kind === "pr";
    let dropped = false;
    question({title: t(pr ? "close_pr_title" : "close_issue_title", {n: one.number}), text: t(pr ? "close_pr_text" : "close_issue_text", {title: one.title}),
      more: pr ? [] : [choice("pl-why", [["done", t("why_done")], ["dropped", t("why_dropped")]], "done", value => { dropped = value === "dropped"; })],
      yes: t(pr ? "close_pr" : "close_issue"), danger: pr, run: async () => { await act("close", {text, dropped}, t(pr ? "close_pr_done" : "close_issue_done")); words.delete(current); }});
  }
  function drop() {
    question({title: t("drop_title"), text: t("drop_text", {branch: one.head, repo: one.repo}), yes: t("drop_yes"), danger: true, run: () => act("drop", {}, t("drop_done"))});
  }
  function merge() {
    let how = one.merge.method;
    const failed = one.checks.items.filter(c => c.state === "failed").length, running = one.checks.items.filter(c => c.state === "pending").length;
    const more = [choice("pl-how", one.merge.methods.map(m => [m, t("how_" + m), t("how_" + m + "_about")]), how, value => { how = value; asks.go.textContent = t("yes_" + how); })];
    const [row, tick] = ticked(t("merge_drop", {branch: one.head}), false);
    if (one.merge.drops) more.push(make("p", "muted small", t("merge_drops", {branch: one.head})));
    else if (one.can.drops) more.push(row);
    if (failed || running) more.push(make("p", "wb-warn", (failed ? many("merge_failed", failed) : many("merge_running", running)) + " " + t("merge_anyway", {base: one.base})));
    const asks = question({title: t("merge_title", {n: one.number}), text: t("merge_text", {title: one.title, head: one.head, base: one.base}), more, yes: t("yes_" + how),
      run: () => act("merge", {sha: one.sha, method: how, drop: tick.checked}, said => t(said.dropped ? "merge_done_dropped" : said.kept ? "merge_done_kept" : "merge_done"))});
  }
  function edit() {
    const title = make("input"), text = writing(t("description"), one.source.body, 10), {mark} = one.source;
    title.type = "text";
    title.maxLength = 256;
    title.value = one.source.title;
    title.setAttribute("aria-label", t("issue_title"));
    question({title: t("edit"), more: [title, text], yes: t("save"), run: () => act("edit", {title: title.value, body: text.value, mark}, t("saved"))}).box.classList.add("is-wide");
    title.focus();
  }

  // ---------------------------------------------------------------- summary
  function summary() {
    const body = make("div", "pl-body");
    if (one.kind === "pr") body.append(gate());
    const text = make("section", "pl-text");
    text.append(one.text ? tickable(prose(one.text)) : make("p", "muted", t("no_text")));
    if (one.can.edit) { const pen = iconButton("edit", t("edit"), edit); pen.classList.add("pl-pen"); text.append(pen); }
    body.append(text);
    const facts = make("dl", "pl-facts"), fact = (name, ...nodes) => { const row = make("div"), dd = make("dd"); dd.append(...nodes); row.append(make("dt", "", name), dd); facts.append(row); };
    if (one.labels.length) fact(t("labels"), ...one.labels.map(label));
    if (one.reviewers?.length) fact(t("reviewers"), ...one.reviewers.map(who => { const chip = make("span", "pl-label"); chip.append(icon({approved: "circle-check", changes_requested: "circle-x", asked: "clock"}[who.state] || "chat", {approved: "is-ok", changes_requested: "is-bad"}[who.state]), make("span", "", who.who)); chip.title = t("rv_" + who.state); return chip; }));
    if (one.assigned.length) fact(t("assigned"), ...one.assigned.map(who => make("span", "pl-label", who)));
    if (one.pulls?.length) fact(t("nav"), ...one.pulls.map(pr => { const link = button("#" + pr.number + " " + pr.title, "pl-link", () => open(pr.repo + "/" + pr.number)); link.prepend(icon(STATE[pr.state] || "pr", "is-" + pr.state)); return link; }));
    if (facts.childElementCount) body.append(facts);
    body.append(talk());
    return body;
  }
  // HX-89: the boxes of a description are ticked where they are read. The server says how each is, when they
  // are the same here and on GitHub; when what is drawn does not agree, they stay as drawings.
  function tickable(body) {
    const lines = [...body.querySelectorAll("li.md-check")];
    if (!lines.length || lines.length !== one.boxes.length) return body;
    let busy = false;                       // not `disabled`: that would take the focus from the box he pressed
    lines.forEach((line, n) => {
      const mark = line.querySelector(".icon"), on = one.boxes[n], node = make("button", "pl-box");
      node.type = "button";
      node.dataset.keep = "box-" + n;
      node.setAttribute("role", "checkbox");
      node.setAttribute("aria-checked", String(on));
      node.setAttribute("aria-label", line.firstChild === mark ? [...line.childNodes].filter(part => part !== mark && !/^[UO]L$/.test(part.nodeName)).map(part => part.textContent).join("").trim() : line.textContent.trim());
      mark.replaceWith(node);
      node.append(mark);
      node.addEventListener("click", async () => {
        if (busy) return;
        busy = true;
        node.replaceChildren(icon(on ? "box" : "box-on"));
        try { await act("tick", {n, on: !on, mark: one.source.mark}); }
        catch (error) { tell(error.message, "bad"); read({fresh: true}); paint(); }
      });
    });
    return body;
  }
  // The workflows of a fork: somebody else's code, on GitHub's computers. He is told so first.
  function approve() {
    question({title: t("approve_title", {n: one.number}), text: t("approve_text", {fork: one.fork}), yes: t("approve_yes"),
      run: () => act("approve", {sha: one.sha}, said => said.runs ? many("approve_done", said.runs) : t("approve_none"))});
  }
  function gate() {
    const box = make("section", "pl-gate"), checks = one.checks, count = state => checks.items.filter(c => c.state === state).length;
    box.setAttribute("aria-label", t("gate"));
    const line = (name, cls, text, ...rest) => { const row = make("div", "pl-gate-row"), words = make("span", "pl-gate-text", text); row.append(icon(name, cls), words, ...rest); box.append(row); return row; };
    if (one.state === "merged") { line("pr-merged", "is-merged", t("was_merged", {who: one.merged_by || one.who, base: one.base}), when(one.merged), ...(one.can.drop ? [button(t("drop_yes"), "btn ghost small", drop)] : [])); return box; }
    if (one.state === "closed") { line("pr-closed", "is-closed", t("was_closed"), when(one.closed)); return box; }
    if (checks.items.length || checks.state !== "none") {
      const said = [["failed", "is-bad"], ["waits", "is-warn"], ["pending", "is-warn"], ["passed", "is-ok"], ["skipped", ""]].filter(([state]) => count(state)).map(([state]) => many("c_" + state, count(state)));
      const fold = make("details", "pl-checks"), head = make("summary"), list = make("ul"), worst = count("failed") ? "failed" : checks.state === "none" && count("passed") ? "passed" : checks.state;
      head.append(icon(CHECK[worst], {failed: "is-bad", pending: "is-warn", passed: "is-ok"}[worst]), make("span", "pl-gate-text", said.join(", ") || t("w_" + (worst === "none" ? "passed" : worst))));
      list.append(...checks.items.map(check));
      if (checks.more) list.append(make("li", "muted small", t("rest_github", {n: checks.more})));
      fold.open = checksOpen ?? count("failed") > 0;
      fold.addEventListener("toggle", () => { checksOpen = fold.open; });
      fold.append(head, list);
      if (count("failed")) {
        const row = make("div", "pl-row-buttons");
        const logs = button(t("logs"), "btn ghost small", () => readLogs(logs, row), "terminal");
        row.append(logs, button(t("rerun"), "btn ghost small", () => press("rerun", {sha: one.sha}, said => said.runs ? many("rerun_done", said.runs) : t("rerun_none")), "reload"));
        fold.append(row);
      }
      box.append(fold);
    } else line("circle-slash", "", t("no_checks"));
    const verdict = {approved: ["circle-check", "is-ok"], changes_requested: ["circle-x", "is-bad"], review_required: ["eye", "is-warn"]}[one.decision];
    if (verdict && !["changes", "review"].includes(one.merge.why)) line(verdict[0], verdict[1], t("d_" + one.decision));
    if (one.fork) line("warn", "is-warn", t("from_fork", {repo: one.fork}));
    if (one.can.approve) line("circle-dashed", "is-warn", t("fork_waits", {names: one.waiting.join(", ")}), button(t("approve"), "btn ghost small", approve));
    if (one.merge.can) line("circle-check", "is-ok", t("can_merge", {base: one.base}));
    else {
      const why = one.merge.why, row = line(why === "unknown" ? "circle-dashed" : why === "draft" ? "pr-draft" : "warn", why === "conflicts" ? "is-bad" : why === "unknown" || why === "draft" ? "" : "is-warn", t("mg_" + why, {base: one.base}));
      if (why === "behind" && one.can.update) row.append(button(t("update_short"), "btn ghost small", () => press("update", {sha: one.sha}, t("update_done"))));
      if (why === "draft" && one.can.ready) row.append(button(t("ready"), "btn ghost small", () => press("ready", {}, t("ready_done"))));
    }
    return box;
  }
  let checksOpen = null, files = null, readFiles = null, codeCards = new Map();
  // The tree of its files and the search in their lines (HX-89), kept while the page is drawn again.
  const reads = readingOf(() => codeCards, {read: path => lines(path), root: () => main, scroller: () => main.querySelector(".wb-read") || main});
  main.addEventListener("keydown", event => { if (tab === "code") reads.keys(event); });
  function check(item) {
    const node = make("li"), took = item.from && item.to ? Math.max(0, Math.round((new Date(item.to) - new Date(item.from)) / 1000)) : 0, name = make("span", "pl-check-name", item.name);
    if (item.group) name.prepend(make("span", "muted", item.group + " / "));
    node.append(icon(CHECK[item.state], {failed: "is-bad", pending: "is-warn", waits: "is-warn", passed: "is-ok"}[item.state]), make("span", "sr-only", t("k_" + item.state)), name);
    if (item.required) node.append(make("span", "pl-tag", t("required")));
    if (took) node.append(make("span", "muted pl-took", took < 60 ? took + " s" : Math.floor(took / 60) + " min " + (took % 60 ? took % 60 + " s" : "")));
    if (item.url) { const link = make("a", "", t("log")); link.href = item.url; link.target = "_blank"; link.rel = "noopener noreferrer"; link.setAttribute("aria-label", t("log_of", {name: item.name})); node.append(link); }
    return node;
  }
  async function readLogs(from, row) {
    from.disabled = true;
    try {
      const {logs} = await call(at() + "/logs?" + new URLSearchParams({sha: one.sha}));
      const box = make("div", "pl-logs");
      for (const log of logs) { const pre = make("pre", "", log.tail || t("log_none")); pre.tabIndex = 0; pre.setAttribute("aria-label", log.job); box.append(make("p", "small", log.job), pre); }
      if (!logs.length) box.append(make("p", "muted small", t("log_none")));
      row.after(box);
      box.querySelectorAll("pre").forEach(pre => { pre.scrollTop = pre.scrollHeight; });
      from.remove();
    } catch (error) { from.disabled = false; tell(error.message, "bad"); }
  }

  function talk() {
    const box = make("section", "pl-talks");
    box.append(make("h3", "", t("talk")));
    if (one.talk_more) box.append(make("p", "muted small", t("rest_github", {n: one.talk_more})));
    const placed = new Set();
    for (const item of one.talk) {
      const node = make("article", "pl-said"), head = make("p", "pl-said-head");
      head.append(make("strong", "", item.who));
      if (item.bot) head.append(make("span", "pl-tag", "bot"));
      if (item.verdict && item.verdict !== "commented") { const said = make("span", "pl-waits " + ({approved: "is-ok", changes_requested: "is-bad"}[item.verdict] || ""), t("v_" + item.verdict)); said.prepend(icon({approved: "circle-check", changes_requested: "circle-x"}[item.verdict] || "circle-slash")); head.append(said); }
      head.append(when(item.at));
      if (item.edited) head.append(make("span", "muted", t("edited")));
      if (item.url) { const link = make("a", "pl-out"); link.href = item.url; link.target = "_blank"; link.rel = "noopener noreferrer"; link.setAttribute("aria-label", t("on_github")); link.append(icon("up-right")); head.append(link); }
      node.append(head);
      if (item.text) node.append(prose(item.text));
      if (item.kind === "review") for (const thread of one.threads) if (thread.review === item.id) { placed.add(thread.id); node.append(threadOf(thread, true)); }
      box.append(node);
    }
    for (const thread of one.threads || []) if (!placed.has(thread.id)) box.append(threadOf(thread, true));
    if (one.threads_more) box.append(make("p", "muted small", t("rest_github", {n: one.threads_more})));
    if (!one.talk.length && !one.threads?.length) box.append(make("p", "muted small", t("no_talk")));
    if (one.can.comment) box.append(say());
    return box;
  }
  function say() {
    const form = make("form", "pl-say"), area = writing(t("comment_ph"), words.get(current) || ""), bar = make("div", "pl-row-buttons"), send = make("button", "btn small", t("comment"));
    const ref = current, open_ = one.state === "open" || one.state === "draft";
    area.dataset.keep = "say";
    const shut = open_ && one.can.close ? button(t("close_with"), "btn ghost small", () => close(area.value.trim())) : null;
    const sync = () => { words.set(ref, area.value); send.disabled = !area.value.trim(); if (shut) shut.hidden = !area.value.trim(); };
    area.addEventListener("input", sync);
    area.addEventListener("keydown", event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !send.disabled) { event.preventDefault(); form.requestSubmit(); } });
    bar.append(...(shut ? [shut] : []), send);
    form.append(area, bar);
    form.addEventListener("submit", event => {
      event.preventDefault();
      send.disabled = true;
      const text = area.value;
      words.delete(ref);
      act("comment", {text}, t("comment_done")).catch(error => { words.set(ref, text); sync(); tell(error.message, "bad"); });
    });
    sync();
    return form;
  }
  // A conversation on a line: with the lines it speaks of, or under them in the code.
  function threadOf(thread, lines) {
    const node = make("details", "pl-thread" + (thread.resolved ? " is-resolved" : "")), head = make("summary"), box = make("div", "pl-thread-body");
    node.open = !thread.resolved;
    head.append(icon(thread.resolved ? "circle-check" : "chat"), make("span", "pl-thread-where", lines ? thread.path + (thread.line ? ":" + (thread.start ? thread.start + "-" : "") + thread.line : "") : t("talk")));
    if (thread.resolved) head.append(make("span", "pl-tag", t("resolved")));
    if (thread.outdated) head.append(make("span", "pl-tag", t("outdated")));
    if (lines && thread.rows.length) {
      const code = make("div", "wb-code pl-piece");
      code.append(...thread.rows.filter(row => row[0] !== "@").map(([kind, old, now, text]) => { const row = make("div", "wb-row " + ({"+": "is-add", "-": "is-del"}[kind] || "")); row.append(make("span", "wb-n", now ?? old), make("span", "wb-mark", kind), make("span", "wb-text", text)); return row; }));
      box.append(code);
    }
    for (const item of thread.said) {
      const said = make("div", "pl-said"), who = make("p", "pl-said-head");
      who.append(make("strong", "", item.who), when(item.at));
      said.append(who, prose(item.text));
      box.append(said);
    }
    if (thread.more) box.append(make("p", "muted small", t("rest_github", {n: thread.more})));
    const bar = make("div", "pl-row-buttons");
    if (thread.reply) bar.append(button(t("reply"), "btn ghost small", event => {
      const area = writing(t("reply")), go = button(t("reply"), "btn small", () => { if (area.value.trim()) { go.disabled = true; press("reply", {thread: thread.id, text: area.value}, t("reply_done")).finally(() => { go.disabled = false; }); } });
      event.target.closest(".pl-row-buttons").replaceChildren(area, button(t("cancel"), "btn ghost small", () => paint()), go);
      area.focus();
    }));
    if (thread.resolve) bar.append(button(t(thread.resolved ? "unresolve" : "resolve"), "btn ghost small", () => press("resolve", {thread: thread.id, on: !thread.resolved}, t(thread.resolved ? "unresolve_done" : "resolve_done"))));
    if (bar.childElementCount) box.append(bar);
    node.append(head, box);
    return node;
  }

  function commits() {
    const body = make("div", "pl-body"), list = make("ol", "pl-commits");
    list.append(...one.commits.map(item => {
      const node = make("li"), link = make("a", "", item.title), about = make("span", "muted");
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      about.append(item.who + " · ", mono(item.sha.slice(0, 7)), " · ", when(item.at));
      node.append(icon(item.checks === "none" ? "commit" : CHECK[item.checks], {passed: "is-ok", failed: "is-bad", pending: "is-warn"}[item.checks]), link, about);
      return node;
    }));
    body.append(list);
    if (one.commits_more) body.append(make("p", "muted small", t("rest_github", {n: one.commits_more})));
    return body;
  }

  // ---------------------------------------------------------------- code
  // Comments on lines wait here, in this browser, until he sends the review.
  const notesOf = () => { const all = kept(NOTES + current, null); return all && Array.isArray(all.notes) ? all : {sha: one.sha, notes: []}; };
  const keepNotes = notes => keep(NOTES + current, notes.length ? {sha: one.sha, notes} : null);
  const seenOf = () => { const all = kept(SEEN + current, {}); return all.sha === one.sha && Array.isArray(all.files) ? new Set(all.files) : new Set(); };
  function code() {
    const body = make("div", "pl-body pl-code"), bar = make("div", "pl-code-bar"), list = make("div"), said = make("span", "muted small"), notes = notesOf(), seen = seenOf(), cards = codeCards = new Map();
    const both = make("div", "wb-read is-flow"), beside = make("div", "wb-beside");
    const review = button(t("review") + (notes.notes.length ? " " + notes.notes.length : ""), "btn small", finish, "eye");
    review.dataset.keep = "review";
    bar.append(said, make("span", "wb-gap"), ...reads.buttons, ...(one.can.comment && one.state !== "merged" ? [review] : []));
    body.append(bar, reads.bar);
    if (notes.notes.length && notes.sha !== one.sha) {
      const old = make("p", "pl-news", many("notes_old", notes.notes.length));
      old.append(button(t("notes_keep"), "btn ghost small", () => { keepNotes(notes.notes); paint(); }), button(t("notes_drop"), "btn ghost small", () => { keepNotes([]); paint(); }));
      body.append(old);
    }
    beside.append(reads.tree, list);
    both.append(beside);
    body.append(both);
    const counted = () => { said.textContent = files ? t("seen_count", {n: seen.size, m: files.files.length}) : ""; };
    function drawFiles() {
      counted();
      list.replaceChildren(...files.files.map(file => {
        const card = fileCard(file, {open: openFiles, read: path => lines(path), drawn: (box, path) => { under(box, path); reads.drawn(); }, keep: held => cards.set(file.path, held)}), held = cards.get(file.path);
        const eye = make("button", "pl-seen", t("seen"));
        eye.type = "button";
        eye.prepend(icon("check"));
        const show = () => { const on = seen.has(file.path); eye.setAttribute("aria-pressed", String(on)); card.classList.toggle("is-seen", on); };
        eye.addEventListener("click", () => {
          if (seen.has(file.path)) seen.delete(file.path); else { seen.add(file.path); openFiles.delete(file.path); held.set(false); if (card.getBoundingClientRect().top < 0) card.scrollIntoView({block: "start"}); }
          keep(SEEN + current, {sha: one.sha, files: [...seen]});
          show();
          counted();
        });
        const talks = one.threads.filter(thread => thread.path === file.path && !thread.resolved).length + notes.notes.filter(note => note.path === file.path).length;
        if (talks) { const n = make("span", "pl-talk", talks); n.prepend(icon("chat")); n.title = many("file_talk", talks); held.head.append(n); }
        held.head.append(eye);
        show();
        return card;
      }));
      if (files.more) list.append(make("p", "wb-note", t("files_more")));
      if (!files.files.length) list.append(make("p", "wb-note", t("files_none")));
      reads.files(files.files, files !== readFiles);
      readFiles = files;
    }
    if (files) drawFiles();
    else {
      const ref = current, {sha} = one;
      list.append(make("p", "wb-note", "…"));
      call(at() + "/files?" + new URLSearchParams({sha})).then(got => {
        if (ref !== current || sha !== one?.sha) return;
        files = got;
        const few = got.files.reduce((n, f) => n + f.ins + f.del, 0) < 400;      // a short change is read as it opens
        if (few) got.files.slice(0, 8).forEach(f => { if (!seen.has(f.path)) openFiles.add(f.path); });
        if (list.isConnected) drawFiles();
      }).catch(error => { if (list.isConnected) list.replaceChildren(failure(error.message, () => paint())); });
    }
    return body;
  }
  async function lines(path) {
    const got = await call(at() + "/patch?" + new URLSearchParams({sha: files.sha, path}));
    return got.why ? {...got, cut: false, note: t("why_" + got.why)} : got;
  }
  // The conversations and his own notes under their lines, and where a new comment goes.
  function under(box, path) {
    const place = (side, line) => [...box.querySelectorAll("button.wb-n")].find(node => node._line.side === side && node._line.line === line)?.closest(".wb-row");
    for (const thread of one.threads) if (thread.path === path && thread.line && !thread.outdated) place(thread.side, thread.line)?.after(threadOf(thread, false));
    const notes = notesOf();
    if (notes.sha === one.sha) for (const [i, note] of notes.notes.entries()) if (note.path === path) place(note.side, note.line)?.after(noteOf(note, i));
    if (!one.can.comment || one.state === "merged") return;
    box._comment = {
      add: t("note_add"),
      keep(note) { keepNotes([...notesOf().notes, trim(note)]); paint(); },
      now: take => {
        const node = button(t("note_now"), "btn ghost small", () => {
          const note = take();
          if (!note.text) return;
          node.disabled = true;
          act("line", {...trim(note), sha: one.sha}, t("comment_done")).catch(error => { node.disabled = false; tell(error.message, "bad"); });
        });
        return node;
      },
    };
  }
  const trim = ({path, side, line, start, text}) => ({path, side, line, ...(start < line ? {start} : {}), text});
  function noteOf(note, i) {
    const node = make("div", "pl-note"), text = make("p", "", note.text), bar = make("div", "pl-row-buttons");
    const change = value => { const all = notesOf().notes; if (value === null) all.splice(i, 1); else all[i] = {...note, text: value}; keepNotes(all); paint(); };
    bar.append(make("span", "pl-tag", t("note_waits")), make("span", "wb-gap"), button(t("edit_note"), "btn ghost small", () => {
      const area = writing(t("comment_ph"), note.text);
      node.replaceChildren(area, button(t("cancel"), "btn ghost small", () => paint()), button(t("save"), "btn small", () => { if (area.value.trim()) change(area.value.trim()); }));
      area.focus();
    }), button(t("drop_note"), "btn ghost small", () => change(null)));
    node.append(text, bar);
    return node;
  }
  function finish() {
    const {sha, notes} = notesOf(), old = notes.length && sha !== one.sha, text = writing(t("review_ph"), "", 4), own = !one.can.verdict;
    let event = "comment";
    if (old) { tell(many("notes_old", notes.length), "bad"); return; }
    const sync = () => { asks.go.disabled = event === "changes" ? !text.value.trim() : event === "comment" && !notes.length && !text.value.trim(); };
    const asks = question({title: t("review_title", {n: one.number}), text: notes.length ? many("review_notes", notes.length) : t("review_none"), more: [text,
      choice("pl-verdict", [["comment", t("e_comment"), t("e_comment_about")], ["approve", t("e_approve"), own ? t("e_own") : t("e_approve_about"), own], ["changes", t("e_changes"), own ? t("e_own") : t("e_changes_about"), own]], event, value => { event = value; sync(); })],
      yes: t("review_send"), run: async () => { await act("review", {event, text: text.value, notes, sha: one.sha}, t("review_done")); keepNotes([]); paint(); }});
    text.addEventListener("input", sync);
    sync();
    text.focus();
  }

  // A link to another pull request or issue opens here; with Ctrl, or from the crumbs, on GitHub.
  main.addEventListener("click", event => {
    const link = event.target.closest?.(".pl-prose a[href^='https://github.com/']"), ref = link && named(link.href);
    if (!ref || event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    event.preventDefault();
    open(ref);
  });
  main.addEventListener("keydown", event => { if (event.key === "Escape" && !event.defaultPrevented && !event.target.matches("input, textarea, select") && page) { event.preventDefault(); shut(); } });

  if (page) document.addEventListener("keydown", event => {
    if (!one || event.defaultPrevented || !window.HuoKey?.is(event, "pull_link") || document.querySelector("dialog[open]")) return;
    event.preventDefault();
    window.BatonNotify.copyAndTell(one.url);
  });
  else window.HuoPullSeen = () => one?.url || "";

  filters();
  load().then(someRepos);
  const wanted = page && named(from.get("open") || "");
  if (wanted) open(wanted, {push: false});
  setInterval(() => { if (!document.hidden && shown && root.isConnected) load({quiet: true}); }, EVERY);
  return {
    open: ref => open(ref),
    show() { shown = true; again(); },
    hide() { shown = false; clearTimeout(timer); },
    moved() { if (repoHere() !== look.repo) { look.repo = repoHere(); current = ""; box.classList.remove("has-one"); main.hidden = true; filters(); data = null; load(); } },
    one: () => one,
    paint: () => { if (one) paint(); },
  };
}

const root = document.querySelector("[data-pulls]");
if (root) mount(root, {csrf: root.dataset.csrf, page: true});
