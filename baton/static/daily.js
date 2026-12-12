(() => {
  "use strict";
  const $ = id => document.getElementById("daily" + (id ? "-" + id : ""));
  const es = document.documentElement.lang.startsWith("es");
  const t = (a,b) => es ? a : b;
  const labels = JSON.parse($("labels").textContent);
  const read = key => { try { return localStorage.getItem("huo-" + key); } catch { return null; } };
  function persist(key, value) {
    try { localStorage.setItem("huo-" + key, value); } catch { /* Session-only view. */ }
  }
  const last = Number(read("visited")) || 0;
  let revision = 0, pending, timer, offline = false;
  const root = $(""), period = $("period"), focus = $("focus"), heading = root.querySelector(".daily-heading");
  function expand(on) {
    $("list").hidden = !on;
    heading.setAttribute("aria-expanded", String(on));
  }
  function applyFocus() {
    document.querySelectorAll(".project-list").forEach(group => {
      const cards = [...group.querySelectorAll("[data-repository]")];
      cards.forEach(card => { card.hidden = !!focus.value && card.dataset.repository !== focus.value; });
      const empty = cards.length > 0 && cards.every(card => card.hidden);
      group.hidden = empty;
      if (group.previousElementSibling?.matches("h3.group")) group.previousElementSibling.hidden = empty;
    });
  }
  function populate() {
    const chosen = focus.value || sessionStorageValue();
    const seen = new Set();
    focus.length = 1;
    document.querySelectorAll(".project-card[data-repository]").forEach(card => {
      const repo = card.dataset.repository;
      if (seen.has(repo)) return;
      seen.add(repo);
      focus.add(new Option(card.querySelector(".c-name").textContent,repo));
    });
    if (seen.has(chosen)) focus.value = chosen;
    applyFocus();
  }
  function sessionStorageValue() {
    try { return sessionStorage.getItem("huo-focus") || ""; } catch { return ""; }
  }
  function showDetail(item) {
    const drawer = $("drawer");
    drawer.querySelector("[data-path]").textContent = item.repo + " / " + item.agent;
    $("detail").textContent = item.title;
    drawer.querySelector("[data-result]").textContent = (labels[item.status] || item.status) +
      " · " + new Date(item.finished_at * 1000).toLocaleString() +
      (item.merged ? t(" · Integrada"," · Merged") : "");
    const link = drawer.querySelector("[data-open]");
    link.href = "/tasks/" + encodeURIComponent(item.id);
    link.textContent = t("Ver ejecución","View run") + " →";
    drawer.querySelector("[data-new-task]").href = "/tasks/new?repo=" + encodeURIComponent(item.repo);
    drawer.showModal();
  }
  function draw(data) {
    const total = Object.values(data.counts).reduce((a,b) => a+b,0);
    const failed = data.counts.failed || 0;
    $("summary").textContent = period.selectedOptions[0].textContent + " · " +
      (total ? total + t(total === 1 ? " finalizada" : " finalizadas"," finished") : t("Sin novedades","No updates")) +
      (failed ? " · " + failed + t(failed === 1 ? " fallida" : " fallidas"," failed") : "");
    const list = $("items");
    if (list.contains(document.activeElement) || $("drawer").open) return;
    list.replaceChildren();
    for (const item of data.items) {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "daily-row";
      for (const value of [item.repo.split("/").pop(), item.title, labels[item.status] || item.status,
        new Date(item.finished_at * 1000).toLocaleString([], {day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})]) {
        const cell = document.createElement("span");
        cell.textContent = value;
        row.append(cell);
      }
      row.classList.toggle("is-failed", item.status === "failed");
      row.onclick = () => showDetail(item);
      list.append(row);
    }
    if (total > data.items.length) list.append(t("Se muestran las 80 más recientes.","Showing the latest 80."));
    if (!total) list.textContent = t("Las tareas terminadas aparecerán aquí.","Finished tasks will appear here.");
  }
  async function load() {
    const mine = ++revision;
    const today = new Date();
    today.setHours(0,0,0,0);
    const since = {today:today.getTime()/1000,visit:last,week:Math.floor(Date.now()/1000)-604800,all:0}[period.value];
    pending?.abort();
    pending = new AbortController();
    try {
      const response = await fetch("/api/workspace/activity?" + new URLSearchParams({since,repo:focus.value}),
        {cache:"no-store",signal:pending.signal});
      if (!response.ok) throw new Error("activity");
      const data = await response.json();
      if (mine !== revision) return;
      offline = false;
      draw(data);
      if (!focus.value && (period.value === "visit" || !last || read("report") === "1")) persist("visited",data.now);
    } catch (e) {
      if (mine === revision) {
        offline = true;
        $("summary").textContent = t("Sin conexión · Reintentar","Offline · Retry");
      }
    }
  }
  function refresh() {
    clearTimeout(timer);
    timer = setTimeout(() => { if (!document.hidden) load(); }, 180);
  }
  root.hidden = false;
  populate();
  if (!last || read("report") === "1") period.value = "today";
  if (!last) period.querySelector("[value=visit]").disabled = true;
  expand(read("report") === "1");
  period.onchange = load;
  focus.onchange = () => {
    try { sessionStorage.setItem("huo-focus",focus.value); } catch { /* Tab storage is optional. */ }
    applyFocus();
    load();
  };
  heading.onclick = () => {
    if (offline) { load(); return; }
    expand($("list").hidden);
    if (!$("list").hidden) load();
  };
  root.querySelector("[data-daily-settings]").onclick = () => $("settings").showModal();
  for (const key of ["compact","sync","report","remember"]) {
    const box = $(key);
    if (key === "sync" && !window.crypto?.subtle) {
      box.disabled = true;
      box.parentNode.append(t(" (requiere HTTPS o localhost)"," (requires HTTPS or localhost)"));
    }
    box.checked = read(key) === "1";
    box.onchange = () => {
      persist(key, box.checked ? "1" : "0");
      if (key === "compact") document.body.classList.toggle("daily-compact",box.checked);
      if (key === "sync") document.dispatchEvent(new Event("huo:sync"));
      if (key === "report" && box.checked) { period.value = "today"; expand(true); load(); }
      if (key === "remember" && !box.checked) persist("recent","[]");
    };
  }
  document.body.classList.toggle("daily-compact",$("compact").checked);
  document.addEventListener("baton:live", () => {
    const before = focus.value;
    populate();
    if (before !== focus.value || !streaming) refresh();
  });
  let streaming = false;
  document.addEventListener("huo:change", event => {
    streaming = event.detail !== "down";
    if (event.detail === "ready") refresh();
  });
  document.addEventListener("huo:change", event => { if (event.detail === "tasks") refresh(); });
  window.addEventListener("online",refresh);
  window.addEventListener("offline", () => {
    offline = true;
    $("summary").textContent = t("Sin conexión · Reintentar","Offline · Retry");
  });
  // A board can remain open across midnight and changes can arrive while hidden.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  let day = new Date().toDateString();
  setInterval(() => {
    if (document.hidden) return;
    const now = new Date().toDateString();
    if (now !== day) { day = now; refresh(); }
  }, 60000);
  load();
})();
