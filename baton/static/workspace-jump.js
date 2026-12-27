// Ctrl+K: jump to a page, project, task or chat, or run an action (TL-08).
//
// Rows come from four places: the side navigation, the actions (any control on the page
// marked data-palette="Label", plus New task, Paper/Night and Mark all seen), the stars
// and recents in localStorage, and /api/workspace-search. A query that starts with ">"
// lists actions only. Local rows are ranked by how they match (whole name, prefix, word
// start, anywhere in the name, in the link, one typo), then by how recently they were
// chosen; the matched letters are bold. An action row presses the real control, so its
// two-step guard and its form token stay as they are. Words come from i18n.py through
// the dialog's data-* attributes.
(function () {
  "use strict";

  // ------------------------------------------------------------------ ranking (pure)
  const WHOLE = 0, PREFIX = 1, WORD = 2, INSIDE = 3, LINK = 4, TYPO = 5;

  // A single edit or adjacent transposition, for names of four letters or more.
  function oneTypo(word, q) {
    if (q.length < 4 || Math.abs(word.length - q.length) > 1) return false;
    let i = 0;
    while (i < q.length && word[i] === q[i]) i++;
    return word.slice(i+1) === q.slice(i) || word.slice(i) === q.slice(i+1) ||
      word.slice(i+1) === q.slice(i+1) ||
      (word[i] === q[i+1] && word[i+1] === q[i] && word.slice(i+2) === q.slice(i+2));
  }

  // How `title` (and its link) match the lowercased query: {kind, at}, or null.
  // `at` is where the matched letters start in the title, or -1 when none are shown.
  function matchOf(title, href, q) {
    const t = title.toLowerCase();
    if (t === q) return {kind: WHOLE, at: 0};
    if (t.startsWith(q)) return {kind: PREFIX, at: 0};
    let first = t.indexOf(q);
    for (let i = first; i > 0; i = t.indexOf(q, i + 1)) {
      if (!/[\p{L}\p{N}]/u.test(t[i - 1])) return {kind: WORD, at: i};
    }
    if (first >= 0) return {kind: INSIDE, at: first};
    if (href && href.toLowerCase().includes(q)) return {kind: LINK, at: -1};
    return null;
  }

  function keyOf(item) { return item.href || "action:" + item.title; }

  // The items that match `q`, best first. `recent` lists keys, most recent first: within
  // one kind of match a recent choice comes first, then the order the items came in.
  // Typos count only when nothing else matched, as before TL-08.
  function rank(items, q, recent) {
    q = q.trim().toLowerCase();
    const when = new Map((recent || []).map((key, i) => [key, i]));
    let scored = [];
    items.forEach((item, i) => {
      const m = q ? matchOf(item.title, item.href, q) : {kind: WHOLE, at: -1};
      if (m) scored.push({item, m, i});
    });
    if (!scored.length && q) {
      items.forEach((item, i) => {
        if (oneTypo(item.title.toLowerCase(), q)) scored.push({item, m: {kind: TYPO, at: -1}, i});
      });
    }
    const age = s => when.has(keyOf(s.item)) ? when.get(keyOf(s.item)) : Number.MAX_SAFE_INTEGER;
    scored.sort((a, b) => a.m.kind - b.m.kind || age(a) - age(b) || a.i - b.i);
    return scored.map(s => ({...s.item, at: s.m.at, len: q.length, kind: s.m.kind}));
  }

  if (typeof module === "object" && module.exports) {   // tests/test_tl08_palette.py
    module.exports = {rank, matchOf, oneTypo, WHOLE, PREFIX, WORD, INSIDE, LINK, TYPO};
  }
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ the dialog
  const dialog = document.getElementById("workspace-jump");
  if (!dialog || !dialog.showModal) return;
  const input = dialog.querySelector("input");
  const list = dialog.querySelector("#jump-list");
  const status = dialog.querySelector("[role=status]");
  const labels = dialog.dataset;
  const star = document.createElement("button");
  star.type = "button";
  star.append(window.HuoIcon.el("star"));
  star.title = labels.star;
  star.setAttribute("aria-label", star.title);
  dialog.querySelector(".jump-head").append(star);
  function saved(key) {
    try {
      return JSON.parse(localStorage.getItem("huo-" + key) || "[]").filter(x =>
        typeof x.title === "string" && typeof x.href === "string" && x.href.startsWith("/") &&
        new URL(x.href,location.href).origin === location.origin);
    } catch { return []; }
  }
  function save(key, items) {
    try { localStorage.setItem("huo-" + key, JSON.stringify(items)); }
    catch { status.hidden = false; status.textContent = labels.error; }
  }
  function remembering() {
    return document.documentElement.dataset.typeRecall === "yes";      // Settings, How it looks
  }
  function recentActions() {
    try {
      const list = JSON.parse(localStorage.getItem("huo-recent-actions") || "[]");
      return Array.isArray(list) ? list.filter(x => typeof x === "string") : [];
    } catch { return []; }
  }
  // Keys of the last choices, most recent first; empty unless "Remember searches" is on.
  function recentKeys() {
    if (!remembering()) return [];
    return [...recentActions(), ...saved("recent").map(x => x.href)];
  }

  let displayed = [];
  function paintStar() {
    const item = displayed[index];
    const on = !!item?.href && saved("stars").some(x => x.href === item.href);
    star.disabled = !item?.href;
    star.setAttribute("aria-pressed", String(on));
  }
  star.onclick = () => {
    const item = displayed[index];
    if (!item?.href) return;
    const entry = {title: item.title, href: item.href};
    const prev = saved("stars"), rest = prev.filter(x => x.href !== item.href);
    save("stars", rest.length === prev.length ? [entry, ...rest] : rest);
    paintStar();
    input.focus();
  };
  function remember(item) {
    if (!remembering()) return;
    if (item.href) {
      save("recent", [{title: item.title, href: item.href},
        ...saved("recent").filter(x => x.href !== item.href)].slice(0,6));
    } else {
      const key = keyOf(item);
      try {
        localStorage.setItem("huo-recent-actions",
          JSON.stringify([key, ...recentActions().filter(x => x !== key)].slice(0,6)));
      } catch { /* No persistent storage. */ }
    }
  }
  list.addEventListener("click", event => {
    const row = event.target.closest("[role=option]");
    if (!row) return;
    const item = displayed[Array.from(list.children).indexOf(row)];
    if (!item) return;
    remember(item);
    if (item.run) {
      event.preventDefault();
      item.run();
    }
  });

  const pages = Array.from(document.querySelectorAll("#side-nav a[href]"), a => ({
    title: a.querySelector(".side-text").textContent, href: a.getAttribute("href"), icon: a.querySelector("svg")
  }));
  pages.push({title: labels.flows, href: "/tasks/workflows", icon: window.HuoIcon.el("flow")});        // HX-80: half of a page of the menu

  // A control the owner could press right now: shown, enabled, not inside a closed part.
  function pressable(el) {
    return !el.disabled && !el.closest("[hidden], [inert], dialog:not([open])") &&
      el.getClientRects().length > 0;
  }
  // The real control is looked up again when chosen: a live update may have replaced it.
  function press(el, label) {
    dialog.close();
    if (!el.isConnected) {
      el = Array.from(document.querySelectorAll("[data-palette]"))
        .find(x => x.dataset.palette === label && pressable(x));
      if (!el) return;
    }
    el.focus();
    el.click();
  }
  function actions() {
    const found = [], titles = new Set();
    const add = item => {
      if (!item.title || titles.has(item.title)) return;
      titles.add(item.title);
      found.push({action: true, ...item});
    };
    document.querySelectorAll("[data-palette]").forEach(el => {
      if (dialog.contains(el) || !pressable(el)) return;
      const title = el.dataset.palette.trim();
      add({title, detail: labels.here, run: () => press(el, title)});
    });
    add({title: labels.new, detail: labels.verb, href: "/tasks/new"});
    if (window.HuoProjects) add({title: labels.addProject, detail: labels.verb, run: () => { dialog.close(); window.HuoProjects.open("sources"); }});      // HX-68
    const theme = window.HuoTheme;
    if (theme) {
      const night = !theme.dark();
      add({title: night ? labels.night : labels.paper, detail: labels.verb,
        run: () => { dialog.close(); theme.apply(night ? "dark" : "light"); }});
      labels.looks.split("|").forEach((name, i) => {           // HX-93: the sets of colours he is not looking at
        if (theme.LOOKS[i] !== theme.look()) add({title: labels.look + ": " + name, detail: labels.verb, run: () => { dialog.close(); theme.applyLook(theme.LOOKS[i]); }});
      });
    }
    (window.HuoKeys?.commands() || []).forEach(c => add({title: c.title, detail: c.keys, run: () => { dialog.close(); c.run(); }}));
    const needs = window.HuoNeeds;
    if (needs && needs.unseen() > 0) {
      add({title: labels.markAll, detail: labels.verb, run: () => { dialog.close(); needs.markAll(); }});
    }
    return found;
  }

  let index = 0, timer, request, revision = 0;

  function select(n) {
    const rows = list.children;
    if (!rows.length) { paintStar(); return; }
    index = (n + rows.length) % rows.length;
    Array.from(rows).forEach((row, i) => row.setAttribute("aria-selected", String(i === index)));
    input.setAttribute("aria-activedescendant", rows[index].id);
    paintStar();
    rows[index].scrollIntoView({block: "nearest"});
  }

  // The title with the matched letters in bold (only when they are known to line up).
  function titleOf(item, q) {
    const span = document.createElement("span");
    const text = item.title;
    let at = item.at, len = item.len;
    if (at === undefined && q) { at = text.toLowerCase().indexOf(q); len = q.length; }
    if (at >= 0 && len && text.toLowerCase().length === text.length) {
      const bold = document.createElement("b");
      bold.textContent = text.slice(at, at + len);
      span.append(text.slice(0, at), bold, text.slice(at + len));
    } else {
      span.textContent = text;
    }
    return span;
  }

  function show(items, message, q) {
    const old = list.children[index]?.dataset.key;
    displayed = items;
    list.replaceChildren();
    input.removeAttribute("aria-activedescendant");
    status.hidden = !message;
    status.textContent = message || "";
    status.classList.toggle("is-bad", message === labels.error);
    items.forEach((item, i) => {
      const row = document.createElement("a");
      row.id = "jump-" + i;
      if (item.href) row.href = item.href;
      row.dataset.key = keyOf(item);
      if (item.action) row.dataset.run = "";
      row.tabIndex = -1;
      row.setAttribute("role", "option");
      if (item.icon) row.append(item.icon.cloneNode(true));
      row.append(titleOf(item, q));
      if (item.detail) {
        const meta = document.createElement("small");
        meta.textContent = item.detail;
        row.append(meta);
      }
      row.addEventListener("pointermove", () => { if (index !== i) select(i); });
      list.append(row);
    });
    select(Math.max(0, items.findIndex(x => keyOf(x) === old)));
  }

  function cancel() {
    revision++;
    clearTimeout(timer);
    if (request) request.abort();
  }

  function unique(items) {
    return items.filter((x, i) => items.findIndex(y => keyOf(x) === keyOf(y)) === i);
  }

  function search() {
    cancel();
    const mine = revision;
    const raw = input.value.trim();
    const q = raw.replace(/^[>@]\s*/, "").toLowerCase();
    const recent = recentKeys();
    const doing = actions();
    if (raw.startsWith(">")) {
      const found = rank(doing, q, recent);
      return show(found, found.length ? "" : labels.noActions, q);
    }
    if (!q) {
      const pinned = saved("stars").map(x => ({...x, detail: labels.starred}));
      const lately = remembering() ? saved("recent").map(x => ({...x, detail: labels.recent})) : [];
      const here = doing.filter(x => x.detail === labels.here);
      return show(unique([...pinned, ...lately, ...here, ...pages, ...doing]));
    }
    const local = rank([...pages, ...doing], q, recent);
    const history = {title: labels.history + " · " + q, href: "/tasks?q=" + encodeURIComponent(q) + "#history"};
    // HX-72: beside a chat, the same words inside the files of its folder.
    const words = raw.replace(/^@\s*/, ""), inside = !window.HuoPanel ? [] : [{title: labels.inside + " · " + words, detail: labels.here,
      run: () => { dialog.close(); window.HuoPanel.open("find", {focus: true, q: words}); }}];
    show(local, labels.wait, q);
    timer = setTimeout(async () => {
      request = new AbortController();
      const timeout = setTimeout(() => { if (mine === revision) request.abort(); }, 6000);
      try {
        const response = await fetch("/api/workspace-search?q=" + encodeURIComponent(q),
          {signal: request.signal, cache: "no-store"});
        if (!response.ok) throw new Error("Search unavailable");
        const data = await response.json();
        if (mine !== revision) return;
        const projects = data.projects.map(x => ({title: x.title, detail: labels.project + " · " + x.repo,
          href: "/p/" + x.id.split("/").map(encodeURIComponent).join("/")}));
        const tasks = data.tasks.map(x => ({title: x.title, detail: x.repo + " · " + x.agent,
          href: "/tasks/" + encodeURIComponent(x.id)}));
        const threads = (data.threads || []).map(x => ({
          title:x.title || x.agent, detail:labels.chat + " · " + (x.found ? x.found.text : x.agent),
          href:"/chat?" + new URLSearchParams({agent:x.agent,thread:x.id}) + (x.found ? "#find=" + encodeURIComponent(x.found.text.slice(x.found.at, x.found.at + x.found.len)) : "")
        }));
        const places = (data.folders || []).map(x => ({title: x.title, detail: labels.newIn, href: window.HuoProjects.chat(x.key)}));      // HX-68
        const options = (data.settings || []).map(x => ({title: x.title, detail: labels.settings + " · " + x.section, href: x.href}));      // HX-75
        show(unique([...local, ...projects, ...places, ...tasks, ...threads, ...options, ...inside, history]), "", q);
      } catch {
        if (mine === revision) show([...local, ...inside, history], labels.error, q);
      } finally {
        clearTimeout(timeout);
      }
    }, 180);
  }

  function open(query) {
    if (dialog.open || document.querySelector("dialog[open]")) return;
    input.placeholder = matchMedia("(max-width: 639px)").matches ? dialog.getAttribute("aria-label") : input.getAttribute("aria-label");
    dialog.showModal();
    input.value = typeof query === "string" ? query : "";
    search();
    input.focus();
  }
  // LE-15: inside Learn, Ctrl+K opens Learn's own search (static/learn-search.js); its
  // last row hands the typed words to this one, through HuoJump.open(query).
  window.HuoJump = {open: open};
  const learn = document.getElementById("learn-search");
  // UX-05. Android resizes the page. A keyboard overlay can instead shrink just
  // the visual viewport. Observe it only while one of the two searches is open.
  const view = window.visualViewport;
  if (view) for (const sheet of [dialog, learn].filter(Boolean)) {
    const fit = () => {
      const area = view.scale === 1 && sheet.open;
      sheet.style.setProperty("--search-height", area ? view.height + "px" : "100dvh");
      sheet.style.setProperty("--search-top", area ? view.offsetTop + "px" : "0px");
      sheet.style.setProperty("--search-bottom", area ? Math.max(0, innerHeight - view.height - view.offsetTop) + "px" : "0px");
    };
    sheet.addEventListener("focusin", () => {
      fit();
      view.addEventListener("resize", fit);
      view.addEventListener("scroll", fit);
    });
    sheet.addEventListener("close", () => {
      if (sheet.open) return;
      view.removeEventListener("resize", fit);
      view.removeEventListener("scroll", fit);
    });
  }
  document.querySelectorAll("[data-jump]").forEach(button => {
    button.hidden = false;
    button.addEventListener("click", () => open());
  });
  document.addEventListener("keydown", event => {
    if (!learn && window.HuoKey.is(event, "jump")) {
      event.preventDefault();
      open();
    }
  });
  input.addEventListener("input", search);
  input.addEventListener("keydown", event => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.altKey && event.key.toLowerCase() === "f") {
      event.preventDefault();
      star.click();
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      select(index + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter" && list.children[index]) {
      event.preventDefault();
      list.children[index].click();
    }
  });
  dialog.querySelector("button").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", cancel);
  dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
})();
