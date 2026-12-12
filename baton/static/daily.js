(() => {
  "use strict";
  const es = document.documentElement.lang === "es";
  const txt = (a,b) => es ? a : b;
  const dialog = document.querySelector("#commands");
  const field = dialog.querySelector("input");
  const nav = dialog.querySelector("nav");
  const status = dialog.querySelector("output");
  const defaults = [...nav.children].map(a => [a.textContent, a.getAttribute("href")]);
  const fold = s => s.normalize("NFD").replace(/\p{M}/gu,"").toLowerCase();
  let choices, controller, partial, returnTo;
  function paint() {
    const q = fold(field.value.trim());
    nav.replaceChildren();
    for (const row of choices) {
      const [label, url] = row;
      // Normalize only labels examined by a search, once per opening.
      if (q && !(row[2] ??= fold(label)).includes(q)) continue;
      const link = document.createElement("a");
      link.textContent = label;
      link.href = url;
      nav.append(link);
      if (nav.childElementCount >= 50) break;
    }
    status.textContent = partial || (nav.childElementCount ? "" : txt("Sin resultados","No results"));
  }
  async function open() {
    if (document.querySelector("dialog[open]")) return;
    returnTo = document.activeElement;
    choices = defaults;
    partial = txt("Buscando…","Searching…");
    paint();
    dialog.showModal();
    field.focus();
    controller = new AbortController();
    try {
      const r = await fetch("/commands",{signal:controller.signal});
      if (!r.ok) throw Error();
      const data = await r.json();
      choices = defaults.concat(data.rows);
      partial = data.partial ? txt("Proyectos incompletos","Partial projects") : "";
    } catch (e) {
      if (e.name === "AbortError") return;
      partial = txt("Solo destinos disponibles","Destinations only");
    }
    paint();
  }
  document.querySelectorAll("[data-palette]").forEach(b => b.onclick = open);
  dialog.querySelector("button").onclick = () => dialog.close();
  dialog.onclose = () => {
    controller?.abort();
    choices = defaults;
    nav.replaceChildren();
    field.value = "";
    returnTo?.focus({preventScroll:true});
  };
  field.oninput = paint;
  document.addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      open();
    }
  });
  dialog.onkeydown = e => {
    if (e.key === "Escape") { e.stopPropagation(); return; }
    if (e.key === "Enter" && e.target === field) nav.firstElementChild?.click();
    if (["ArrowDown","ArrowUp"].includes(e.key)) {
      e.preventDefault();
      const links = [field,...nav.children];
      const i = links.indexOf(e.target);
      links[(i + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length].focus();
    }
  };

  const lane = document.querySelector("[data-lane]");
  if (lane) {
    lane.onchange = () => {
      document.querySelectorAll(".daily-board section").forEach((el,i) =>
        el.classList.toggle("selected", i === +lane.value));
    };
    lane.onchange();
    document.addEventListener("baton:live", lane.onchange);
  }

  // One fixed boundary per visit. Swaps and other tabs never consume this tab's results.
  const cursor = "huo.daily.visit";
  let since = 0;
  try { since = Number(localStorage.getItem(cursor)) || 0; } catch {}
  function recent() {
    const list = document.querySelector("[data-recent]");
    if (!list) return;
    let count = 0;
    for (const row of list.querySelectorAll("[data-finished]")) {
      row.hidden = Number(row.dataset.finished) <= since || count >= 5;
      if (!row.hidden) count++;
    }
    list.querySelector("p").hidden = !!count;
  }
  recent();
  document.addEventListener("baton:live",recent);
  if (document.querySelector("[data-recent]")) {
    const snapshot = +document.querySelector("[data-snapshot]").dataset.snapshot;
    requestAnimationFrame(() => {
      if (!navigator.onLine || document.hidden) return;
      try {
        if (snapshot > Number(localStorage.getItem(cursor))) localStorage.setItem(cursor,String(snapshot));
      } catch {}
    });
  }
  if (document.querySelector("#daily-live")) {
    const expire = () => document.querySelectorAll("[data-expires]").forEach(row => {
      if (+row.dataset.expires <= Date.now()/1000) row.remove();
    });
    setInterval(expire,1000);
    document.addEventListener("baton:live",expire);
  }

  const advice = document.querySelector(".agent-advice");
  if (!advice) return;
  const evidence = JSON.parse(advice.dataset.evidence);
  const form = advice.closest("form");
  const body = advice.querySelector("div");
  function compare() {
    const title = form.elements.title.value;
    const type = /fix|bug|error|fallo|arregl|corr[ií]g/i.test(title) ? "fix" :
      /test|prueba|verific/i.test(title) ? "test" : /doc|readme|manual/i.test(title) ? "docs" : "general";
    const eligible = [];
    form.querySelectorAll('input[name="where"][value^="local:"]:enabled').forEach(radio => {
      const key = radio.value.split(":")[1];
      const data = evidence[key];
      if (!data || data.exhausted || radio.closest("label").hidden) return;
      const [n,score] = data.reviews[type] || [0,0];
      const label = radio.closest("label").querySelector(".c-title").textContent;
      eligible.push({label, n, score, data});
    });
    const rated = eligible.filter(x => x.n >= 3 && !x.data.low && x.data.known).sort((a,b) => b.score-a.score);
    const leader = rated.length >= 2 && rated[0].score > rated[1].score ? rated[0] : null;
    body.replaceChildren();
    const summary = document.createElement("strong");
    summary.textContent = leader ? txt("Sugerencia · ","Suggestion · ") + leader.label :
      txt("Sin una ventaja clara o sin datos suficientes","No clear lead or insufficient evidence");
    body.append(summary);
    const note = document.createElement("p");
    note.textContent = txt("Disponibles · valoraciones humanas de tareas similares en 30 días · mínimo 3 por agente y cuota suficiente",
      "Available · human reviews of similar tasks over 30 days · minimum 3 per agent and sufficient quota");
    body.append(note);
    for (const {label, n, score, data} of eligible) {
      const line = document.createElement("p");
      const capacity = !data.known ? txt("cuota desconocida","quota unknown") :
        data.low ? txt("cuota baja","low quota") : txt("cuota suficiente","sufficient quota");
      line.textContent = label + " · " + capacity + " · " + (n ? score + " · " : "") + "n=" + n;
      body.append(line);
    }
  }
  advice.ontoggle = compare;
  form.addEventListener("input",compare);
  form.addEventListener("change",() => requestAnimationFrame(compare));
})();
