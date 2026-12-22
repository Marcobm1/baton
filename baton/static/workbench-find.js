// HX-72: search inside the files of the chat's folder, as T3 Code's "Search project contents": the
// lines grouped by file with what was found marked. A press opens the file at that line in its own
// tab, so the list stays here for the next one. The search is Huo's (text_search.py).
const LOOK = "huo-panel-find";

export function mount(body, {make, iconButton, failure, ask, addToMessage, languageOf, t, folder, visit}) {
  const bar = make("div", "wb-bar"), field = make("div", "wb-find"), status = make("p", "wb-find-said"), list = make("div", "wb-list wb-hits");
  const box = make("input", "wb-search"), filters = make("div", "wb-bar wb-find-filters");
  box.type = "text";
  box.maxLength = 200;
  box.placeholder = t("find_ph");
  box.spellcheck = false;
  box.setAttribute("autocapitalize", "off");
  box.setAttribute("aria-label", t("find"));
  status.setAttribute("role", "status");
  let how = {};
  try { how = JSON.parse(localStorage.getItem(LOOK)) || {}; } catch { /* This page only. */ }
  const keep = () => { try { localStorage.setItem(LOOK, JSON.stringify(how)); } catch { /* This page only. */ } };

  // Aa, ab and .*, inside the box.
  const ways = make("div", "wb-find-ways");
  for (const [key, sign] of [["case", "Aa"], ["word", "ab"], ["regex", ".*"]]) {
    const button = make("button", "is-" + key, sign);
    button.type = "button";
    button.title = t("find_" + key);
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-pressed", String(!!how[key]));
    button.addEventListener("pointerdown", event => event.preventDefault());      // he goes on writing
    button.addEventListener("click", () => {
      how[key] = !how[key];
      button.setAttribute("aria-pressed", String(how[key]));
      keep();
      search();
    });
    ways.append(button);
  }
  field.append(box, ways);
  const only = make("input", "wb-search"), skip = make("input", "wb-search");
  for (const [input, key] of [[only, "find_only"], [skip, "find_skip"]]) {
    input.type = "text";
    input.maxLength = 300;
    input.placeholder = t(key + "_ph");
    input.spellcheck = false;
    input.setAttribute("autocapitalize", "off");
    input.setAttribute("aria-label", t(key));
    const label = make("label", "", t(key));
    label.append(input);
    filters.append(label);
    input.addEventListener("input", () => soon());
  }
  filters.hidden = true;
  const more = iconButton("filter", t("find_filters"), () => {
    filters.hidden = !filters.hidden;
    tellFilters();
    if (!filters.hidden) only.focus();
  });
  function tellFilters() {
    more.setAttribute("aria-expanded", String(!filters.hidden));
    more.classList.toggle("is-on", Boolean(only.value.trim() || skip.value.trim()));     // folded, it still says that some are left out
  }
  tellFilters();
  bar.append(field, more);
  body.append(bar, filters, status, list);

  let timer = 0, asking = null, asked = "", current = null;
  const what = () => ({folder: folder(), q: box.value, only: only.value, skip: skip.value, case: !!how.case, word: !!how.word, regex: !!how.regex});
  const soon = () => { clearTimeout(timer); timer = setTimeout(search, 250); };

  async function search() {
    clearTimeout(timer);
    tellFilters();
    const now = what(), key = JSON.stringify(now);
    if (key === asked && asking) return;
    asking?.abort();                                      // and Huo stops looking
    asked = key;
    if (!now.q.trim()) { asking = null; list.removeAttribute("aria-busy"); say(""); list.replaceChildren(make("p", "wb-note", t("find_hint"))); return; }
    const mine = asking = new AbortController();
    list.setAttribute("aria-busy", "true");
    say(t("find_doing"));
    try {
      const got = await ask("find", now, {signal: mine.signal});
      if (mine === asking) draw(got);
    } catch (error) {
      if (mine !== asking) return;
      say("");
      list.replaceChildren(failure(error.message, error.status === 400 ? null : () => { asked = ""; search(); }));
    } finally { if (mine === asking) { asking = null; list.removeAttribute("aria-busy"); } }
  }
  const say = text => { status.textContent = text; status.hidden = !text; };
  const many = (key, n, more) => t(key + (n === 1 ? "_one" : ""), {n: n.toLocaleString(document.documentElement.lang) + (more ? "+" : "")});

  // The words of a line with the chat's colours, and what was found marked over them.
  function words([, parts], language) {
    const node = make("span", "wb-hit-text"), ranges = [];
    let at = 0;
    parts.forEach((part, i) => { if (i % 2 && part) ranges.push([at, at + part.length]); at += part.length; });
    if (window.HuoCode) node.innerHTML = window.HuoCode.paint(parts.join(""), language);        // it escapes every character
    else node.textContent = parts.join("");
    const texts = [], walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) texts.push(walker.currentNode);
    let from = 0;
    for (const text of texts) {
      let rest = text, start = from;
      from += text.length;
      const end = from;
      for (const [a, b] of ranges) {
        const lo = Math.max(a, start), hi = Math.min(b, end);
        if (lo >= hi) continue;
        const hit = rest.splitText(lo - start), mark = make("mark");
        rest = hit.splitText(hi - lo);
        hit.replaceWith(mark);
        mark.append(hit);
        start = hi;
      }
    }
    return node;
  }
  function draw(got) {
    const found = many("find_count", got.count, got.more) + " " + many("find_files", got.files.length);
    say(!got.count ? t(got.slow ? "find_slow" : "find_none") : got.slow ? found + ". " + t("find_slow") : got.more ? found + ". " + t("find_more") : found);
    current = null;
    list.scrollTop = 0;
    list.style.setProperty("--digits", Math.max(3, ...got.files.map(file => String(file.lines.at(-1)[0]).length)));
    list.replaceChildren(...got.files.map(file => {
      const part = make("section", "wb-file"), head = make("div", "wb-file-head"), fold = make("button", "wb-fold"), rows = make("div", "wb-file-body");
      const cut = file.path.lastIndexOf("/") + 1, name = make("span", "wb-path"), language = languageOf(file.path);
      name.append(make("span", "wb-base", file.path.slice(cut)), make("span", "wb-dir", file.path.slice(0, cut - 1)));
      fold.type = "button";
      fold.title = file.path;
      fold.setAttribute("aria-expanded", "true");
      fold.append(window.HuoIcon.el("right"), name, make("span", "wb-find-n", file.lines.length));
      fold.addEventListener("click", () => {
        rows.hidden = !rows.hidden;
        fold.setAttribute("aria-expanded", String(!rows.hidden));
      });
      head.append(fold);
      rows.append(...file.lines.map(line => {
        const row = make("div", "wb-hit"), open = make("button", "wb-hit-open"), text = line[1].join("").trim(), where = file.path + ":" + line[0];
        open.type = "button";
        open.tabIndex = -1;
        open.setAttribute("aria-label", t("find_line", {n: line[0]}) + " " + text);
        open.append(make("span", "wb-n", line[0]), words(line, language));
        open.addEventListener("click", event => {
          if ((event.ctrlKey || event.metaKey) && window.HuoEditor) { window.HuoEditor.open(file.path, line[0]); return; }
          choose(row);
          visit(file.path, line[0]);
        });
        const add = iconButton("at", t("mention") + ": " + where, () => addToMessage("`" + where + "`\n> " + text + "\n\n"));
        add.tabIndex = -1;
        row.append(open, add);
        return row;
      }));
      part.append(head, rows);
      return part;
    }));
    choose(list.querySelector(".wb-hit"));
  }
  // One stop for Tab in the whole list; the arrows move in it.
  function choose(row) {
    if (current) { current.classList.remove("is-now"); current.firstChild.tabIndex = current.lastChild.tabIndex = -1; }
    current = row;
    if (row) { row.classList.add("is-now"); row.firstChild.tabIndex = row.lastChild.tabIndex = 0; }
  }
  list.addEventListener("focusin", event => { const row = event.target.closest(".wb-hit"); if (row && row !== current) choose(row); });
  list.addEventListener("keydown", event => {
    const row = event.target.closest(".wb-hit"), step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (step) {
      event.preventDefault();
      const rows = [...list.querySelectorAll(".wb-fold, .wb-hit")].filter(one => one.offsetParent);
      const next = rows[rows.indexOf(row || event.target.closest(".wb-fold")) + step];
      if (!next) { if (step < 0) box.focus(); return; }
      (next.classList.contains("wb-hit") ? next.firstChild : next).focus();
    } else if (row && (event.key === "ArrowRight" || event.key === "ArrowLeft")) {
      event.preventDefault();
      (event.key === "ArrowRight" ? row.lastChild : row.firstChild).focus();
    }
  });
  box.addEventListener("input", soon);
  bar.addEventListener("keydown", event => {
    if (event.isComposing || event.target !== box) return;
    if (event.key === "ArrowDown") { event.preventDefault(); current?.firstChild.focus(); }
    if (event.key !== "Enter") return;
    event.preventDefault();
    const moved = JSON.stringify(what()) !== asked;
    if (moved || !current) { if (!moved) asked = ""; search(); } else current.firstChild.focus();
  });
  filters.addEventListener("keydown", event => { if (event.key === "Enter" && !event.isComposing) { event.preventDefault(); asked = ""; search(); } });
  search();

  return {
    // {focus, q}: from the keyboard, the palette or the file list, with what he had chosen there.
    show(want) {
      if (!want) return;
      if (want.q) { box.value = want.q.slice(0, 200); search(); }
      box.focus();
      box.select();
    },
    refresh(moved) { if (moved) { asked = ""; search(); } },
    close() { asking?.abort(); clearTimeout(timer); },
  };
}
