// HX-04: the panel's Work tab. A short timeline of what came out of the conversation and, one
// press in, what is inside each piece: its result, plan, changes, checks and log, or the plan of
// a team and the end of a debate. It only reads. Changing views starts nothing, and what acts on
// the work (merge, approve, cancel) is on its own page.
const EVERY = 4000;

export function mount(body, {make, iconButton, failure, ask, stats, fileCard, t, thread}) {
  const root = make("div", "wk");
  body.append(root);
  const get = path => ask(path, {}, {}, "work");
  const md = (text, cls = "") => {
    const box = make("div", "msg-body " + cls);
    box.innerHTML = window.BatonChat.md(text || "");        // escapes what the agent wrote
    return box;
  };
  let trail = [], items = [], drawn = "", timer = 0, on = false, turn = 0, tab = "result", source = null;
  const at = () => trail[trail.length - 1];

  // ---------------------------------------------------------------- small pieces
  function when(seconds) {
    if (!seconds) return "";
    const gone = Date.now() / 1000 - seconds;
    const [n, unit] = gone < 3600 ? [Math.round(gone / 60), "minute"] : gone < 86400 ? [Math.round(gone / 3600), "hour"] : [Math.round(gone / 86400), "day"];
    return new Intl.RelativeTimeFormat(document.documentElement.lang, {numeric: "auto", style: "short"}).format(-n, unit);
  }
  function mark(one) {
    if (!one.agent) return window.HuoIcon.el(one.kind === "debate" ? "townhall" : "tasks");
    const logo = make("span", "agent-logo");
    logo.dataset.agent = one.agent;
    return logo;
  }
  function state(one) {
    const word = make("span", "tc-state", one.status_label || one.state_label);
    word.dataset.state = one.status || one.state;
    return word;
  }
  function section(title, ...inside) {
    const box = make("section", "wk-part");
    if (title) box.append(make("h3", "", title));
    box.append(...inside);
    return box;
  }
  function names(title, list, icon, cls = "") {
    const ul = make("ul", "wk-names " + cls);
    ul.append(...list.map(text => { const li = make("li"); li.append(window.HuoIcon.el(icon), make("span", "", text)); return li; }));
    return section(title, ul);
  }
  const note = text => make("p", "wb-note", text);
  function go(kind, id) { trail.push({kind, id}); tab = "result"; load(true); }
  function link(one, words) {
    const button = make("button", "wk-link");
    button.type = "button";
    button.append(make("span", "wk-muted", words), make("span", "wk-link-name", one.title), state(one));
    button.addEventListener("click", () => go("task", one.id));
    return button;
  }

  // ---------------------------------------------------------------- the timeline
  function drawList() {
    if (!items.length) { root.replaceChildren(note(t(thread() ? "w_empty" : "w_no_chat"))); return; }
    const line = make("ol", "wk-line");
    const title = id => items.find(one => one.id === id)?.title || "";
    line.append(...items.map(one => {
      const li = make("li"), button = make("button", "wk-item");
      button.type = "button";
      button.dataset.work = one.id;
      const words = make("span", "wk-words"), top = make("span", "wk-title", one.title);
      const low = [t("w_" + one.kind), one.who, when(one.at)].filter(Boolean).join(" · ");
      words.append(top, make("span", "wk-muted", low));
      if (one.continues) words.append(make("span", "wk-muted", t("w_before") + " «" + title(one.continues) + "»"));
      const dot = make("span", "wk-mark");
      dot.append(mark(one));
      button.append(dot, words, state(one));
      button.addEventListener("click", () => go(one.kind, one.id));
      li.append(button);
      return li;
    }));
    root.replaceChildren(line);
  }

  // ---------------------------------------------------------------- one piece of work
  function head(one) {
    const box = make("header", "wk-head"), row = make("div", "wk-head-row");
    const name = make("h2", "", one.title);
    name.title = one.title;
    name.tabIndex = -1;
    row.append(iconButton("left", t("w_back"), () => { trail.pop(); tab = "result"; load(true); }), name, state(one));
    const facts = make("p", "wk-muted", [t("w_" + one.kind), one.who, one.repo, when(one.finished_at || one.started_at || one.created_at), one.cost].filter(Boolean).join(" · "));
    const links = make("p", "wk-links");
    const page = make("a", "", t("w_open"));
    page.href = one.url;
    links.append(page);
    if (one.pr_url) {
      const pr = make("a", "", "Pull request" + (one.merged ? " · " + t("w_merged") : ""));
      pr.href = one.pr_url; pr.target = "_blank"; pr.rel = "noopener";
      links.append(pr);
    }
    box.append(row, facts, links);
    return box;
  }
  function tabs(one, views) {
    const bar = make("div", "wk-tabs");
    bar.setAttribute("role", "tablist");
    if (!views.some(([id]) => id === tab)) tab = "result";
    const place = make("div", "wk-view");
    place.setAttribute("role", "tabpanel");
    function pick(id, focus) {
      tab = id;
      shut();
      for (const button of bar.children) {
        const mine = button.dataset.view === id;
        button.setAttribute("aria-selected", String(mine));
        button.tabIndex = mine ? 0 : -1;
        if (mine && focus) button.focus();
      }
      place.replaceChildren();
      views.find(([key]) => key === id)[1](place, one);
    }
    bar.append(...views.map(([id]) => {
      const button = make("button", "wk-tab", t("w_" + id));
      button.type = "button";
      button.dataset.view = id;
      button.setAttribute("role", "tab");
      button.addEventListener("click", () => pick(id));
      return button;
    }));
    bar.addEventListener("keydown", event => {
      const step = {ArrowRight: 1, ArrowLeft: -1}[event.key];
      if (!step) return;
      event.preventDefault();
      const ids = views.map(([id]) => id);
      pick(ids[(ids.indexOf(tab) + step + ids.length) % ids.length], true);
    });
    pick(tab);
    return [bar, place];
  }
  function result(place, one) {
    if (one.before) place.append(link(one.before, t("w_before")));
    one.after.forEach(next => place.append(link(next, t("w_after"))));
    if (!one.finished) {
      const now = make("p", "wk-now");
      now.append(make("span", "ag-turn-ring"), make("span", "", one.step || one.status_label));
      place.append(now, note(t("w_running")));
    } else place.append(one.result ? md(one.result) : note(t("w_no_result")));
    if (one.asked) {
      const box = make("details", "wk-asked");
      box.append(make("summary", "", t("w_asked")), md(one.asked));
      place.append(box);
    }
  }
  function plan(place, one) {
    place.append(make("p", "wk-muted", t("w_plan_" + one.plan.state)), one.plan.text ? md(one.plan.text) : note("…"));
    if (one.plan.outside.length) place.append(names(t("w_outside"), one.plan.outside, "file"));
  }
  const opened = new Map();
  async function changes(place, one) {
    place.append(note("…"));
    const mine = turn;
    try {
      const got = await get("task/" + encodeURIComponent(one.id) + "/changes");
      if (mine !== turn || tab !== "changes") return;
      if (!got.files.length) { place.replaceChildren(note(t("w_from_" + (got.from === "folder" ? "folder" : got.from ? "clean" : "none")))); return; }
      if (!opened.has(one.id)) opened.set(one.id, new Set());
      const bar = make("p", "wk-muted wk-total", t("w_from_" + got.from) + " ");
      bar.append(stats(got.ins, got.del));
      place.replaceChildren(bar, ...got.files.map(file => fileCard(file, {open: opened.get(one.id), read: path =>
        ask("task/" + encodeURIComponent(one.id) + "/patch", {path, ...(got.sha ? {sha: got.sha} : {})}, {}, "work")})));
      if (got.more) place.append(note(t("more", {n: got.more})));
    } catch (error) { if (mine === turn && tab === "changes") place.replaceChildren(failure(error.message, () => { place.replaceChildren(); changes(place, one); })); }
  }
  async function checks(place, one) {
    place.append(note("…"));
    const mine = turn;
    try {
      const got = await get("task/" + encodeURIComponent(one.id) + "/checks");
      if (mine !== turn || tab !== "checks") return;
      const parts = [];
      if (got.pr) {
        const found = got.pr.checks || {passed: [], failed: [], pending: []};
        const line = got.pr.state ? t("w_pr_" + got.pr.state) : t("w_no_token");
        parts.push(section("Pull request #" + got.pr.number, make("p", "wk-muted", line + (got.pr.conflicts === "conflicting" ? " · " + t("w_conflicts") : ""))));
        if (found.failed.length) parts.push(names(t("w_bad"), found.failed, "x", "is-bad"));
        if (found.pending.length) parts.push(names(t("w_wait"), found.pending, "more"));
        if (found.passed.length) parts.push(names(t("w_ok"), found.passed, "check", "is-ok"));
      }
      if (got.own.length) parts.push(section(t("w_own"), ...got.own.map(c => names("", [c.name], c.outcome === "pass" ? "check" : "x", c.outcome === "pass" ? "is-ok" : "is-bad").firstChild)));
      if (got.review) parts.push(section(t("w_review"), md(got.review)));
      if (one.said_checks) parts.push(section(t("w_said"), md(one.said_checks)));
      place.replaceChildren(...(parts.length ? parts : [note(t("w_no_checks"))]));
    } catch (error) { if (mine === turn && tab === "checks") place.replaceChildren(failure(error.message, () => { place.replaceChildren(); checks(place, one); })); }
  }
  // The log's own stream (the task page reads the same one): the whole window once, then what is new.
  function log(place, one) {
    const box = make("pre", "wk-log");
    box.tabIndex = 0;
    box.setAttribute("aria-label", t("w_log"));
    const wait = note("…");
    place.append(wait, box);
    let lines = [], first = 0;
    source = window.BatonStream("/api/tasks/" + encodeURIComponent(one.id) + "/events", {events: ["update", "done"], onEvent: event => {
      if (event.type === "done") { shut(); if (!lines.length) wait.textContent = t("w_no_log"); return; }
      const patch = event.type === "update" ? JSON.parse(event.data).log_patch : null;
      if (!patch) return;
      const end = box.scrollHeight - box.scrollTop - box.clientHeight < 24 || !lines.length;
      lines = lines.slice(patch.start - first, patch.from - first).concat(patch.lines);
      first = patch.start;
      box.textContent = lines.join("\n");
      wait.hidden = lines.length > 0;
      if (end) box.scrollTop = box.scrollHeight;
    }});
  }
  function shut() { source?.close(); source = null; }
  // HX-07: the run again, event by event. Its file loads the first time.
  function replay(place, one) {
    const here = new URL(import.meta.url);
    import(new URL("workbench-replay.js" + here.search, here).href).then(({draw}) => {
      if (tab === "replay" && place.isConnected) draw(place, {id: one.id, t, csrf: () => document.querySelector("[data-chat-root]").dataset.csrf,
        ask: (path, options) => ask(path.replace("/api/work/", ""), {}, options, "work")});
    }).catch(() => place.replaceChildren(failure(t("failed"))));
  }

  function drawDebate(one) {
    const people = one.people.map(p => p.name + (p.model ? " · " + (p.label || p.model) : ""));
    const parts = [names(t("w_people"), people, "person")];
    if (one.partial) parts.push(note(t("w_partial")));
    parts.push(one.result ? section(t("w_result"), md(one.result)) : note(t("w_debating", {n: one.turns})));
    if (one.agreements.length) parts.push(names(t("w_agree"), one.agreements, "check", "is-ok"));
    if (one.disagreements.length) parts.push(names(t("w_differ"), one.disagreements, "minus"));
    if (one.actions.length) parts.push(names(t("w_do"), one.actions, "right"));
    return parts;
  }
  // The plan of a team: a step per layer, and in each what can run at the same time.
  function drawObjective(one) {
    const parts = [];
    if (one.error) parts.push(failure(one.error));
    if (one.lead) parts.push(make("p", "wk-muted", t("w_lead") + " " + one.lead));
    const name = id => one.nodes.find(node => node.id === id)?.title || id;
    const steps = [...new Set(one.nodes.map(node => node.layer))].sort((a, b) => a - b);
    steps.forEach((layer, i) => parts.push(section(t("w_step", {n: i + 1}), ...one.nodes.filter(node => node.layer === layer).map(node => {
      const box = make(node.job ? "button" : "div", "wk-node");
      if (node.job) { box.type = "button"; box.addEventListener("click", () => go("task", node.job)); }
      const words = make("span", "wk-words");
      words.append(make("span", "wk-title", node.title));
      if (node.needs.length) words.append(make("span", "wk-muted", t("w_needs") + " " + node.needs.map(name).join(", ")));
      if (node.attempts > 1) words.append(make("span", "wk-muted", t("w_tries", {n: node.attempts})));
      box.append(words, state(node));
      return box;
    }))));
    if (!steps.length) parts.push(note(t("w_no_plan")));
    if (one.reason) parts.push(section(t("w_why"), md(one.reason)));
    parts.push(names(t("w_criteria"), one.criteria, "check"));
    if (one.constraints.length) parts.push(names(t("w_limits"), one.constraints, "minus"));
    return parts;
  }
  function drawOne(one) {
    shut();
    const inside = make("div", "wk-one");
    if (one.kind === "task") {
      const views = [["result", result], ...(one.plan ? [["plan", plan]] : []), ["changes", changes], ["checks", checks], ["log", log], ...(one.finished && one.started_at ? [["replay", replay]] : [])];
      const [bar, place] = tabs(one, views);
      inside.append(bar, place);
    } else inside.append(...(one.kind === "debate" ? drawDebate(one) : drawObjective(one)));
    root.replaceChildren(head(one), inside);
  }

  // ---------------------------------------------------------------- reading
  async function load(moved) {
    const mine = ++turn, here = at();
    clearTimeout(timer);
    if (moved) { shut(); drawn = ""; }
    try {
      let data, open;
      if (here) {
        data = await get(here.kind + "/" + encodeURIComponent(here.id));
        open = !data.finished;
      } else {
        data = thread() ? (await ask(encodeURIComponent(thread()) + "/work", {}, {}, "chat-threads")).work : [];
        open = data.some(one => !one.finished);
      }
      if (mine !== turn) return;
      // The same answer leaves the page as it is: what is open, the scroll, a comment half written.
      const text = JSON.stringify({...data, active_at: 0});
      const busy = root.querySelector(".wb-comment textarea")?.value.trim();
      if (text !== drawn && !busy) {
        const top = moved ? 0 : root.scrollTop;
        drawn = text;
        if (here) drawOne(data); else { items = data; drawList(); }
        root.scrollTop = top;
        if (moved) (root.querySelector(".wk-head h2") || root.querySelector(".wk-item"))?.focus({preventScroll: true});
      }
      if (open && on) timer = setTimeout(() => document.hidden ? wait() : load(false), EVERY);
    } catch (error) {
      if (mine === turn) { drawn = ""; root.replaceChildren(failure(error.message, () => load(true))); if (trail.length) trail.pop(); }
    }
  }
  function wait() { document.addEventListener("visibilitychange", () => { if (on) load(false); }, {once: true}); }

  return {
    show(what) {
      on = true;
      if (what) { trail = [what]; tab = "result"; load(true); } else load(false);
    },
    hide() { on = false; turn++; clearTimeout(timer); shut(); drawn = ""; },
    refresh(moved) {
      if (moved) { trail = []; items = []; drawn = ""; }
      if (on) load(false);
    },
  };
}
