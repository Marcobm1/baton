// HX-65: the two lists of the panel's Changes: the commits of the branch and the turns of the
// conversation. Opening one shows its files with the same viewer (workbench.js). Text from git and
// from messages is always set as text.

export function lists(tools) {
  const {make, failure, ask, t, since, folder, thread} = tools;
  const lang = document.documentElement.lang || undefined;
  const exact = at => new Date(at * 1000).toLocaleString(lang, {weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit"});
  function entry(title, about, at, run, {side = [], on = false, off = false} = {}) {
    const row = make("button", "wb-past" + (on ? " is-on" : "")), words = make("span", "wb-past-words"), line = make("span", "wb-past-about");
    row.type = "button";
    row.disabled = off;
    if (on) row.setAttribute("aria-current", "true");
    line.append(...about);
    words.append(make("span", "wb-past-title", title), line);
    const when = make("span", "wb-past-at", since(at));
    when.title = exact(at);
    row.append(words, ...side, when);
    row.addEventListener("click", run);
    return row;
  }
  // Arrows go through a list, as in Files.
  function arrows(box, first) {
    box.addEventListener("keydown", event => {
      const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
      if (!step) return;
      const rows = [...box.querySelectorAll(".wb-past:not(:disabled)")], at = rows.indexOf(document.activeElement);
      event.preventDefault();
      (rows[at + step] || (step < 0 ? first : null))?.focus();
    });
  }

  // -------------------------------------------------------------- commits
  const search = make("input", "wb-search"), rows = make("div", "wb-past-list");
  let items = [], more = false, mine = 0, timer = 0, reached = "", words = "";
  search.type = "search";
  search.placeholder = t("commits_search");
  search.setAttribute("aria-label", t("commits_search"));
  search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => load(), 180); });
  let pick = null;
  async function load(next = false) {
    const turn = ++mine, key = folder(), q = search.value.trim();
    rows.setAttribute("aria-busy", "true");
    try {
      const got = await ask("commits", {folder: key, q, skip: next ? items.length : 0});
      if (turn !== mine) return;
      const stamp = key + "\n" + q, last = next ? items.length : 0;
      // The same list again keeps the ones he asked for and where he was.
      if (!next && stamp === reached && items.length > got.items.length && got.items.every((one, i) => one.sha === items[i].sha)) return;
      items = next ? [...items, ...got.items] : got.items;
      [more, reached, words] = [got.more, stamp, q];
      paint(last);
    } catch (error) {
      if (turn === mine) rows.replaceChildren(failure(error.message, () => load()));
    } finally { if (turn === mine) rows.removeAttribute("aria-busy"); }
  }
  function paint(focus = 0) {
    rows.replaceChildren(...items.map(one => entry(one.subject || one.sha.slice(0, 8), [
      make("code", "", one.sha.slice(0, 8)), make("span", "wb-past-who", one.author), ...one.names.map(name => make("span", "br-badge", name))], one.at, () => pick(one.sha), {on: tools.commit() === one.sha})));
    if (!items.length) rows.append(make("p", "wb-note", t(words ? "nothing" : "commits_none")));
    if (more) {
      const add = make("button", "btn ghost small wb-past-more", t("commits_more"));
      add.type = "button";
      add.addEventListener("click", () => { add.disabled = true; load(true); });
      rows.append(add);
    }
    if (focus) rows.children[focus]?.focus();
  }
  arrows(rows, search);
  search.addEventListener("keydown", event => { if (event.key === "ArrowDown") { event.preventDefault(); rows.querySelector(".wb-past")?.focus(); } });

  return {
    commits(into, chosen) {
      pick = chosen;
      if (!into.contains(rows)) {
        const top = make("div", "wb-past-find");
        top.append(search);
        into.replaceChildren(top, rows);
        if (reached.startsWith(folder() + "\n")) paint();
      }
      return load();
    },
    async turns() { return thread() ? (await ask("turns", {thread: thread()})).turns : []; },
    turnList(into, all, on, chosen) {
      const box = make("div", "wb-past-list");
      box.append(...all.map(one => entry(one.text || t("turn_n", {n: one.n}), [make("span", "", t("turn_n", {n: one.n})), ...(one.saved ? [] : [make("span", "", "· " + t("turn_unsaved"))])],
        one.at, () => chosen(one), {on: one.id === on, off: !one.saved})));
      if (!all.length) box.append(make("p", "wb-note", t("err_turn")));
      arrows(box);
      into.replaceChildren(box);
      (box.querySelector(".is-on") || box.querySelector(".wb-past:not(:disabled)"))?.focus();
    },
    when: exact,
  };
}
