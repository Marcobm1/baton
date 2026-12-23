// HX-06: the panel's Context tab. Before a conversation starts, what Huo would put in front of his
// first message, piece by piece, and what he leaves out this time. Afterwards, what went, as it
// was. Only what Huo adds: the agent's own instructions are not Huo's to see, and it says so.
export function mount(body, {make, failure, ask, t, folder, visit}) {
  const root = make("div", "wk gv");
  body.append(root);
  const open = new Set();
  let on = false, turn = 0;
  const locale = document.documentElement.lang || undefined;
  const number = n => Number(n).toLocaleString(locale);
  // A rough count, said as one: about four characters a token.
  const tokens = chars => t("g_tokens", {n: number(Math.max(1, Math.round(chars / 4)))});
  const NAMES = {everywhere: "g_everywhere", here: "g_here", profile: "g_profile", folder: "g_folder", rules: "g_rules", job: "g_job", memory: "g_memory", projects: "g_projects", skills: "g_skills"};

  function piece(one, next) {
    const box = make("details", "gv-piece" + (one.on ? "" : " is-off"));
    box.open = open.has(one.id);
    box.addEventListener("toggle", () => box.open ? open.add(one.id) : open.delete(one.id));
    const head = make("summary"), words = make("span", "wk-words");
    const name = one.id === "before" ? t("g_" + one.kind) : t(NAMES[one.id]);
    words.append(make("span", "wk-title", name));
    const low = [one.where, one.why ? t("g_why_" + one.why) : tokens(one.chars)].filter(Boolean).join(" · ");
    words.append(make("span", "wk-muted", low));
    head.append(words);
    if (next && ["everywhere", "here"].includes(one.id) && ["", "skipped"].includes(one.why)) {
      const label = make("label", "gv-switch"), check = make("input");
      check.type = "checkbox";
      check.checked = one.on;
      check.setAttribute("aria-label", t("g_send", {name}));
      check.addEventListener("change", () => {
        const skip = window.HuoNotes.choice().skip.filter(id => id !== one.id);
        window.HuoNotes.choose({skip: check.checked ? skip : [...skip, one.id]});
      });
      label.append(check);
      label.addEventListener("click", event => event.stopPropagation());
      head.append(label);
    }
    box.append(head);
    if (one.text) box.append(make("pre", "gv-text", one.text));
    if (one.why === "review" || one.why === "empty") {
      const link = make("a", "gv-link", t(one.why === "review" ? "g_review" : "g_write"));
      link.href = one.id === "memory" ? "/helpers?" + new URLSearchParams({id: window.HuoNotes.aide()?.id || ""})
        : "/notes?" + new URLSearchParams({folder: folder()}) + (one.id === "profile" ? "#profiles" : "");
      link.target = "_blank"; link.rel = "noopener";
      box.append(link);
    }
    return box;
  }
  function profiles(names) {
    const row = make("label", "gv-profile", t("g_profile")), list = make("select");
    list.append(new Option(t("g_none"), ""), ...names.map(name => new Option(name, name)));
    list.value = window.HuoNotes.choice().profile;
    list.addEventListener("change", () => window.HuoNotes.choose({profile: list.value}));
    row.append(list);
    const more = make("a", "gv-link", t(names.length ? "g_edit" : "g_make"));
    more.href = "/notes#profiles"; more.target = "_blank"; more.rel = "noopener";
    const box = make("div", "gv-pick");
    box.append(row, more);
    return box;
  }
  function draw(got) {
    const next = got.state === "next", parts = [];
    const when = got.at ? new Date(got.at * 1000).toLocaleString(locale, {dateStyle: "medium", timeStyle: "short"}) : "";
    parts.push(make("p", "gv-lead", t("g_" + got.state, {when})));
    if (next) parts.push(profiles(got.profiles));
    const list = make("div", "gv-list");
    list.append(...got.pieces.map(one => piece(one, next)));
    parts.push(list);
    const all = got.pieces.filter(one => one.on).reduce((sum, one) => sum + one.chars, 0);
    if (all) parts.push(make("p", "wk-muted gv-total", t("g_total") + " " + tokens(all)));
    const own = make("section", "wk-part");
    own.append(make("h3", "", t("g_own")));
    for (const name of got.files) {
      const file = make("button", "wk-link", name);
      file.type = "button";
      file.addEventListener("click", () => visit(name));
      own.append(file);
    }
    own.append(make("p", "wk-muted", t(got.files.length ? "g_own_files" : "g_own_none")));
    parts.push(own);
    root.replaceChildren(...parts);
  }
  async function load() {
    const mine = ++turn, notes = window.HuoNotes, now = notes.choice();
    const thread = window.HuoThread?.() || "";
    try {
      const got = await ask("context", {agent: notes.agent, folder: folder(), thread, skip: now.skip.join(","), profile: now.profile, aide: notes.aide?.()?.id || ""});
      if (mine === turn) draw(got);
    } catch (error) { if (mine === turn) root.replaceChildren(failure(error.message, load)); }
  }
  const again = () => { if (on) load(); };
  document.addEventListener("huo:notes", again);
  return {
    show() { on = true; load(); },
    hide() { on = false; turn++; },
    refresh: again,
    close() { document.removeEventListener("huo:notes", again); },
  };
}
