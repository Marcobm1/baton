// HX-80: write a workflow: its name, what it asks for, and its steps as rows that open in place. What is on the page is
// always the workflow as it would be saved (`flow`): each field writes in it, and what changes its shape draws the rows
// again. What only changes its words (a name, an answer) says it to the other fields (`fresh`) and draws nothing: he is on
// his way to the next one, and the field he presses has to be there. The server says what is wrong with it (`flows.clean`), here and with a text that was pasted.
export function open(kit, root, {flow, id, offers, done}) {
  const {t, make, icon, button, api, tell, doing, upper, KIND} = kit, KINDS = Object.keys(KIND), was = JSON.stringify(flow);
  let opened = new Set(flow.steps.length ? [] : [0]), problems = [], fresh = [];
  const changed = () => JSON.stringify(flow) !== was;
  const box = make("form", "fl-edit"), wrong = make("div", "fl-wrong"), values = make("div", "fl-values"), chain = make("div", "fl-chain-edit"), text = make("details", "fl-text");
  const same = (a, b) => String(a || "").toLowerCase() === String(b || "").toLowerCase(), at = name => flow.steps.findIndex(s => same(s.name, name));

  // ---------------------------------------------------------------- fields
  function field(label, node, cls = "") {
    const holder = make("label", cls, label);
    holder.append(node);
    return holder;
  }
  function input(of, key, {type = "text", after, ...more} = {}) {
    const node = make(type === "area" ? "textarea" : "input");
    if (type !== "area") node.type = type;
    Object.assign(node, more);
    node.value = of[key] ?? "";
    node.addEventListener("input", () => {
      const value = type === "number" ? parseInt(node.value, 10) || 0 : node.value;
      if (value === "" || value === 0) delete of[key]; else of[key] = value;
      after?.();
      summaries();
    });
    node.addEventListener("change", sync);
    fresh.push(() => { if (node !== document.activeElement && node.value !== String(of[key] ?? "")) node.value = of[key] ?? ""; });
    return node;
  }
  const sync = () => { fresh.forEach(run => run()); summaries(); };
  function tick(label, of, key) {
    const node = make("input"), holder = make("label", "fl-tick");
    node.type = "checkbox";
    node.checked = !!of[key];
    node.addEventListener("change", () => { if (node.checked) of[key] = true; else delete of[key]; sync(); });
    holder.append(node, label);
    return holder;
  }
  // `rows()` gives [value, text] for each one and `value()` the one it has: both can change with a name. What it has and is
  // not offered any more stays, to be seen.
  function select(rows, value, run) {
    const node = make("select");
    let was = "";
    const fill = () => {
      const now = value() || "", list = rows(), all = now && !list.some(r => r[0] === now) ? [[now, now], ...list] : list, said = JSON.stringify([all, now]);
      if (said === was) return;
      was = said;
      node.replaceChildren(...all.map(([key, words]) => Object.assign(make("option", "", words), {value: key})));
      node.value = now || all[0]?.[0] || "";
    };
    fill();
    fresh.push(fill);
    node.addEventListener("change", () => { run(node.value); draw(); });
    return node;
  }
  const before = (i, ...kinds) => flow.steps.slice(0, i).filter(s => kinds.includes(s.do) && s.name);
  const project = key => offers.projects.find(p => p.key === key);
  const agentOf = step => { while (step?.go_on) step = flow.steps[at(step.go_on)]; return step; };

  // ---------------------------------------------------------------- one step
  const FIELDS = {
    agent(s, i) {
      const where = select(() => [...before(i, "agent").map(b => ["go:" + b.name, t("f_go_on", {name: b.name})]), ...offers.projects.map(p => ["in:" + p.key, t("f_new_in", {name: p.label})])],
        () => s.go_on ? "go:" + s.go_on : s.project ? "in:" + s.project : "", value => {
          const own = {go: "go_on", in: "project"}[value.slice(0, 2)];
          ["go_on", "project", ...(own === "go_on" ? ["agent", "model", "effort", "asks", "copy"] : [])].forEach(k => delete s[k]);
          s[own] = value.slice(3);
          if (own === "project" && !project(s.project)?.copy) delete s.copy;
        });
      const out = [field(t("f_where"), where, "is-half")];
      if (!s.go_on) {
        const agent = offers.agents.find(a => a.id === s.agent), models = agent?.models || {}, efforts = models[s.model] || [];
        out.push(field(t("f_agent"), select(() => [["", t("f_usual")], ...offers.agents.map(a => [a.id, a.name])], () => s.agent, v => { s.agent = v; delete s.model; delete s.effort; if (!offers.agents.find(a => a.id === v)?.asks.includes(s.asks)) s.asks = "each"; })),
          field(t("f_asks"), select(() => (agent?.asks || ["each", "edits", "full"]).map(a => [a, offers.asks[a]]), () => s.asks || "each", v => { s.asks = v; })));
        if (agent) out.push(field(t("f_model"), select(() => [["", t("f_usual")], ...Object.keys(models).map(m => [m, m])], () => s.model, v => { s.model = v; delete s.effort; }), "is-half"));
        if (efforts.length) out.push(field(t("f_effort"), select(() => [["", t("f_usual")], ...efforts.map(e => [e, e])], () => s.effort, v => { s.effort = v; })));
        if (project(s.project)?.copy) out.push(tick(t("f_copy"), s, "copy"));
      }
      return [...out, words(s, i, "f_text", 8000), limit(s)];
    },
    command(s, i) {
      const folders = () => [...before(i, "agent").map(b => ["at:" + b.name, t("f_in_step", {name: b.name})]), ...offers.projects.map(p => ["in:" + p.key, t("f_in", {name: p.label})])];
      const where = select(folders, () => s.in ? "at:" + s.in : s.project ? "in:" + s.project : "", v => { delete s.in; delete s.project; s[v.startsWith("at:") ? "in" : "project"] = v.slice(3); });
      const names = project(s.in ? agentOf(flow.steps[at(s.in)])?.project : s.project)?.commands || [];
      const out = [field(t("f_where"), where, "is-half"), field(t("f_command"), select(() => [["", "—"], ...names.map(n => [n, n])], () => s.command, v => { s.command = v; if (!s.name && v) s.name = free(v.replace(/[^\p{L}\p{N}_ -]+/gu, " ").trim().slice(0, 36) || t("k_command")); })), limit(s)];
      if (!names.length) out.push(make("p", "rt-hint warn", t("f_no_commands")));
      if (!offers.terminal) out.push(make("p", "rt-hint warn", t("f_no_terminal")));
      return out;
    },
    ask(s, i) {
      const choices = make("div", "fl-values");
      s.choices ||= ["", ""];
      s.choices.forEach((_, n) => {
        const one = make("div", "fl-bar"), node = input(s.choices, n, {maxLength: 60});
        node.addEventListener("input", () => { s.choices[n] = node.value; });        // an empty one stays in its place
        node.setAttribute("aria-label", t("f_choice", {n: n + 1}));
        node.placeholder = t("f_choice", {n: n + 1});
        node.style.flex = "1";
        one.append(node);
        if (s.choices.length > 2) one.append(round("x", t("remove"), () => { s.choices.splice(n, 1); draw(); }));
        choices.append(one);
      });
      if (s.choices.length < 5) choices.append(add(t("f_choice", {n: s.choices.length + 1}), () => { s.choices.push(""); draw(); }));
      const group = make("div", "is-wide");
      group.append(make("span", "fl-label", t("f_choices")), choices);
      // With a time limit, it asks what happens then.
      const late = field(t("f_late"), select(() => [["stop", t("f_stop")], ...s.choices.filter(Boolean).map(c => [c, c])], () => s.late || "stop", v => { s.late = v; }), "is-half");
      const timed = () => { late.hidden = !s.minutes; if (s.minutes) s.late ||= "stop"; else delete s.late; };
      timed();
      return [words(s, i, "f_question", 8000), group, tick(t("f_note"), s, "note"), limit(s, 43200, timed), late];
    },
    if(s, i) {
      const looks = before(i, "agent", "command", "ask");
      if (!looks.length) return [make("p", "rt-hint warn is-wide", t("no_steps"))];
      s.of ||= looks.at(-1).name;
      const of = flow.steps[at(s.of)], kinds = {ask: ["choice", "contains"], command: ["exit", "contains"]}[of?.do] || ["contains"];
      if (!kinds.includes(s.is)) { s.is = kinds[0]; s.value = {choice: of.choices?.[0], exit: "0"}[s.is] || ""; }
      const value = s.is === "choice" ? select(() => (flow.steps[at(s.of)]?.choices || []).filter(Boolean).map(c => [c, c]), () => s.value, v => { s.value = v; }) : input(s, "value", {maxLength: 200});
      value.setAttribute("aria-label", t("i_" + s.is));
      return [field(t("f_of"), select(() => looks.map(l => [l.name, l.name]), () => s.of, v => { s.of = v; delete s.is; })), field(t("f_is"), select(() => kinds.map(k => [k, t("i_" + k)]), () => s.is, v => { s.is = v; s.value = v === "exit" ? "0" : v === "choice" ? of.choices[0] : ""; })),
        field("\u00a0", value, "is-half"), ...way(s, i, "then"), ...way(s, i, "else")];
    },
    wait(s) {
      return [field(t("f_wait"), input(s, "minutes", {type: "number", min: 1, max: 43200, after: () => { delete s.until; }})), field(t("f_until"), input(s, "until", {type: "time", after: () => { delete s.minutes; }}))];
    },
    stop(s, i) { return [words(s, i, "f_why", 500)]; },
  };
  function way(s, i, side) {
    s[side] ||= side === "then" ? "go" : "stop";
    const now = s[side], again = typeof now === "object" && "repeat" in now, named = list => list.filter(x => x.name);
    const rows = () => [["go", t("a_go")], ["stop", t("a_stop")], ...named(flow.steps.slice(i + 1)).map(x => ["to:" + x.name, t("a_to", {name: x.name})]), ...named(flow.steps.slice(0, i)).map(x => ["re:" + x.name, t("a_repeat", {name: x.name})])];
    const out = [field(t("f_" + side), select(rows, () => typeof now === "string" ? now : again ? "re:" + now.repeat : "to:" + now.to,
      v => { s[side] = v.startsWith("to:") ? {to: v.slice(3)} : v.startsWith("re:") ? {repeat: v.slice(3), times: now.times || 2} : v; }), again ? "" : "is-half")];
    if (again) out.push(field(t("f_times"), input(now, "times", {type: "number", min: 1, max: 10})));
    return out;
  }
  const limit = (s, most = 1440, after) => field(t("f_minutes"), input(s, "minutes", {type: "number", min: 1, max: most, placeholder: t("f_none"), after}));
  // A text, with what can be put in it: a press writes the name where he is.
  function words(s, i, label, most) {
    const holder = make("div", "is-wide"), area = input(s, "text", {type: "area", maxLength: most}), put = make("div", "fl-put");
    let was = "";
    const offer = () => {
      const names = [...flow.start.filter(v => v.name).map(v => "start." + v.name), ...before(i, "agent", "command", "ask").flatMap(b => b.do === "command" ? [b.name, b.name + ".exit"] : b.do === "ask" && b.note ? [b.name, b.name + ".note"] : [b.name])];
      if (names.join() === was) return;
      was = names.join();
      put.replaceChildren(...(names.length ? [make("span", "", t("f_put"))] : []), ...names.map(name => button(name, () => {
        area.setRangeText(`{{${name}}}`, area.selectionStart, area.selectionEnd, "end");
        area.dispatchEvent(new Event("input"));
        area.focus();
      }, {cls: ""})));
    };
    offer();
    fresh.push(offer);
    holder.append(field(t(label), area), put);
    return holder;
  }
  const round = (mark, label, run, off = false) => { const node = button("", run, {cls: "fl-round", mark, label}); node.disabled = off; return node; };
  const add = (label, run) => button(label, run, {mark: "plus"});

  // What a closed row says.
  function summary(s) {
    const label = key => project(key)?.label || key || "";
    if (s.do === "command") return t("y_command", {command: s.command || "—", where: s.in || label(s.project)});
    if (s.do === "if") return s.is ? t("y_if", {of: s.of, is: t("i_" + s.is), value: s.value || ""}) : "";
    if (s.do === "wait") return s.until ? t("y_until", {time: s.until}) : s.minutes ? t("y_minutes", {n: s.minutes}) : "";
    if (s.do === "ask") return (s.choices || []).filter(Boolean).join(" / ");
    return [s.do === "agent" ? s.go_on || label(s.project) : "", (s.text || "").replace(/\s+/g, " ").slice(0, 140)].filter(Boolean).join(" · ");
  }
  function summaries() {
    chain.querySelectorAll(".fl-step").forEach((row, i) => {
      row.querySelector(".fl-step-name > span").textContent = flow.steps[i].name || t("k_" + flow.steps[i].do);
      row.querySelector(".fl-step-name > small").textContent = summary(flow.steps[i]);
    });
  }

  // ---------------------------------------------------------------- the steps
  // Another name goes wherever the old one was.
  function rename(i, name) {
    const old = flow.steps[i].name;
    if (!old || !name || same(old, name)) return;
    const word = text => text.replace(/\{\{\s*([^{}]*?)\s*\}\}/g, (all, said) => { const [first, ...rest] = said.split("."); return same(first, old) ? `{{${[name, ...rest].join(".")}}}` : all; });
    flow.steps.forEach(s => [s, s.then, s.else].forEach(part => {
      if (!part || typeof part !== "object") return;
      ["go_on", "in", "of", "to", "repeat"].forEach(key => { if (same(part[key], old)) part[key] = name; });
      if (part.text) part.text = word(part.text);
    }));
  }
  function free(name) {
    let out = name, n = 2;
    while (at(out) >= 0) out = `${name} ${n++}`;
    return out;
  }
  function move(i, by) {
    const to = i + by;
    if (to < 0 || to >= flow.steps.length) return;
    flow.steps.splice(to, 0, ...flow.steps.splice(i, 1));
    opened = new Set(Array.from(opened, n => n === i ? to : n === to ? i : n));
    problems = [];
    draw();
    chain.querySelectorAll(".fl-step-name")[to]?.focus();
  }
  function step(s, i) {
    const row = make("section", "fl-step"), head = make("div", "fl-step-head"), name = button("", () => { if (opened.has(i)) opened.delete(i); else opened.add(i); draw(); chain.querySelectorAll(".fl-step-name")[i].focus(); }, {cls: "fl-step-name"});
    const mine = problems.filter(p => p.step === i), is = opened.has(i);
    name.append(make("b", "", i + 1), icon(KIND[s.do]), make("span"), make("small"));
    name.setAttribute("aria-expanded", String(is));
    head.append(name, round("up", t("up"), () => move(i, -1), i === 0), round("down", t("down"), () => move(i, 1), i === flow.steps.length - 1),
      round("x", t("remove"), () => { flow.steps.splice(i, 1); opened = new Set(Array.from(opened).filter(n => n !== i).map(n => n > i ? n - 1 : n)); problems = []; draw(); }));
    row.append(head);
    row.setAttribute("aria-label", `${i + 1}. ${t("k_" + s.do)}`);
    row.classList.toggle("is-wrong", !!mine.length);
    // The same press that goes to the conversation above or below (baton/keys.py) takes the step there.
    row.addEventListener("keydown", event => {
      const by = window.HuoKey.is(event, "up") ? -1 : window.HuoKey.is(event, "down") ? 1 : 0;
      if (by) { event.preventDefault(); move(i, by); }
    });
    if (is) {
      const body = make("div", "fl-step-body"), called = make("input");
      called.value = s.name || "";
      called.maxLength = 40;
      called.addEventListener("change", () => { rename(i, called.value.trim()); s.name = called.value.trim(); sync(); });
      body.append(...mine.map(p => make("p", "rt-hint warn is-wide", p.text)), field(t("f_name"), called, "is-half"), ...FIELDS[s.do](s, i));
      row.append(body);
    }
    return row;
  }
  function draw() {
    const on = document.activeElement, back = box.contains(on) && Array.from(box.querySelectorAll("input, select, textarea, button")).indexOf(on);
    fresh = [];
    const bar = make("div", "fl-add"), more = button(t("add"), () => window.HuoMenu.open(more, t("add"), KINDS.map(kind => ({text: t("k_" + kind), icon: KIND[kind], run: () => {
      const last = [...flow.steps].reverse().find(s => s.do === "agent");
      const fresh = {name: free(t("k_" + kind)), do: kind};
      if (kind === "agent" || kind === "command") Object.assign(fresh, last ? {[kind === "agent" ? "go_on" : "in"]: last.name} : {project: offers.projects[0]?.key || ""}, kind === "agent" && !last ? {asks: "each"} : {});
      flow.steps.push(fresh);
      opened = new Set([flow.steps.length - 1]);
      draw();
      chain.querySelector(".fl-step:last-of-type .fl-step-body input")?.select();
    }}))), {mark: "plus"});
    more.setAttribute("aria-haspopup", "menu");
    more.disabled = flow.steps.length >= 20;
    bar.append(more);
    chain.replaceChildren(...flow.steps.map(step), bar);
    summaries();
    asked();
    said();
    if (back !== false && back >= 0 && !box.contains(document.activeElement)) box.querySelectorAll("input, select, textarea, button")[back]?.focus({preventScroll: true});
  }
  function asked() {
    values.replaceChildren(make("span", "fl-label", t("ask_for")), ...flow.start.map((v, i) => {
      const row = make("div", "fl-value");
      const cells = [input(v, "name", {maxLength: 30}), input(v, "label", {maxLength: 120}), input(v, "default", {maxLength: 8000})];
      ["v_name", "v_label", "v_default"].forEach((key, n) => { cells[n].placeholder = t(key); cells[n].setAttribute("aria-label", t(key)); });
      row.append(...cells, round("x", t("remove"), () => { flow.start.splice(i, 1); draw(); }));
      return row;
    }), ...(flow.start.length < 10 ? [add(t("add_value"), () => { flow.start.push({name: ""}); draw(); values.querySelectorAll(".fl-value input")[flow.start.length * 3 - 3].focus(); })] : []));
  }
  function said() {
    wrong.hidden = !problems.length;
    if (!problems.length) return;
    const list = make("ul");
    problems.forEach(p => {
      const item = make("li");
      if (p.step === null) item.textContent = p.text;
      else item.append(button(`${p.step + 1}. ${p.name}`, () => { opened.add(p.step); draw(); chain.querySelectorAll(".fl-step-name")[p.step]?.focus(); }, {cls: ""}), ": " + p.text);
      list.append(item);
    });
    wrong.replaceChildren(make("strong", "", t("wrong")), list);
  }
  function show(found) {
    problems = found;
    found.forEach(p => { if (p.step !== null) opened.add(p.step); });
    draw();
    if (found.length) { wrong.scrollIntoView({block: "nearest"}); wrong.focus({preventScroll: true}); }
  }

  // ---------------------------------------------------------------- the whole
  const top = make("div", "fl-top"), name = field(t("name"), input(flow, "name", {maxLength: 80})), many = field(t("at_once"), input(flow, "at_once", {type: "number", min: 1, max: 5}));
  many.append(make("span", "rt-hint", t("at_once_hint")));
  top.append(name, many);
  const paper = make("textarea"), tools = make("div", "fl-bar");
  paper.setAttribute("aria-label", t("as_text"));
  paper.spellcheck = false;
  text.append(make("summary", "", t("as_text")), make("p", "rt-hint", t("text_hint")), paper, tools);
  tools.append(button(t("use_text"), doing(async () => {
    const got = await api("/read", {text: paper.value});
    if (got.flow) {                                          // what he sees is what came, with what is wrong said in its place
      Object.keys(flow).forEach(k => delete flow[k]);
      Object.assign(flow, got.flow);
      top.querySelectorAll("input").forEach((node, i) => { node.value = [flow.name, flow.at_once][i]; });
      opened = new Set();
    }
    show(got.problems);
    if (!got.problems.length) chain.scrollIntoView({block: "nearest"});
  })), button(t("copy_text"), () => window.BatonNotify.copyAndTell(paper.value), {mark: "copy"}));
  text.addEventListener("toggle", doing(async () => { if (text.open && flow.steps.length) paper.value = (await api("/read", {flow})).text || JSON.stringify(flow, null, 2); }));

  const bar = make("div", "fl-bar"), save = button(t("save"), () => {}, {cls: "btn"});
  save.type = "submit";
  bar.append(save, button(t("cancel"), () => { if (leave()) done(false); }));
  wrong.setAttribute("role", "alert");
  wrong.tabIndex = -1;
  box.append(make("h3", "", t(id ? "edit_title" : "new_title")), wrong, top, values, chain, text, bar);
  box.noValidate = true;
  box.addEventListener("submit", async event => {
    event.preventDefault();
    save.disabled = true;
    await doing(async () => {
      const got = await api("", {flow, id});
      if (got.problems) return show(got.problems);
      asks = false;
      await done(true);
    })();
    save.disabled = false;
  });
  let asks = true;
  const leave = () => {
    if (asks && changed() && !window.confirm(t("lose"))) return false;
    asks = false;
    window.removeEventListener("beforeunload", stay);
    return true;
  };
  const stay = event => { if (asks && changed()) event.preventDefault(); };
  window.addEventListener("beforeunload", stay);
  root.replaceChildren(box);
  draw();
  if (!id) name.querySelector("input").focus();
  return {leave};
}
