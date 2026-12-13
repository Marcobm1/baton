(function () {
  "use strict";
  const dialog = document.getElementById("workspace-jump");
  if (!dialog || !dialog.showModal) return;
  const input = dialog.querySelector("input");
  const list = dialog.querySelector("#jump-list");
  const status = dialog.querySelector("[role=status]");
  const labels = dialog.dataset;
  const es = document.documentElement.lang.startsWith("es");
  const star = document.createElement("button");
  star.type = "button";
  star.title = es ? "Favorito · Alt + F" : "Favourite · Alt + F";
  star.setAttribute("aria-label",star.title);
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
  let displayed = [];
  function paintStar() {
    const on = saved("stars").some(x => x.href === displayed[index]?.href);
    star.disabled = !displayed[index];
    star.textContent = on ? "★" : "☆";
    star.setAttribute("aria-pressed", String(on));
  }
  star.onclick = () => {
    const item = displayed[index];
    if (!item) return;
    const prev = saved("stars"), rest = prev.filter(x => x.href !== item.href);
    save("stars", rest.length === prev.length ? [item, ...rest] : rest);
    paintStar();
    input.focus();
  };
  list.addEventListener("click", event => {
    const row = event.target.closest("[role=option]");
    if (!row) return;
    try {
      if (localStorage.getItem("huo-remember") !== "1") return;
      const item = displayed[Array.from(list.children).indexOf(row)];
      save("recent", [item, ...saved("recent").filter(x => x.href !== item.href)].slice(0,6));
    } catch { /* No persistent storage. */ }
  });
  const pages = Array.from(document.querySelectorAll("#side-nav a"), a => ({
    title: a.querySelector(".side-text").textContent, href: a.getAttribute("href")
  }));
  pages.push({title: labels.new, href: "/tasks/new"});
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

  function show(items, message) {
    const old = list.children[index]?.getAttribute("href");
    displayed = items;
    list.replaceChildren();
    input.removeAttribute("aria-activedescendant");
    status.hidden = !message;
    status.textContent = message || "";
    items.forEach((item, i) => {
      const row = document.createElement("a");
      row.id = "jump-" + i;
      row.href = item.href;
      row.tabIndex = -1;
      row.setAttribute("role", "option");
      const title = document.createElement("span");
      title.textContent = item.title;
      row.append(title);
      if (item.detail) {
        const meta = document.createElement("small");
        meta.textContent = item.detail;
        row.append(meta);
      }
      row.addEventListener("pointermove", () => { if (index !== i) select(i); });
      list.append(row);
    });
    select(Math.max(0, items.findIndex(x => x.href === old)));
  }

  function cancel() {
    revision++;
    clearTimeout(timer);
    if (request) request.abort();
  }

  function search() {
    cancel();
    const mine = revision;
    const raw = input.value.trim();
    const q = raw.replace(/^[>@]\s*/, "").toLowerCase();
    const local = pages.filter(x => (x.title + " " + x.href).toLowerCase().includes(q));
    if (!local.length && q.length >= 4) {
      // A single edit or adjacent transposition for short navigation labels.
      const close = word => {
        if (Math.abs(word.length - q.length) > 1) return false;
        let i = 0;
        while (i < q.length && word[i] === q[i]) i++;
        return word.slice(i+1) === q.slice(i) || word.slice(i) === q.slice(i+1) ||
          word.slice(i+1) === q.slice(i+1) ||
          (word[i] === q[i+1] && word[i+1] === q[i] && word.slice(i+2) === q.slice(i+2));
      };
      local.push(...pages.filter(x => close(x.title.toLowerCase())));
    }
    if (!q) {
      const pinned = saved("stars").map(x => ({...x, detail:es ? "★ Favorito" : "★ Favourite"}));
      const recent = saved("recent").map(x => ({...x, detail:es ? "Reciente" : "Recent"}));
      const items = [...pinned,...recent,...pages];
      return show(items.filter((x,i) => items.findIndex(y => x.href === y.href) === i));
    }
    if (raw.startsWith(">") && local.length) return show(local);
    const history = {title: labels.history + " · " + q, href: "/tasks?q=" + encodeURIComponent(q) + "#history"};
    show(local, labels.wait);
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
          title:x.title || x.agent, detail:"Chat · " + x.agent,
          href:"/chat?" + new URLSearchParams({agent:x.agent,thread:x.id})
        }));
        show([...local, ...projects, ...tasks, ...threads, history]);
      } catch {
        if (mine === revision) show([...local, history], labels.error);
      } finally {
        clearTimeout(timeout);
      }
    }, 180);
  }

  function open(query) {
    if (dialog.open || document.querySelector("dialog[open]")) return;
    dialog.showModal();
    input.value = typeof query === "string" ? query : "";
    search();
    input.focus();
  }
  // LE-15: inside Learn, Ctrl+K opens Learn's own search (static/learn-search.js); its
  // last row hands the typed words to this one, through HuoJump.open(query).
  window.HuoJump = {open: open};
  const learn = document.getElementById("learn-search");
  document.querySelectorAll("[data-jump]").forEach(button => {
    button.hidden = false;
    button.addEventListener("click", () => open());
  });
  document.addEventListener("keydown", event => {
    if (!learn && (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey &&
        event.key.toLowerCase() === "k" && !event.isComposing) {
      event.preventDefault();
      open();
    }
  });
  input.addEventListener("input", search);
  input.addEventListener("keydown", event => {
    if (event.isComposing) return;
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
