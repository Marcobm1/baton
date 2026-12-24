// HX-134: a helper he has, changed from the chat. One row for each thing that would change, with a box to leave it out, the text it would have and
// the one it has. The server works it out from the answer (baton/aide_changes.py). Nothing changes without his press, and "Undo" puts it back.
const at = new URL(import.meta.url), {make, icon, face, button, named} = await import(new URL("aide-parts.js" + at.search, at).href);

export function change(one, t, ask, again) {
  const box = make("article", "hp-card"), on = new Set(one.parts.filter(its => its.on).map(its => its.key));
  let wrong = "";
  box.dataset.change = one.hash;

  function head() {
    const top = make("header", "hp-card-top"), tile = make("span", "hp-tile"), who = make("div");
    tile.append(face(one.aide.icon));
    who.append(make("h4", "", one.aide.name), make("p", "", t("g_of", {project: named(one.folder_label)})));
    top.append(tile, who);
    if (one.done) {
      const said = make("span", "hp-card-made", t("g_done"));
      said.setAttribute("role", "status");
      said.prepend(icon("circle-check"));
      top.append(said);
    }
    return top;
  }
  function whole(title, text) {
    const row = make("details", "hp-skill"), head = make("summary");
    head.append(make("span", "", title));
    row.append(head, make("div", "hp-skill-text", text));
    return row;
  }
  function part(its) {
    const row = make("div", "hp-card-plan"), label = make("label"), check = make("input"), said = make("span");
    check.type = "checkbox";
    check.checked = on.has(its.key);
    check.addEventListener("change", () => { on[check.checked ? "add" : "delete"](its.key); });
    said.append(make("strong", "", its.title), ...[its.says, its.instead].filter(Boolean).map(text => make("small", "", text)));
    label.append(check, said);
    row.append(label);
    if (its.text) {
      const texts = make("div", "hp-change-texts");
      texts.append(whole(t("g_new"), its.text), ...(its.was ? [whole(t("g_now"), its.was)] : []));
      row.append(texts);
    }
    return row;
  }
  async function press(node, path, body) {
    wrong = "";
    node.disabled = true;
    try { one.done = (await ask(path, {hash: one.hash, ...body})).done; }
    catch (error) { wrong = error.message; }
    if (!wrong && !one.done) return again(one.hash);
    paint("act");
  }
  function foot() {
    const row = make("footer", "hp-card-acts");
    if (one.done) {
      const page = make("a", "btn small ghost", t("page")), undo = button(t("g_undo"), () => press(undo, "/undo", {}), "btn small ghost");
      page.href = "/helpers?" + new URLSearchParams({id: one.aide.id});
      undo.dataset.key = "act";
      undo.setAttribute("aria-label", `${t("g_undo")}: ${one.aide.name}`);
      row.append(page, undo, make("small", "", t("g_next")));
      return row;
    }
    const go = button(t("g_do"), () => press(go, "", {parts: [...on]}), "btn small");
    go.dataset.key = "act";
    go.setAttribute("aria-label", `${t("g_do")}: ${one.aide.name}`);
    row.append(go, make("small", "", one.who || ""));
    return row;
  }
  // `key`: what has the keyboard once it is drawn again.
  function paint(key) {
    box.classList.toggle("is-made", !!one.done);
    const said = make("p", "hp-c-wrong", wrong), parts = make("div", "hp-card-plans");
    said.setAttribute("role", "alert");
    said.hidden = !wrong;
    parts.append(...one.parts.map(part), ...(one.timed ? [make("p", "hp-card-on", t("c_on"))] : []));
    box.replaceChildren(head(), ...(one.why ? [make("p", "hp-card-why", one.why)] : []), ...(one.done || !one.parts.length ? [] : [parts]), said, foot());
    if (key) box.querySelector(`[data-key="${key}"]`)?.focus({preventScroll: true});
  }
  paint();
  return box;
}
