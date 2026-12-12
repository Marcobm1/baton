(function () {
  "use strict";
  const dialog = document.getElementById("workspace-jump");
  if (!dialog || !dialog.showModal) return;
  const input = dialog.querySelector("input");
  const list = dialog.querySelector("#jump-list");
  const status = dialog.querySelector("[role=status]");
  const labels = dialog.dataset;
  const pages = Array.from(document.querySelectorAll("#side-nav a"), a => ({
    title: a.querySelector(".side-text").textContent, href: a.getAttribute("href")
  }));
  pages.push({title: labels.new, href: "/tasks/new"});
  let index = 0, timer, request, revision = 0;

  function select(n) {
    const rows = list.children;
    if (!rows.length) return;
    index = (n + rows.length) % rows.length;
    Array.from(rows).forEach((row, i) => row.setAttribute("aria-selected", String(i === index)));
    input.setAttribute("aria-activedescendant", rows[index].id);
    rows[index].scrollIntoView({block: "nearest"});
  }

  function show(items, message) {
    const old = list.children[index]?.getAttribute("href");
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
    if (!q) return show(pages);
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
        show([...local, ...projects, ...tasks, history]);
      } catch {
        if (mine === revision) show([...local, history], labels.error);
      } finally {
        clearTimeout(timeout);
      }
    }, 180);
  }

  function open() {
    if (dialog.open || document.querySelector("dialog[open]")) return;
    dialog.showModal();
    input.value = "";
    search();
    input.focus();
  }
  document.querySelectorAll("[data-jump]").forEach(button => {
    button.hidden = false;
    button.addEventListener("click", open);
  });
  document.addEventListener("keydown", event => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey &&
        event.key.toLowerCase() === "k" && !event.isComposing) {
      event.preventDefault();
      open();
    }
  });
  input.addEventListener("input", search);
  input.addEventListener("keydown", event => {
    if (event.isComposing) return;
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
