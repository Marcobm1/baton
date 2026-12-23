// HX-112: the home of one helper, as its page and the panel of its chat show it: how it stands, its work by who has to move
// next, what it proposes (HX-110), what it does by itself (HX-109), its job and what it remembers. The order and the folding
// headings are after the panel of a bot in Orca (github.com/stablyai/orca, MIT); the code is not.
//   const one = home(box, {t, api, panel, change, go, removed}); one.draw(aide, its) ; one.leave()
const at = new URL(import.meta.url);
const {STANDS, MARK, make, icon, button, mark, field, choose, tell, doing, ago, brief, took, clock, named, tile, standing} = await import(new URL("aide-parts.js" + at.search, at).href);
const SHUT = "huo-helper-folds", FEW = 5;
const WAKES = {pr: "pr", issue: "issue", merged: "pr-merged", checks: "circle-x", task: "tasks"};          // what happens in its project, and its icon (`recurring.WAKES`)

export function home(box, {t, api, panel = false, change, go, removed, form = () => false}) {
  let id = "", aide = null, one = null, writing = null, looking = "", wrong = null, unfolded = false, every = false;
  let shut = new Set();
  try { shut = new Set(JSON.parse(localStorage.getItem(SHUT) || "[]")); } catch { /* silent: no storage, all of them open */ }

  // Draws again only what changed, so that a look at the server moves nothing under his hand.
  const drawn = new WeakMap();
  function put(part, ...nodes) {
    const parts = nodes.flat().filter(Boolean), said = parts.map(node => node.outerHTML).join("");
    part.hidden = !parts.length;
    if (drawn.get(part) === said) return;
    const had = part.contains(document.activeElement) ? document.activeElement : null, on = had?.getAttribute("href"), key = had?.dataset.key;
    drawn.set(part, said);
    part.replaceChildren(...parts);
    if (on || key) part.querySelector(on ? `a[href="${CSS.escape(on)}"]` : `[data-key="${CSS.escape(key)}"]`)?.focus({preventScroll: true});
  }
  // The heading of a part folds it. What he folded stays so, in all of them.
  function heading(name, text, {n = 0, act = []} = {}) {
    const head = make("div", "hp-h"), title = make("h4"), fold = button("", null, "hp-fold");
    fold.dataset.key = "fold-" + name;
    fold.setAttribute("aria-expanded", String(!shut.has(name)));
    fold.append(icon("right"), text);
    title.append(fold);
    head.append(title, ...(n ? [make("span", "hp-n", String(n))] : []), ...act.filter(Boolean));
    return head;
  }
  const folds = part => part.classList.toggle("is-shut", shut.has(part.dataset.part));
  box.addEventListener("click", event => {
    const press = event.target.closest(".hp-fold");
    if (!press) return;
    const name = press.dataset.key.slice(5);
    if (!shut.delete(name)) shut.add(name);
    try { localStorage.setItem(SHUT, JSON.stringify([...shut])); } catch { /* silent: this page only */ }
    press.setAttribute("aria-expanded", String(!shut.has(name)));
    folds(press.closest("[data-part]"));
  });

  const PARTS = {main: ["work", "needs", "working", "waiting", "props", "ended", "times"], side: ["about", "memory"]};
  const part = name => box.querySelector(`[data-part="${name}"]`);
  function build() {
    const cols = make("div", "hp-cols");
    for (const [name, inside] of Object.entries(PARTS)) {
      const col = make("div", "hp-" + name);
      col.append(...inside.map(key => { const node = make("section", "hp-sec hp-" + key); node.dataset.part = key; node.hidden = true; return node; }));
      cols.append(col);
    }
    box.replaceChildren(make("header", "hp-head"), cols);
    box.scrollTop = 0;
  }
  function draw(next, its) {
    if (!next) { box.replaceChildren(); id = ""; aide = one = writing = null; return; }
    if (id !== next.id || !box.querySelector(".hp-cols")) {
      id = next.id;
      writing = wrong = null;
      unfolded = every = false;
      build();
    }
    aide = next;
    one = its?.id === id ? its : null;
    box.setAttribute("aria-label", aide.name);
    top(box.firstChild);
    about(part("about"));
    if (!one) return;
    put(part("work"), one.work.length ? [] : [heading("work", t("work")), make("p", "rt-hint", t("no_work"))]);
    STANDS.slice(0, 3).forEach(how => {
      const own = one.work.filter(r => r.stands === how);
      put(part(how), own.length ? [heading(how, t(how), {n: own.length}), rows(how, own)] : []);
    });
    proposes(part("props"), one.proposals);
    put(part("ended"), ended());
    byItself(part("times"), one.times);
    remembers(part("memory"), one.memory);
    box.querySelectorAll("[data-part]").forEach(folds);
  }

  // ---------------------------------------------------------------- who it is and how it stands
  function top(head) {
    const back = make("a", "btn ghost small fl-back"), who = make("div", "hp-who-is"), name = make("h3", "", aide.name), acts = make("div", "hp-acts"), chat = make("a", panel ? "hp-icon" : "btn small"), more = mark("more", `${t("more")}: ${aide.name}`, "more");
    const next = one?.times.find(x => x.on && x.next)?.next || "", line = make("p", aide.n.needs ? "is-asks" : "", standing(aide, t, next));
    chat.href = aide.href;
    if (panel) { chat.title = t("chat"); chat.setAttribute("aria-label", t("chat")); chat.append(icon("compose")); } else chat.append(icon("plus"), t("chat"));
    more.dataset.more = "";
    more.setAttribute("aria-haspopup", "menu");
    if (!panel) { back.href = location.pathname; back.append(icon("left"), t("back")); }
    who.append(name, line);
    acts.append(chat, more);
    const row = make("div", "hp-top");
    row.append(tile(aide), who, acts);
    put(head, panel ? null : back, row, aide.gone ? make("p", "rt-hint warn", t("gone")) : null);
    head.querySelector("[data-more]").onclick = event => window.HuoMenu.open(event.currentTarget, `${t("more")}: ${aide.name}`, [
      ...(panel ? [{text: t("page"), icon: "helpers", run: () => go({id: aide.id})}] : []),
      {text: t("edit"), icon: "edit", run: () => go({id: aide.id, edit: "1"})}, null,
      {text: t("delete"), icon: "trash", danger: true, run: doing(async () => {
        if (!window.confirm(t("delete_sure", {name: aide.name}))) return;
        removed(await api(`/${aide.id}/delete`, {}));
      })}]);
  }

  // ---------------------------------------------------------------- its work
  function rows(how, own) {
    const list = make("ul", "hp-rows");
    list.setAttribute("aria-label", t(how));
    list.append(...own.map(r => {
      const item = make("li"), a = make("a"), why = how === "needs" ? t("why_" + r.state) : how === "working" ? r.since ? took(r.since) : "" : how === "done" ? brief(r.updated_at, t) : r.away ? t("until", {when: clock(r.away)}) : r.waits ? t("waits_" + r.waits) : brief(r.updated_at, t);
      a.href = r.href;
      a.append(icon(...MARK[how]), make("strong", "", r.title || t("chat")), pull(r.pull) || "", make("small", how === "needs" ? "is-asks" : "", why));
      if (r.id === window.HuoThread?.()) a.setAttribute("aria-current", "true");
      item.append(a);
      return item;
    }));
    return list;
  }
  function pull(its) {
    if (!its) return null;
    const node = make("span", "hp-pull");
    node.dataset.how = its.state;
    node.title = `${its.repo}#${its.number} · ${t("pull_" + its.state)}`;
    node.setAttribute("role", "img");
    node.setAttribute("aria-label", node.title);
    node.append(icon(its.state === "open" ? "pr" : "pr-" + its.state), String(its.number));
    return node;
  }
  function ended() {
    const own = one.work.filter(r => r.stands === "done"), left = own.length - FEW;
    if (!own.length) return [];
    const more = left > 0 && !every ? button(t("more_n", {n: left}), null, "hp-whole") : null;
    if (more) { more.dataset.key = "every"; more.addEventListener("click", () => { every = true; put(part("ended"), ended()); part("ended").querySelectorAll(".hp-rows a")[FEW]?.focus(); }); }
    return [heading("ended", t("done"), {n: own.length + one.more}), rows("done", every ? own : own.slice(0, FEW)), more, one.more && !more ? make("p", "rt-hint", t("older", {n: one.more})) : null];
  }

  // ---------------------------------------------------------------- what it proposes
  // A look only reads and may take minutes: the server says when it is over. "Start" opens a conversation with the text in the box.
  function proposes(part, p) {
    const keyed = (key, text, cls = "btn ghost small") => { const node = button(text, null, cls); node.dataset.key = key; return node; };
    const going = looking === id || p.since, out = [];
    let press = null;
    if (p.can && (going || !aide.gone)) { press = keyed(going ? "stop" : "look", t(going ? "look_stop" : "look"), "hp-act"); press.prepend(icon(going ? "stop" : "search")); }
    out.push(heading("props", t("props"), {n: p.open.length, act: [press]}));
    if (!p.can) out.push(make("p", "rt-hint", t("err_reader")));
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
      list.append(...p.open.map(its => {
        const item = make("li"), said = make("div"), start = make("a", "btn ghost small", t("start")), foot = make("div", "hp-acts"), no = mark("x", `${t("dismiss")}: ${its.title}`, its.id + "-no");
        said.append(make("strong", "", its.title), make("small", "", its.why));
        if (its.link) {
          const to = make("a", "", "#" + (its.link.match(/\/(?:pull|issues)\/(\d+)/)?.[1] || "GitHub"));
          Object.assign(to, {href: its.link, target: "_blank", rel: "noopener noreferrer"});
          said.lastChild.append(" ", to);
        }
        start.href = `/chat?aide=${id}&proposal=${its.id}`;
        start.title = its.ask;
        start.setAttribute("aria-label", `${t("start")}: ${its.title}`);
        foot.append(start, no);
        item.append(icon("circle-dot-dashed", "is-quiet"), said, foot);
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
        list.append(...p.dismissed.map(its => {
          const item = make("li"), back = mark("undo", `${t("bring_back")}: ${its.title}`, its.id + "-back");
          item.append(icon("circle-slash", "is-quiet"), make("strong", "", its.title), back);
          return item;
        }));
        out.push(list);
      }
    }
    put(part, ...out);
    const decide = (its, what) => change(`/${id}/proposals/${its}`, {do: what});
    part.onclick = event => {
      const [its, what] = (event.target.closest("button")?.dataset.key || "").split("-");
      if (its === "look" || its === "here") look(its === "here");
      else if (its === "stop") doing(() => change(`/${id}/look`, {do: "stop"}))();
      else if (its === "fold" && !what) { unfolded = !unfolded; proposes(part, p); }
      else if (what === "back") doing(() => decide(its, "back"))();
      else if (what === "no") doing(async () => {
        await decide(its, "dismiss");
        if (document.activeElement === document.body) (part.querySelector("[data-key$='-no']") || part.querySelector("[data-key='look']"))?.focus({preventScroll: true});
        window.BatonNotify.undo(t("dismissed"), doing(() => decide(its, "back")));
      })();
    };
  }
  async function look(here) {
    if (looking) return;
    const mine = looking = id;
    wrong = null;
    proposes(part("props"), one.proposals);
    try { await change(`/${mine}/look`, {do: "now", here}); } catch (error) {
      if (id === mine) wrong = {text: error.message, here: error.status === 403 && !here};
    }
    looking = "";
    if (!form() && one) proposes(part("props"), one.proposals);
  }

  // ---------------------------------------------------------------- what it does by itself
  // Its form takes the place of the rows. While he writes there, a look at the server does not touch it.
  function byItself(part, times) {
    if (writing) return;
    const asked = new URLSearchParams(panel ? "" : location.search).get("when"), wanted = times.find(x => x.id === asked);
    if (wanted || asked === "new") { history.replaceState({}, "", `${location.pathname}?id=${encodeURIComponent(id)}`); return plan(part, wanted); }
    const add = button(t("time_add"), null, "hp-act"), list = make("ul", "hp-by hp-times-list");
    add.dataset.key = "add";
    add.prepend(icon("plus"));
    list.append(...times.map(timed));
    put(part, heading("times", t("times"), {n: times.length, act: [add]}), times.length ? list : make("p", "rt-hint", t("times_none")));
    const write = x => panel ? go({id, when: x?.id || "new"}) : plan(part, x);
    const act = (x, what) => doing(async () => {
      if (what === "run") tell(t("time_going"));
      await change(`/${id}/times/${x.id}`, {do: what});
    });
    part.onclick = event => {
      const press = event.target.closest("button"), [its, what] = (press?.dataset.key || "").split("-"), x = times.find(one => one.id === its);
      if (its === "add") write();
      else if (x && what === "on") act(x, x.on ? "off" : "on")();
      else if (x) window.HuoMenu.open(press, `${t("more")}: ${x.title}`, [
        ...(x.starts === "days" && !x.held ? [{text: t("run_now"), icon: "play", run: act(x, "run")}] : []),
        {text: t("edit"), icon: "edit", run: () => write(x)}, null, {text: t("delete"), icon: "trash", danger: true, run: act(x, "delete")}]);
    };
  }
  function timed(x) {
    const item = make("li", x.on ? "" : "is-off"), said = make("div"), on = button("", null, "rt-switch"), more = mark("more", `${t("more")}: ${x.title}`, x.id + "-more"), foot = make("div", "hp-acts");
    said.title = x.text;
    said.append(make("strong", "", x.title), make("small", "", [x.look && x.text && t("t_look"), x.when, x.next && t("next", {when: x.next})].filter(Boolean).join(" · ")));
    if (x.last) said.append(make("small", x.bad ? "is-bad" : "", x.last));
    on.dataset.key = x.id + "-on";
    on.setAttribute("role", "switch");
    on.setAttribute("aria-checked", String(x.on));
    on.setAttribute("aria-label", x.title);
    on.title = t(x.on ? "turn_off" : "turn_on");
    on.append(make("span"));
    more.setAttribute("aria-haspopup", "menu");
    foot.append(on, more);
    item.append(icon(x.look ? "search" : x.starts === "days" ? "clock" : WAKES[x.starts], "is-quiet"), said, foot);
    return item;
  }
  function plan(part, x) {
    const opens = x && x.starts !== "days", whose = id;
    const now = {id: x?.id || "", look: !!x?.look, text: x?.text || "", starts: x?.starts || "days", days: [...(x?.days || [0, 1, 2, 3, 4])], at: [...(x?.at || ["09:00"])], cap: opens ? x.cap : 10}, was = JSON.stringify(now);
    const mine = writing = {aide: id, changed: () => JSON.stringify(now) !== was};
    const holder = make("form", "fl-edit rt-form hp-plan"), text = make("textarea"), when = make("div", "rt-when"), bad = make("p", "hp-wrong"), foot = make("div", "fl-bar"), ok = make("button", "btn small", t("save"));
    const close = () => { writing = null; if (one && id === whose) byItself(part, one.times); part.querySelector(`[data-key="${now.id ? now.id + "-more" : "add"}"]`)?.focus({preventScroll: true}); };
    Object.assign(text, {value: now.text, maxLength: 5000, rows: 3});
    text.addEventListener("input", () => { now.text = text.value; });
    const starts = aide.repo || opens ? field(t("t_starts"), choose(["days", ...Object.keys(WAKES)].map(key => [key, t("t_" + key)]), now.starts, value => { now.starts = value; whenever(); })) : null;
    function hours(focus = -1) {
      const line = make("div", "rt-row"), more = button(t("more_times"), () => { now.at.push("13:00"); whenever(now.at.length - 1); });
      now.at.forEach((hour, n) => {
        const its = make("span", "rt-time"), input = make("input"), less = mark("x", t("less_time"), "", "rt-x");
        less.addEventListener("click", () => { now.at.splice(n, 1); whenever(Math.max(0, n - 1)); });
        Object.assign(input, {type: "time", value: hour, required: true});
        input.setAttribute("aria-label", t("time"));
        input.addEventListener("input", () => { now.at[n] = input.value; });
        its.append(input, ...(now.at.length > 1 ? [less] : []));
        line.append(its);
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
        return when.replaceChildren(make("p", "rt-hint", t(now.starts === "checks" || now.starts === "task" ? "t_on_" + now.starts : "t_opened")), field(t("cap"), most, "hp-most"));
      }
      const days = make("fieldset", "recurring-days");
      days.append(make("legend", "", t("days")), ...[0, 1, 2, 3, 4, 5, 6].map(day => {
        const its = make("label", "", t("day_" + day)), pick = make("input");
        Object.assign(pick, {type: "checkbox", checked: now.days.includes(day)});
        pick.addEventListener("change", () => { now.days = [0, 1, 2, 3, 4, 5, 6].filter(d => d === day ? pick.checked : now.days.includes(d)); });
        its.prepend(pick);
        return its;
      }));
      when.replaceChildren(hours(focus), days);
    }
    // What it is: a message that begins a conversation, or a look (HX-110), with nothing it has to be told.
    const told = field(t("t_text"), text), does = one.proposals.can && !opens || now.look ? field(t("t_does"), choose([["say", t("t_say")], ["look", t("t_look")]], now.look ? "look" : "say", value => { now.look = value === "look"; which(); })) : null;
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
        await change(`/${whose}/times`, now, () => { if (writing === mine) writing = null; });
        part.querySelector(`[data-key="${now.id ? now.id + "-more" : "add"}"]`)?.focus({preventScroll: true});
        tell(t("saved"));
      } catch (error) {
        bad.textContent = error.message;
        bad.hidden = false;
      }
      ok.removeAttribute("aria-busy");
    });
    part.onclick = null;
    drawn.delete(part);
    part.hidden = false;
    part.classList.remove("is-shut");
    const head = make("div", "hp-h");
    head.append(make("h4", "", t("times")));
    part.replaceChildren(head, holder);
    text.focus({preventScroll: !x});
  }

  // ---------------------------------------------------------------- its job, and with what it works
  function about(part) {
    const job = make("p", "hp-job", aide.job), whole = button(t("whole"), null, "hp-whole"), list = make("dl", "hp-facts"), logo = make("span", panel ? "agent-logo" : "agent-mark");
    logo.dataset.mark = {"claude-code": "Cc", codex: "Cx", gemini: "G", opencode: "Oc"}[aide.agent] || "";
    logo.dataset.agent = aide.agent;
    const facts = [["f_agent", aide.agent_name, logo], ["f_model", [aide.model_name || t("f_usual"), aide.effort_name].filter(Boolean).join(" · ")], ["f_project", aide.gone ? "" : named(aide.folder)], ["f_asks", aide.asks_name],
      ["skills", (aide.skills || []).map(one => one.name).join(" · ")]];
    list.append(...facts.filter(([, value]) => value).flatMap(([key, value, before]) => { const said = make("dd", "", value); if (before) said.prepend(before); said.title = value; return [make("dt", "", t(key)), said]; }));
    whole.dataset.key = "whole";
    const change = mark("edit", `${t("edit")}: ${aide.name}`, "edit");
    put(part, heading("about", t("f_job"), {act: [change]}), job, whole, list);
    const text = part.querySelector(".hp-job"), all = part.querySelector("[data-key='whole']");
    all.hidden = text.classList.contains("is-whole") || text.scrollHeight <= text.clientHeight + 1;
    all.onclick = () => { text.classList.add("is-whole"); all.hidden = true; };
    part.querySelector("[data-key='edit']").onclick = () => go({id: aide.id, edit: "1"});
  }

  // What it remembers is his: he can change any of it. While he writes, a look at the server does not touch it.
  function remembers(part, memory) {
    let area = part.querySelector("textarea");
    const which = `${id} ${memory.sha256} ${memory.accepted}`;
    if (area && part.dataset.of.startsWith(id + " ") && (area.value !== area.defaultValue || part.dataset.of === which)) return;
    part.dataset.of = which;
    const foot = make("div", "fl-bar"), moved = memory.text && !memory.accepted, whose = id;
    area = make("textarea");
    area.defaultValue = memory.text;
    area.maxLength = memory.most;
    area.placeholder = t("memory_none");
    area.title = memory.path;
    area.setAttribute("aria-label", t("memory"));
    area.rows = 2;
    const save = button(t(moved ? "memory_accept" : "save"), doing(async () => {
      const got = await api(`/${whose}/memory`, {text: area.value, was: memory.sha256});
      area.defaultValue = area.value;
      if (one?.id === whose) { one.memory = got.memory; remembers(part, got.memory); }
      tell(t("saved"));
    }), "btn small"), undo = button(t("cancel"), () => { area.value = area.defaultValue; looks(); });
    const looks = () => {
      const changed = area.value !== area.defaultValue;
      save.textContent = t(moved && !changed ? "memory_accept" : "save");
      save.hidden = !changed && !moved;
      undo.hidden = !changed;
      foot.hidden = save.hidden;
    };
    area.addEventListener("input", looks);
    foot.append(save, undo);
    looks();
    part.hidden = false;
    part.replaceChildren(...[heading("memory", t("memory")), moved ? make("p", "rt-hint warn", t("memory_moved")) : null, area, foot].filter(Boolean));
  }

  return {draw, writing: () => writing, drop() { writing = null; }};
}
