// HX-69: his MCP servers in /settings: the list with a switch in each, the dialog that adds or changes one, as T3 Code's
// "Add an MCP server", a try that lists its tools, and the ones his agents have of their own. Loaded by settings.js when
// that section opens. Names, commands and what a server says come from outside: always set as text.
const here = new URL(import.meta.url), csrf = document.querySelector('meta[name="huo-csrf"]').content, AT = "/api/mcp-servers";
const {make, press, field, input, problem, look} = await import(new URL("projects.js" + here.search, here).href);
const [T] = await Promise.all([fetch(AT + "/words" + here.search).then(r => r.json()), look()]);
const t = (key, words = {}) => (T[key] || key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
const icon = name => window.HuoIcon.el(name), told = (text, kind = "ok") => window.BatonNotify.toast(text, {kind});
let root = null, data = {servers: [], projects: [], agents: []}, box = null, turn = 0;

async function call(path, what) {
  const response = await fetch(AT + path, what === undefined ? {cache: "no-store"} : {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(what)});
  const got = await response.json().catch(() => ({}));       // silent: the status says it
  if (!response.ok) throw Object.assign(new Error(typeof got.detail === "string" ? got.detail : t("failed")), {field: got.field || ""});
  return got;
}
const summary = one => one.kind === "program" ? [one.command, ...one.args].join(" ") : one.url;
const small = (tag, text) => make(tag, "mcp-small", text);

// ------------------------------------------------------------------ the list
function reach(one) {
  const agents = one.agents ? one.agents.map(a => data.agents.find(x => x.agent === a)?.name || a).join(", ") : t("all_agents");
  const projects = !one.projects ? "" : one.projects.length === 1 ? data.projects.find(p => p.key === one.projects[0])?.name || one.projects[0] : t("projects_n", {n: one.projects.length});
  return [agents, projects, one.unasked && t("unasked_short")].filter(Boolean).join(" · ");
}
function row(one) {
  const open = press("mcp-open", () => edit(one, open), icon(one.kind === "program" ? "terminal" : "globe"),
    make("span", "mcp-text", make("strong", "", one.name), make("code", "", summary(one)), small("small", reach(one)),
      one.missing.length ? make("small", "mcp-small mcp-missing", t("missing", {name: one.missing.join(", ")})) : null));
  const on = make("input");
  open.setAttribute("aria-label", `${t("edit", {name: one.name})}. ${summary(one)}. ${reach(one)}`);
  Object.assign(on, {type: "checkbox", checked: one.on});
  on.setAttribute("role", "switch");
  on.setAttribute("aria-label", t("on", {name: one.name}));
  on.addEventListener("change", async () => {
    try { take(await call("/switch", {id: one.id, on: on.checked}), `[data-id="${one.id}"] input`); }
    catch (error) { on.checked = !on.checked; told(error.message, "bad"); }
  });
  const line = make("li", one.on ? "" : "is-off", open, make("label", "set-switch", on));
  line.dataset.id = one.id;
  return line;
}
function draw() {
  root.querySelector("[data-mcp-list]").replaceChildren(...(data.servers.length ? data.servers.map(row) : [make("li", "mcp-note", t("none"))]));
}
function take(got, focus) {
  data = got;
  draw();
  found.draw?.();
  if (focus) root.querySelector(focus)?.focus();
}

// What his agents have and is not here: by its name or by what it runs.
const found = {rows: null, draw: null};
found.draw = () => {
  if (!found.rows) return;
  const names = new Set(data.servers.map(s => s.name)), same = new Set(data.servers.map(summary));
  const left = found.rows.filter(one => !names.has(one.name) && !same.has(summary(one)));
  root.querySelector("[data-mcp-found]").replaceChildren(...(left.length ? left.map(one => {
    const add = press("btn ghost small", () => edit(null, add, one), t("bring"));
    add.setAttribute("aria-label", t("bring_name", {name: one.was}));
    return make("li", "", make("span", "mcp-open is-still", icon(one.kind === "program" ? "terminal" : "globe"),
      make("span", "mcp-text", make("strong", "", one.was), make("code", "", summary(one)), small("small", one.sse ? t("found_sse") : one.agents.join(", ")))), add);
  }) : [make("li", "mcp-note", t("found_none"))]));
};

// ------------------------------------------------------------------ the dialog
function build() {
  const title = make("h2", "cp-title"), shut = press("cp-icon", () => box.close(), icon("x"));
  box = make("dialog", "cp mcp");
  title.id = "mcp-title";
  shut.title = t("close");
  shut.setAttribute("aria-label", shut.title);
  box.setAttribute("aria-labelledby", title.id);
  const form = make("form", "cp-body"), foot = make("div", "cp-foot");
  form.id = "mcp-form";
  form.noValidate = true;
  box.append(make("header", "cp-head", title, shut), form, foot);
  box.addEventListener("click", event => { if (event.target === box) box.close(); });
  box.addEventListener("close", () => { turn++; form.replaceChildren(); foot.replaceChildren(); });      // what he wrote does not stay in the page
  document.body.append(box);
}
let fields = 0;
function choice(name, options, value, change) {
  const group = make("div", "st-choice");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", name);
  group.append(...options.map(([key, text]) => {
    const node = press("", () => { mark(key); change(key); }, text);
    node.dataset.key = key;
    return node;
  }));
  const mark = key => { for (const node of group.children) node.setAttribute("aria-pressed", String(node.dataset.key === key)); };
  mark(value);
  group.mark = mark;
  return group;
}
// All of them, or the ones he ticks.
function some(name, everything, options, value) {
  const list = make("div", "mcp-some"), all = make("input"), ticks = options.map(([key, text]) => {
    const tick = make("input");
    Object.assign(tick, {type: "checkbox", value: key, checked: !value || value.includes(key)});
    return tick;
  });
  Object.assign(all, {type: "checkbox", checked: !value});
  const show = () => { list.hidden = all.checked; };
  list.append(...options.map(([, text], n) => make("label", "cp-check", ticks[n], make("span", "", text))));
  all.addEventListener("change", () => { if (all.checked) ticks.forEach(tick => { tick.checked = true; }); show(); });
  show();
  const node = make("fieldset", "mcp-set", make("legend", "cp-label", name), make("label", "cp-check", all, make("span", "", everything)), list);
  node.read = () => all.checked ? null : ticks.filter(tick => tick.checked).map(tick => tick.value);
  return node;
}

/* `one`: the server he changes, or null for a new one. `draft`: what fills in the form of a new one. */
function edit(one, from, draft) {
  if (!box) build();
  const mine = ++turn, form = box.querySelector("form"), foot = box.querySelector(".cp-foot"), begin = one || draft || {};
  const seen = () => mine === turn && box.open;
  let kind = begin.kind || "program", rows = [];
  box.querySelector("h2").textContent = one ? t("edit", {name: one.name}) : t("add");

  const name = input(begin.name, {maxLength: 48, placeholder: "github"}), command = input(begin.command, {maxLength: 2000, placeholder: "npx"}), url = input(begin.url, {maxLength: 2000, placeholder: "https://", inputMode: "url"});
  const args = make("textarea", "mcp-args");
  Object.assign(args, {rows: 3, value: (begin.args || []).join("\n"), spellcheck: false});
  args.autocapitalize = "none";
  const values = make("div", "mcp-values"), head = make("span", "cp-label"), more = press("btn ghost small", () => { value({}).focus(); }, icon("plus"), make("span"));
  const wrong = problem(), said = make("p", "cp-note"), result = make("div", "mcp-result"), warn = make("p", "cp-note mcp-warn");
  said.hidden = true;
  result.setAttribute("role", "status");
  result.hidden = true;

  function value({name: called = "", value: text = "", saved = "", ask = false}) {
    const key = input(called, {maxLength: 128, placeholder: kind === "program" ? "API_KEY" : "Authorization"}), hidden = !/^(?:(?:Bearer|Basic|Token) )?\$\{[^}]*\}$/.test(text);
    const what = input(text, {maxLength: 8000, type: hidden ? "password" : "text", placeholder: saved ? t("value_kept") : t("value"), autocomplete: "new-password"});
    const drop = press("cp-icon", () => { rows = rows.filter(r => r !== line); line.remove(); more.focus(); }, icon("x")), line = make("div", "mcp-value", key, what, drop);
    const label = () => {
      key.setAttribute("aria-label", t(kind === "program" ? "env_name" : "header_name"));
      what.setAttribute("aria-label", t("value_of", {name: key.value || "…"}));
      drop.title = t("drop", {name: key.value || "…"});
      drop.setAttribute("aria-label", drop.title);
    };
    // A reference can be read while he writes it; anything else, not even by who looks over his shoulder.
    what.addEventListener("input", () => { what.type = what.value.startsWith("$") || /^(Bearer|Basic|Token) \$/.test(what.value) ? "text" : "password"; });
    key.addEventListener("input", label);
    line.read = () => ({name: key.value.trim(), ...(what.value ? {value: what.value} : saved ? {keep: saved} : {})});
    line.focus = () => (ask ? what : key).focus();
    label();
    rows.push(line);
    values.append(line);
    return line;
  }
  function kinds() {
    const program = kind === "program";
    parts.command.hidden = parts.args.hidden = !program;
    parts.url.hidden = program;
    head.textContent = t(program ? "env" : "headers");
    more.lastChild.textContent = t(program ? "add_env" : "add_header");
    warn.replaceChildren(icon(program ? "warn" : "globe"), t(program ? "runs" : "goes"));
    for (const line of rows) line.firstChild.placeholder = program ? "API_KEY" : "Authorization";
  }
  function fill(next) {
    kind = next.kind;
    way.mark(kind);
    name.value = next.name;
    command.value = next.command;
    args.value = next.args.join("\n");
    url.value = next.url;
    rows.forEach(line => line.remove());
    rows = [];
    const asks = next.asks || [];
    next.values.forEach(v => value({...v, ask: asks.includes(v.name)}));
    said.replaceChildren(...[next.sse && t("sse"), asks.length && t("again", {names: asks.join(", ")}), next.dropped?.length && t("dropped", {names: next.dropped.join(", ")})]
      .filter(Boolean).flatMap((text, n) => n ? [make("br"), text] : [text]));
    said.hidden = !said.childNodes.length;
    kinds();
  }

  const way = choice(t("kind"), [["program", t("program")], ["address", t("address")]], kind, next => { kind = next; kinds(); });
  const agents = some(t("who"), t("all_agents"), data.agents.map(a => [a.agent, a.name]), begin.agents && one ? one.agents : null);
  const known = data.projects.map(p => [p.key, p.name]), gone = (one?.projects || []).filter(key => !data.projects.some(p => p.key === key));
  const projects = some(t("which"), t("all_projects"), [...known, ...gone.map(key => [key, key])], one?.projects || null);
  const unasked = make("input");
  Object.assign(unasked, {type: "checkbox", checked: !!one?.unasked});
  unasked.setAttribute("role", "switch");
  const parts = {name: field(t("name"), name), command: field(t("command"), command), args: field(t("args"), args), url: field(t("address"), url)};

  // A piece of configuration, from the instructions of the server.
  const paste = make("textarea", "mcp-args"), pasted = make("div", "mcp-pasted"), drawer = make("details", "mcp-paste", make("summary", "", t("paste")), make("div", "", make("p", "cp-note", t("paste_hint")), paste, pasted));
  Object.assign(paste, {rows: 5, spellcheck: false, placeholder: '{"mcpServers": {"github": {"url": "https://…"}}}'});
  paste.setAttribute("aria-label", t("paste"));
  let asked = 0, wait = 0;
  paste.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(read, 300); });
  async function read() {
    const mineToo = ++asked;
    pasted.replaceChildren();
    if (!paste.value.trim()) return;
    try {
      const got = (await call("/read", {text: paste.value})).servers;
      if (!seen() || mineToo !== asked) return;
      const use = next => { fill(next); if (got.length === 1) { drawer.open = false; paste.value = ""; } (next.asks.length ? values : parts.name).querySelector("input").focus(); };
      if (got.length === 1) use(got[0]);
      else pasted.append(make("p", "cp-note", t("paste_many")), make("div", "cp-ask-buttons", ...got.map(next => press("btn ghost small", () => use(next), next.was || next.name))));
    } catch (error) {
      if (seen() && mineToo === asked) { const no = problem(); no.say(error.message); pasted.append(no); }
    }
  }

  const written = () => ({...(one ? {id: one.id} : {}), name: name.value.trim(), kind, command: command.value, args: args.value.split("\n").map(a => a.trim()).filter(Boolean), url: url.value,
    values: rows.map(line => line.read()).filter(v => v.name || v.value), agents: agents.read(), projects: projects.read(), unasked: unasked.checked, on: one ? one.on : true});
  // What is wrong goes beside what has it.
  function refuse(error) {
    const [what, n] = error.field.split(":"), full = rows.filter(line => { const v = line.read(); return v.name || v.value; });
    const place = what === "value" ? full[n] : {agents, projects}[what] || parts[what], control = place?.querySelector(what === "value" && place.read().name ? "input + input" : "input, textarea");
    wrong.say(error.message);
    if (!place) { form.append(wrong); wrong.scrollIntoView({block: "nearest"}); return; }
    place.after(wrong);
    if (control) { control.setAttribute("aria-invalid", "true"); wrong.id = `mcp-wrong-${++fields}`; control.setAttribute("aria-describedby", wrong.id); control.focus(); }
  }
  function clean() {
    wrong.say("");
    for (const node of form.querySelectorAll("[aria-invalid]")) { node.removeAttribute("aria-invalid"); node.removeAttribute("aria-describedby"); }
  }
  async function busy(button, act) {
    if (button.disabled) return;
    clean();
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    try { await act(); } catch (error) { if (seen()) refuse(error); else told(error.message, "bad"); }
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
  const save = make("button", "btn", t("save")), attempt = press("btn ghost", () => busy(attempt, async () => {
    result.hidden = false;
    result.replaceChildren(make("p", "cp-note", t("trying")));
    let got;
    try { got = await call("/try", written()); } catch (error) { result.hidden = true; throw error; }
    if (!seen()) return;
    result.replaceChildren(...outcome(got));
    result.scrollIntoView({block: "nearest"});
  }), icon("play"), t("try"));
  const remove = one ? press("btn ghost mcp-remove", () => {
    if (!remove.dataset.sure) {                              // the second press removes it
      remove.dataset.sure = "1";
      remove.textContent = t("remove_sure");
      setTimeout(() => { delete remove.dataset.sure; remove.textContent = t("remove"); }, 5000);
      return;
    }
    busy(remove, async () => { const got = await call("/remove", {id: one.id}); box.close(); take(got, "[data-mcp-add]"); told(t("removed", {name: one.name})); });
  }, t("remove")) : null;
  save.type = "submit";                    // Enter in any field presses it
  save.setAttribute("form", form.id);
  form.onsubmit = event => {
    event.preventDefault();
    busy(save, async () => {
      const got = await call("", written()), called = got.servers.find(s => s.id === got.id)?.name || name.value;
      if (seen()) box.close();
      take(got, `[data-id="${got.id}"] .mcp-open`);
      told(t("saved", {name: called}));
    });
  };

  const switched = make("label", "cp-toggle", make("span", "", t("unasked"), make("small", "", t("unasked_hint"))), unasked);
  form.replaceChildren(...[one || draft ? null : drawer, said, parts.name, way, parts.command, parts.args, parts.url,
    make("div", "cp-field", make("div", "mcp-head", head, more), values, small("p", t("values_hint"))), warn, agents, data.projects.length || gone.length ? projects : null, switched, wrong, result].filter(Boolean));
  foot.replaceChildren(...[remove, attempt, save].filter(Boolean));
  if (draft) fill(draft);
  else { (one?.values || []).forEach(v => value({...v, saved: v.value ? "" : v.name})); kinds(); }
  if (!box.open) {
    box.showModal();
    box.addEventListener("close", () => { if (!document.activeElement || document.activeElement === document.body) from?.isConnected && from.focus({preventScroll: true}); }, {once: true});
  }
  form.scrollTop = 0;
  (one ? kind === "program" ? command : url : draft?.asks.length ? rows.find(line => draft.asks.includes(line.read().name)) : name).focus();
}
function outcome(got) {
  if (got.failed) {
    const no = problem();
    no.say(got.failed);
    return [no, ...(got.what ? [make("pre", "mcp-said", got.what)] : [])];
  }
  if (!got.tools.length) return [make("p", "mcp-good", icon("check"), t("tools_none"))];
  const list = make("dl", "mcp-tools", ...got.tools.flatMap(one => [make("dt", "", one.name), make("dd", "", one.about)]));
  return [make("p", "mcp-good", icon("check"), [t("works"), got.name && [got.name, got.version].filter(Boolean).join(" ")].filter(Boolean).join(" ")),
    make("h3", "cp-label", got.tools.length === 1 ? t("tools_one") : t("tools", {n: got.tools.length + got.more})), list, ...(got.more ? [make("p", "cp-note", t("tools_more", {n: got.more}))] : [])];
}

export async function mount(node) {
  root = node;
  const add = root.querySelector("[data-mcp-add]");
  add.addEventListener("click", () => edit(null, add));
  try { take(await call("")); add.disabled = false; }
  catch (error) { root.querySelector("[data-mcp-list]").replaceChildren(make("li", "mcp-note is-bad", error.message)); }
  try { found.rows = (await call("/found")).found; found.draw(); }
  catch (error) { root.querySelector("[data-mcp-found]").replaceChildren(make("li", "mcp-note is-bad", error.message)); }
}
