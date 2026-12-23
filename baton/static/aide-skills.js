// HX-121: the skills of a helper in its form: each one a name and what it says. One he takes from a file is a copy, written here
// for him to read and change: what he saves is what its agent gets, whatever happens to the file.
const at = new URL(import.meta.url);
const {make, icon, button, field} = await import(new URL("aide-parts.js" + at.search, at).href);

// `now.skills` is the list the form saves. `folder`: the project chosen in the form at this moment.
export function skills(now, {t, most, folder}) {
  const box = make("fieldset", "hp-skills"), rows = make("div", "hp-skill-list"), adds = make("div", "hp-acts"), find = make("div", "hp-find");
  const write = button(t("s_write"), () => add({name: "", text: ""}, "name"), "btn ghost small"), take = button(t("s_take"), () => search(find.hidden), "btn ghost small");
  write.prepend(icon("plus"));
  take.setAttribute("aria-expanded", "false");
  adds.append(write, take);
  find.hidden = true;
  box.append(make("legend", "", t("skills")), make("p", "rt-hint", t("s_hint")), rows, adds, find);

  function row(one, open) {
    const part = make("details", "hp-skill"), head = make("summary"), title = make("span", "", one.name || t("s_new")), inside = make("div"), name = make("input"), text = make("textarea");
    part.open = open;
    head.append(title);
    Object.assign(name, {value: one.name, maxLength: most.skill_name, autocomplete: "off"});
    Object.assign(text, {value: one.text, maxLength: most.skill, rows: 4, placeholder: t("s_text_ph")});
    name.addEventListener("input", () => { one.name = name.value; title.textContent = one.name || t("s_new"); });
    text.addEventListener("input", () => { one.text = text.value; });
    const gone = button(t("s_remove"), () => {
      const which = now.skills.indexOf(one);
      now.skills.splice(which, 1);
      draw();
      (rows.children[Math.min(which, now.skills.length - 1)]?.querySelector("summary") || write).focus();
    }, "btn ghost small");
    inside.append(field(t("s_name"), name), field(t("s_text"), text), gone);
    part.append(head, inside);
    return part;
  }
  function draw(open = null) {
    rows.replaceChildren(...now.skills.map(one => row(one, one === open)));
    rows.hidden = !now.skills.length;
    write.disabled = take.disabled = now.skills.length >= most.skills;
    if (take.disabled) search(false);
  }
  function add(one, focus) {
    now.skills.push(one);
    draw(one);
    rows.lastChild.querySelector(focus === "name" ? "input" : "summary").focus();
  }

  // ------------------------------------------------------------------ one he has already
  let turn = 0;
  async function ask(more) {
    const response = await fetch("/api/workbench/skills?" + new URLSearchParams({folder: folder(), ...more}), {cache: "no-store", credentials: "same-origin"}), got = await response.json().catch(() => ({}));     // silent: the status says it failed
    if (!response.ok) throw new Error(typeof got.detail === "string" ? got.detail : t("failed"));
    return got;
  }
  function search(on) {
    find.hidden = !on;
    take.setAttribute("aria-expanded", String(on));
    if (!on) { turn++; return find.replaceChildren(); }
    const words = make("input"), list = make("ul"), said = make("p", "rt-hint");
    Object.assign(words, {type: "search", placeholder: t("s_find"), autocomplete: "off"});
    words.setAttribute("aria-label", t("s_find"));
    said.setAttribute("role", "status");
    async function look() {
      const mine = ++turn;
      try {
        const {skills: found} = await ask({q: words.value.trim()});
        if (mine !== turn) return;
        said.textContent = found.length ? "" : t("s_none");
        list.replaceChildren(...found.map(one => {
          const item = make("li"), press = button("", () => copy(one, said), "hp-found"), words = make("span");
          words.append(make("strong", "", one.name), make("small", "", [t(one.where === "folder" ? "s_here" : "s_own"), one.about].filter(Boolean).join(" · ")));
          press.append(words);
          item.append(press);
          return item;
        }));
      } catch (error) { if (mine === turn) said.textContent = error.message; }
    }
    words.addEventListener("input", look);
    words.addEventListener("keydown", event => {
      if (event.key === "Enter") event.preventDefault();                       // it would save the form
      if (event.key === "Escape") { event.preventDefault(); search(false); take.focus(); }
    });
    find.replaceChildren(words, said, list);
    words.focus();
    look();
  }
  async function copy(one, said) {
    try {
      const {text} = await ask({name: one.name});
      if (text.length > most.skill) { said.textContent = t("err_skill_long", {skill: most.skill, skills: most.all}); return; }       // never cut without a word
      search(false);
      add({name: one.name, text}, "text");
    } catch (error) { said.textContent = error.message; }
  }
  draw();
  return {box, draw};
}
