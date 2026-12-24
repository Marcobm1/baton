// HX-120: the helpers an agent recommends, each as a card with "Create". The server reads the block of the answer
// (baton/aide_cards.py) and says what each card is, so what he reads here is what is made. Nothing is made without his press.
const at = new URL(import.meta.url), use = name => import(new URL(name + at.search, at).href);
const {make, icon, face, button, field, choose, named, words} = await use("aide-parts.js"), {change} = await use("aide-change.js");

async function ask(path, body, csrf) {
  const response = await fetch("/api/aide-cards" + path, {method: "POST", credentials: "same-origin", body: JSON.stringify(body), headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}});
  const got = await response.json().catch(() => ({}));        // silent: the status says it failed
  if (!response.ok) throw new Error(typeof got.detail === "string" ? got.detail : "HTTP " + response.status);
  return got;
}

// `found`: what `BatonChat.splitHelpers` took out of the answer. Drawn again with every piece of it, so what is there stays.
export function draw(holder, found, how) {
  const text = found.blocks.join("\n\n");
  if (holder.drawn === text) return;
  holder.drawn = text;
  if (!holder.children.length) {
    const wait = make("p", "hp-c-wait", how.coming);
    wait.prepend(icon("circle-dashed"));
    holder.replaceChildren(wait);
  }
  if (!text) return;
  const from = {thread: how.thread(), text};
  const fill = () => ask("", from, how.csrf).then(got => {
    if (holder.drawn !== text) return;
    const t = words(got.texts);
    holder.setAttribute("aria-label", t("c_title"));
    holder.replaceChildren(...got.changes.map(one => change(one, t, (path, body) => ask("/change" + path, {...from, ...body}, how.csrf), again)), ...got.cards.map(one => card(one, got, t, {...how, from})));
  }, error => {
    if (holder.drawn !== text) return;
    holder.replaceChildren(make("p", "hp-c-wrong", error.message), make("pre", "hp-c-raw", text));
  });
  // HX-134: one that was undone is a change again, worked out with what the helper has now.
  const again = hash => fill().then(() => holder.querySelector(`[data-change="${hash}"] [data-key="act"]`)?.focus({preventScroll: true}));
  fill();
}

function card(one, got, t, how) {
  const box = make("article", "hp-card"), was = {name: one.name, folder: one.folder, job: one.job}, now = {...was}, does = () => one.plans.map(its => ({n: its.n, at: [...its.at]}));
  // HX-123: what it would do by itself comes ticked only when his own words asked for it (`got.on`).
  let writing = false, whole = false, wrong = "", times = does();
  const on = new Set(got.on ? times.map(its => its.n) : []);
  box.dataset.card = one.hash;

  function link(text, href, cls) {
    const node = make("a", cls, text);
    node.href = href;
    return node;
  }
  function projects(cls) {
    const list = choose([...(now.folder ? [] : [["", t("c_pick")]]), ...got.projects.map(p => [p.key, named(p.label)])], now.folder, value => { now.folder = value; });
    list.className = cls;
    list.setAttribute("aria-label", t("f_project"));
    return list;
  }
  function head() {
    const top = make("header", "hp-card-top"), tile = make("span", "hp-tile"), who = make("div");
    tile.append(face(one.icon));
    who.append(make("h4", "", one.made ? one.made.name : now.name));
    if (one.made || writing) { if (!writing) who.append(make("p", "", named(got.projects.find(p => p.key === now.folder)?.label || one.folder_label))); }
    else who.append(one.folder ? make("p", "", named(got.projects.find(p => p.key === now.folder)?.label || one.folder_label)) : projects("hp-card-pick"));
    top.append(tile, who);
    if (one.made) {
      const said = make("span", "hp-card-made", t("c_made"));
      said.setAttribute("role", "status");
      said.prepend(icon("circle-check"));
      top.append(said);
    }
    return top;
  }
  function job() {
    const part = make("div", "hp-card-job"), text = make("p", whole ? "is-whole" : "", now.job);
    part.append(text);
    const more = button(t(whole ? "less" : "whole"), () => { whole = !whole; paint("more"); }, "hp-card-more");
    more.dataset.key = "more";
    more.setAttribute("aria-expanded", String(whole));
    part.append(more);
    if (!whole) requestAnimationFrame(() => { more.hidden = text.scrollHeight <= text.clientHeight + 1; });
    return part;
  }
  // HX-121: what it would know. Each one opens, because it goes with every conversation of it.
  function skills() {
    const part = make("div", "hp-card-skills");
    part.append(make("p", "", t("skills")), ...one.skills.map(its => {
      const row = make("details", "hp-skill"), head = make("summary");
      head.append(make("span", "", its.name));
      row.append(head, make("div", "hp-skill-text", its.text));
      return row;
    }));
    return part;
  }
  function plans() {
    const part = make("div", "hp-card-plans"), title = make("p", "", t("times"));
    title.id = `hp-plans-${one.hash}`;
    part.setAttribute("role", "group");
    part.setAttribute("aria-labelledby", title.id);
    part.append(title, ...one.plans.map((its, i) => {
      const row = make("div", "hp-card-plan"), label = make("label"), check = make("input"), said = make("span"), hours = writing && its.at.length > 0;
      check.type = "checkbox";
      check.checked = on.has(its.n);
      check.addEventListener("change", () => { on[check.checked ? "add" : "delete"](its.n); });
      said.append(make("strong", "", hours ? its.days : its.when), make("small", "", its.does === "look" ? [t("c_look"), its.say].filter(Boolean).join(" ") : t(its.does === "opened" ? "c_opened" : "c_say", {text: its.say})));
      label.append(check, said);
      row.append(label);
      if (hours) row.append(at(its, times[i]));
      return row;
    }));
    if (got.on) part.append(make("p", "hp-card-on", t("c_on")));
    return part;
  }
  function at(its, mine) {
    const row = make("div", "hp-card-at");
    row.append(...mine.at.map((hour, i) => {
      const node = make("input");
      Object.assign(node, {type: "time", value: hour, required: true});
      node.setAttribute("aria-label", `${t("c_at")}: ${its.days}`);
      node.addEventListener("input", () => { mine.at[i] = node.value; });
      return node;
    }));
    return row;
  }
  function form() {
    const part = make("div", "hp-card-form"), name = make("input"), text = make("textarea");
    for (const [node, key, most] of [[name, "name", got.most.name], [text, "job", got.most.job]]) {
      Object.assign(node, {value: now[key], maxLength: most, autocomplete: "off"});
      node.addEventListener("input", () => { now[key] = node.value; });
    }
    name.dataset.key = "name";
    const pair = make("div", "hp-card-pair");
    pair.append(field(t("f_name"), name), field(t("f_project"), projects("")));
    part.append(pair, field(t("f_job"), text));
    return part;
  }
  async function create(press) {
    wrong = "";
    if (!now.folder) { wrong = t("c_pick"); return paint("create"); }
    press.disabled = true;
    try {
      one.made = (await ask("/make", {...how.from, hash: one.hash, name: now.name, job: now.job, folder: now.folder, plans: times.filter(its => on.has(its.n))}, how.csrf)).made;
      writing = false;
      how.made?.();
    } catch (error) { wrong = error.message; }
    paint(one.made ? "page" : "create");
  }
  function foot() {
    const row = make("footer", "hp-card-acts");
    if (one.made) {
      const page = link(t("page"), "/helpers?" + new URLSearchParams({id: one.made.id}), "btn small ghost");
      page.dataset.key = "page";
      row.append(page, link(t("chat"), "/chat?" + new URLSearchParams({aide: one.made.id}), "btn small ghost"));
      return row;
    }
    const go = button(t("c_create"), () => create(go), "btn small"), other = button(t(writing ? "c_undo" : "c_change"), () => {
      if (writing) { Object.assign(now, was); times = does(); }
      writing = !writing;
      wrong = "";
      paint(writing ? "name" : "change");
    }, "btn small ghost");
    go.dataset.key = "create";
    other.dataset.key = "change";
    go.setAttribute("aria-label", `${t("c_create")}: ${now.name}`);
    row.append(go, other, make("small", "", t("c_asks", {agent: got.agent, what: got.asks})));
    return row;
  }
  // `on`: what has the keyboard once it is drawn again.
  function paint(on) {
    box.classList.toggle("is-made", !!one.made);
    const said = make("p", "hp-c-wrong", wrong);
    said.setAttribute("role", "alert");
    said.hidden = !wrong;
    box.replaceChildren(head(), ...(one.why ? [make("p", "hp-card-why", one.why)] : []), ...(one.made ? [] : [writing ? form() : job(), ...(one.skills.length ? [skills()] : []), ...(one.plans.length ? [plans()] : [])]), said, foot());
    if (on) box.querySelector(`[data-key="${on}"]`)?.focus({preventScroll: true});
  }
  paint();
  return box;
}
