// HX-74: the version of each agent, its update and its models, in /settings#agents and in the
// list of models of the chat. The server writes the lines; this draws them and presses for him.
(() => {
  const strings = document.getElementById("agent-strings");
  if (!strings) return;
  const T = JSON.parse(strings.textContent), csrf = strings.dataset.csrf;
  const known = {}, watching = new Set(), pressed = {};       // pressed: what a press here was told
  const say = (text, words) => Object.entries(words).reduce((out, [k, v]) => out.replace("{" + k + "}", v), text || "");
  const at = agent => "/api/agent-versions/" + encodeURIComponent(agent) + "/";
  const make = (tag, cls = "", text = "") => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  const button = (cls, text, press, icon) => {
    const node = make("button", cls);
    node.type = "button";
    if (icon) node.append(window.HuoIcon.el(icon));
    if (text) node.append(text);
    node.addEventListener("click", press);
    return node;
  };
  const iconButton = (icon, name, press) => {
    const node = button("agent-icon", "", press, icon);
    node.title = name;
    node.setAttribute("aria-label", name);
    return node;
  };
  async function api(path, body) {
    const answer = await fetch(path, body === undefined ? {cache: "no-store"} : {
      method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(body)});
    const got = await answer.json().catch(() => ({}));       // silent: the status says it
    if (!answer.ok) throw Object.assign(new Error(got.detail || "HTTP " + answer.status), {lead: got.lead, why: got.why || [], open: got.open});
    return got;
  }

  // ---------------------------------------------------------------- versions
  const active = one => one.update && ["waiting", "running"].includes(one.update.state);
  let timer = 0, asking = false;
  function take(list) {
    for (const one of list) {
      const was = known[one.agent];
      known[one.agent] = one;
      if (active(one)) { pressed[one.agent] = {mine: true}; one.seen = true; }
      if (was && active(was) && !active(one) && one.update) watching.forEach(w => w.ended && w.ended(one));
    }
    watching.forEach(w => w.draw());
    clearTimeout(timer);
    if (watching.size && list.some(one => one.checking || active(one) || (one.wrong || {}).asking)) timer = setTimeout(ask, 1500);
  }
  async function ask() {
    if (asking) return;
    asking = true;
    try { take((await api("/api/agent-versions")).agents); }
    catch (error) { timer = setTimeout(ask, 6000); }          // silent: the page says when there is no connection
    finally { asking = false; }
  }
  async function press(agent, wait) {
    pressed[agent] = {mine: true};
    try {
      const one = await api(at(agent) + "update", {wait: !!wait});
      take([one]);
      if (!active(one)) ask();
    } catch (error) {
      pressed[agent] = {mine: true, text: error.lead || error.message, why: error.why || [], open: error.open};
      watching.forEach(w => w.draw());
    }
  }
  const again = (agent, path, body) => api(at(agent) + path, body || {}).catch(() => null).then(ask);     // silent: what is asked next shows it

  function copyLine(command) {
    const line = make("div", "agent-command"), copy = iconButton("copy", T.agv_copy, async () => {
      try { await navigator.clipboard.writeText(command); }
      catch (error) {                                            // silent: selected instead, for Ctrl+C
        getSelection().selectAllChildren(line.firstChild);
        return;
      }
      copy.replaceChildren(window.HuoIcon.el("check"));
      said.textContent = T.agv_copied;
      setTimeout(() => { copy.replaceChildren(window.HuoIcon.el("copy")); said.textContent = ""; }, 1500);
    }), said = make("span", "agent-heard");
    said.setAttribute("role", "status");
    line.append(make("code", "", command), copy, said);
    return line;
  }
  // "In the way: the task “x”, a debate", each one a way to go and see it.
  function inTheWay(text, why) {
    const line = make("p", "", text);
    why.forEach((one, n) => {
      const word = make(one.href ? "a" : "span", "", one.text);
      if (one.href) word.href = one.href;
      line.append(n ? ", " : " ", word);
    });
    return line;
  }
  // What is happening with its update, or null. `short`: one line of what the installer says.
  function progress(one, short) {
    const told = pressed[one.agent], update = one.update;
    if (told && told.text) {
      const box = make("div", "agent-update is-busy"), row = make("div", "agent-buttons");
      box.append(inTheWay(told.text, told.why));
      if (told.open) row.append(button("btn small", T.agv_retry, () => press(one.agent)));
      else if (told.why.length) row.append(button("btn small", T.agv_wait, () => press(one.agent, true)));
      row.append(button("btn ghost small", told.why.length ? T.agv_not_now : "OK", () => { pressed[one.agent] = {}; watching.forEach(w => w.draw()); }));
      box.append(row);
      return box;
    }
    if (!update) return null;
    const box = make("div", "agent-update is-" + update.state), line = inTheWay(update.text, ["waiting", "open"].includes(update.state) ? update.why : []);
    if (active(one)) line.prepend(make("span", "agent-ring"));
    box.append(line);
    if (update.state === "waiting") box.append(button("btn ghost small", T.agv_unwait, () => again(one.agent, "withdraw")));
    if (update.state === "open") box.append(button("btn small", T.agv_retry, () => press(one.agent)));
    const last = update.tail.split("\n").filter(Boolean).pop() || "";
    if (short && update.state === "running" && last) box.append(make("p", "agent-last", last));
    if (!short && update.tail) {
      const more = make("details", "agent-said"), pre = make("pre", "", update.tail);
      more.open = update.state !== "done";
      more.append(make("summary", "", T.agv_output), pre);
      box.append(more);
      requestAnimationFrame(() => { pre.scrollTop = pre.scrollHeight; });
    }
    return box;
  }

  // The line over the models of the chat. `renewed` runs once its list may have changed.
  function notice(agent, place, renewed) {
    const slot = make("div", "agent-notice");
    slot.setAttribute("role", "status");
    slot.hidden = true;
    place.prepend(slot);
    let drawn = "";
    const me = {
      draw() {
        if (!slot.isConnected) { watching.delete(me); return; }
        const one = known[agent];
        if (!one) return;
        const stamp = JSON.stringify([one, pressed[agent]]);
        if (stamp === drawn) return;                             // what has the focus stays
        drawn = stamp;
        slot.replaceChildren();
        const mine = (pressed[agent] || {}).mine && progress(one, true);
        if (mine) {
          slot.append(mine);
          if (one.update && ["failed", "same", "stopped"].includes(one.update.state)) {
            const more = make("a", "", T.agv_see);
            more.href = "/settings#agent-" + agent;
            mine.append(more);
          }
        } else if (one.notice) {
          const line = make("p");
          line.append(window.HuoIcon.el("download"), make("span", "", one.notice));
          line.append(iconButton("x", T.agv_quiet, () => { slot.hidden = true; again(agent, "quiet", {version: one.latest}); }));
          slot.append(line);
          if (one.can_update) slot.append(button("btn ghost small", T.agv_update, () => press(agent)));
          else {
            if (one.note) slot.append(make("p", "agent-note", one.note));
            if (one.command) slot.append(copyLine(one.command));
          }
        }
        slot.hidden = !slot.children.length;
      },
      ended(one) { if (one.agent === agent && renewed) renewed(); }
    };
    watching.add(me);
    me.draw();
    ask();
  }

  // ------------------------------------------------------------------ models
  const listOf = (agent, keep) => api("/api/agent-models?agent=" + encodeURIComponent(agent) + "&keep=" + encodeURIComponent(keep || ""));
  const mark = (agent, model, what, on) => api("/api/agent-models", {agent, model, what, on});
  window.HuoAgents = {notice, listOf, mark, words: T, api, make, button, iconButton, copyLine};

  // ---------------------------------------------------------------- /settings
  const board = document.querySelector("[data-agents-board]");
  if (!board) return;
  const rows = [...board.querySelectorAll("[data-agent-row]")];
  const drawnRow = {};
  function drawRow(row) {
    const one = known[row.dataset.agentRow];
    if (!one) return;
    const stamp = JSON.stringify([one, pressed[one.agent]]);
    if (stamp === drawnRow[one.agent]) return;
    drawnRow[one.agent] = stamp;
    row.dataset.kind = one.kind;
    row.querySelector("[data-version]").textContent = one.version;
    row.querySelector("[data-line]").textContent = one.on ? one.line : T.agv_off;
    const body = row.querySelector("[data-body]"), had = body.contains(document.activeElement);
    body.replaceChildren();
    const now = progress(one, false);
    const wants = one.installed && !active(one) && !(one.wrong || {}).state && (one.kind === "new" || one.kind === "unknown" && !!one.version);
    if (now) body.append(now);
    else if (one.on && one.wrong && one.wrong.state) {           // HX-93: what is wrong comes before a newer version
      const line = make("div", "agent-how"), link = make("a", "small", T.agh_page);
      link.href = one.wrong.page;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      if (one.wrong.command) line.append(copyLine(one.wrong.command));
      if (one.wrong.state !== "signed-out") line.append(link);
      body.append(make("p", "agent-note", (one.wrong.state === "missing" ? "" : one.wrong.title + ". ") + one.wrong.text), line);
    }
    if (wants && !(now && now.matches(".is-busy, .is-open"))) {
      if (one.note) body.append(make("p", "agent-note", one.note));
      const line = make("div", "agent-how");
      if (one.can_update) line.append(button("btn small" + (one.kind === "new" ? "" : " ghost"), T.agv_update, () => press(one.agent)));
      if (one.command) line.append(copyLine(one.command));
      if (line.children.length) body.append(line);
    } else if (now && one.command && one.update && one.update.state === "same") body.append(copyLine(one.command));
    body.hidden = !body.children.length;
    if (had) (body.querySelector("button") || row.querySelector("summary")).focus();
  }
  watching.add({
    draw() {
      rows.forEach(drawRow);
      const all = Object.values(known), when = board.querySelector("[data-agents-when]"), check = board.querySelector("[data-agents-check]");
      const busy = all.some(one => one.checking);
      check.disabled = busy;
      check.classList.toggle("is-busy", busy);
      when.textContent = busy ? "" : (all.find(one => one.checked) || {}).checked || "";
    },
    ended(one) { const row = board.querySelector(`[data-agent-row="${one.agent}"] details.agent-models`); if (row && row.open) fill(row, one.agent); }
  });
  const check = board.querySelector("[data-agents-check]");
  check.hidden = false;
  check.addEventListener("click", async () => {
    check.disabled = true;
    try { take((await api("/api/agent-versions/check", {})).agents); }
    catch (error) { check.disabled = false; board.querySelector("[data-agents-when]").textContent = error.message; }
  });
  ask();

  function count(all) {
    const many = (key, n) => say(T["agm_count" + key + (n === 1 ? "_one" : "")], {n});
    const fav = all.filter(m => m.fav).length, hidden = all.filter(m => m.hidden).length;
    return [many("", all.length), fav ? many("_fav", fav) : "", hidden ? many("_hidden", hidden) : ""].filter(Boolean).join(" · ");
  }
  async function fill(box, agent, focus) {
    const place = box.querySelector("[data-models]");
    let got;
    try { got = await listOf(agent); } catch (error) { place.textContent = error.message; return; }
    const all = got.all, sum = box.querySelector("[data-count]"), list = make("ul", "agent-model-list"), problem = make("p", "warn small");
    problem.setAttribute("role", "alert");
    problem.hidden = true;
    const change = async (model, what, on, back) => {
      problem.hidden = true;
      try { await mark(agent, model, what, on); await fill(box, agent, back); return true; }
      catch (error) { problem.textContent = error.message; problem.hidden = false; return false; }
    };
    sum.textContent = all.length ? count(all) : "";
    place.replaceChildren();
    const filter = make("input", "agent-filter");
    filter.type = "search";
    filter.placeholder = T.agm_filter;
    filter.setAttribute("aria-label", T.agm_filter);
    if (all.length > 10) place.append(filter);
    let group = "";
    for (const m of all) {
      const now = m.hidden ? "hidden" : m.fav ? "fav" : "all";
      if (now !== group && (now !== "all" || group)) {
        const head = make("li", "agent-model-group", now === "hidden" ? T.agm_hidden : now === "fav" ? T.agm_favourites : T.agm_models);
        list.append(head);
      }
      group = now;
      const row = make("li", "agent-model" + (m.hidden ? " is-hidden" : "")), words = make("span", "agent-model-name");
      row.dataset.model = m.id;
      const star = iconButton("star", say(T.agm_fav, {model: m.label}), () => change(m.id, "fav", !m.fav, `[data-model="${CSS.escape(m.id)}"] .agent-star`));
      star.classList.add("agent-star");
      star.setAttribute("aria-pressed", String(m.fav));
      words.append(make("span", "", m.label));
      if (m.label !== m.id) words.append(make("code", "", m.id));
      if (m.own) words.append(make("span", "agent-own", T.agm_own));
      else if (m.new) words.append(make("span", "agent-own is-new", T.agm_new));
      row.append(star, words);
      if (m.own) row.append(iconButton("x", say(T.agm_remove, {model: m.id}), () => change(m.id, "own", false, "[data-add]")));
      else {
        const show = make("label", "set-switch"), box2 = make("input");
        box2.type = "checkbox";
        box2.checked = !m.hidden;
        box2.setAttribute("role", "switch");
        box2.setAttribute("aria-label", say(T.agm_show, {model: m.label}));
        box2.addEventListener("change", async () => { if (!await change(m.id, "hidden", !box2.checked, `[data-model="${CSS.escape(m.id)}"] input`)) box2.checked = !box2.checked; });
        show.append(box2);
        row.append(show);
      }
      list.append(row);
    }
    const none = make("p", "muted small", all.length ? T.agm_none : T.agm_empty);
    none.hidden = !!all.length;
    filter.addEventListener("input", () => {
      const want = filter.value.trim().toLowerCase();
      let shown = 0;
      list.querySelectorAll("li").forEach(li => {
        li.hidden = !!want && (!li.dataset.model || !li.textContent.toLowerCase().includes(want));
        if (!li.hidden && li.dataset.model) shown += 1;
      });
      none.hidden = !!shown;
    });
    const form = make("form", "agent-add"), name = make("input");
    name.placeholder = T.agm_add_hint;
    name.setAttribute("aria-label", T.agm_add);
    name.maxLength = 120;
    name.required = true;
    name.spellcheck = false;
    name.autocapitalize = "none";
    name.dataset.add = "";
    const go = make("button", "btn ghost small", T.agm_add);
    form.append(name, go);
    form.addEventListener("submit", event => { event.preventDefault(); change(name.value.trim(), "own", true, "[data-add]"); });
    place.append(list, none, form, problem);
    if (focus) { const back = place.querySelector(focus); if (back) back.focus(); }
    starts(agent, got);
  }
  board.querySelectorAll("details.agent-models").forEach(box => {
    const agent = box.closest("[data-agent-row]").dataset.agentRow;
    box.addEventListener("toggle", () => { if (box.open && !box.dataset.filled) { box.dataset.filled = "1"; fill(box, agent); } });
  });

  // The three choices: each agent's own models under its name.
  const efforts = {}, catalogs = new Map();
  function syncEffort(form) {
    const select = form.querySelector("[name=choice]"), effort = form.querySelector("[name=effort]");
    if (!effort) return;
    const allowed = efforts[select.value] || [effort.value].filter(Boolean);
    [...effort.options].forEach(o => { o.hidden = o.disabled = !!o.value && !allowed.includes(o.value); });
    effort.hidden = !allowed.length;
    if (effort.selectedOptions[0] && effort.selectedOptions[0].disabled) effort.value = "";
  }
  function starts(agent, got) {
    window.HuoFormModels?.refreshed(agent, got.all.map(m => m.id));
    catalogs.set(agent, got);
    document.querySelectorAll("[data-start-form]").forEach(form => {
      const select = form.querySelector("[name=choice]"), group = select.querySelector(`optgroup[data-agent="${agent}"]`);
      if (!group) return;
      const was = select.value, plain = group.firstElementChild;
      const shown = got.groups.flatMap(g => g.models);
      if (was.startsWith(agent + "|") && was !== agent + "|" && !shown.includes(was.slice(agent.length + 1))) shown.push(was.slice(agent.length + 1));
      group.replaceChildren(plain, ...shown.map(m => new Option(got.labels[m] || m, agent + "|" + m)));
      select.value = was;
      shown.forEach(m => { efforts[agent + "|" + m] = (got.efforts || {})[m] || []; });
      syncEffort(form);
    });
  }
  // Use only the groups offered by this browser's settings, never the unfiltered
  // management list or a saved value that the user has since hidden.
  board.querySelectorAll("[data-start-form]").forEach(form => {
    const select = form.elements.choice, effort = form.elements.effort;
    select.addEventListener("change", () => syncEffort(form));
    window.HuoFormModels?.bind(select, () => {
      const [provider, model] = select.value.split("|");
      const families = [...select.querySelectorAll("optgroup")].map(group => {
        const id = group.dataset.agent, got = catalogs.get(id);
        const row = rows.find(row => row.dataset.agentRow === id);
        return {
          id, label: group.label,
          available: !!row?.dataset.offered && row.querySelector("[name=enabled]").checked,
          models: got ? got.groups.flatMap(g => g.models.map(id => ({
            id, label: got.labels[id], fav: got.fav.includes(id), efforts: got.efforts?.[id],
            metered: group.dataset.agent === "opencode" && !id.startsWith("opencode-go/")
          }))) : []
        };
      });
      return {families, provider, model, effort: effort.value, apply(agent, id, level) {
        // Exactly one autosave for the pair, with the right effort options already enabled.
        select.value = agent + "|" + id;
        syncEffort(form);
        effort.value = level;
        select.dispatchEvent(new Event("change", {bubbles: true}));
      }};
    });
  });
  document.addEventListener("huo:favourite", ({detail}) => {
    const row = rows.find(row => row.dataset.agentRow === detail.agent);
    const box = row?.querySelector("details.agent-models");
    if (box?.open) fill(box, detail.agent);
    else if (box) delete box.dataset.filled;
  });
  const later = window.requestIdleCallback || (run => setTimeout(run, 400));
  later(() => rows.filter(row => row.dataset.offered).forEach(row =>
    listOf(row.dataset.agentRow).then(got => {
      starts(row.dataset.agentRow, got);
      row.querySelector("[data-count]").textContent = got.all.length ? count(got.all) : "";
    }).catch(() => null)));                                    // silent: the choices keep the agents alone
})();
