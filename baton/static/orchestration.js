/* Town Hall orchestration page (HU-03).
 *
 * - Follows the objective's journal over Server-Sent Events through BatonStream
 *   (static/stream.js, TL-07): it reopens from the last journal id with back-off
 *   and when the stream goes silent, so no event is missed.
 * - On each new event it fetches the server-rendered live part again and swaps
 *   it in. The HTML comes from Huo's own autoescaped template, never from the
 *   event text, so model output cannot become markup here.
 * - When the decisions on offer change (data-phase) it reloads the page, unless
 *   the owner is filling a form: then it only shows "updated, reload".
 * - Draws the DAG's arrows between task cards (left to right on a wide screen,
 *   top to bottom on a phone).
 */
(function () {
  "use strict";
  const live = document.getElementById("orch-live");
  if (!live) return;
  const body = live.querySelector("[data-orch-body]");
  const conn = live.querySelector("[data-orch-conn]");
  const stale = live.querySelector("[data-orch-stale]");
  const i18n = JSON.parse((document.getElementById("orch-i18n") || {}).textContent || "{}");
  const SVG = "http://www.w3.org/2000/svg";
  let dirty = false;

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("input", () => { dirty = true; });
  });
  document.querySelectorAll("form[data-orch-confirm]").forEach((form) => {
    form.addEventListener("submit", (ev) => {
      if (!window.confirm(form.dataset.orchConfirm)) ev.preventDefault();
    });
  });
  const reloadBtn = live.querySelector("[data-orch-reload]");
  if (reloadBtn) reloadBtn.addEventListener("click", () => window.location.reload());

  function setConn(text) { if (conn) conn.textContent = text || ""; }
  function current() { return body.querySelector(".orch-live-body"); }

  function drawEdges() {
    const dag = body.querySelector("[data-orch-dag]");
    if (!dag) return;
    const svg = dag.querySelector("[data-orch-edges]");
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    const box = dag.getBoundingClientRect();
    const nodes = new Map();
    dag.querySelectorAll("[data-orch-node]").forEach((el) => nodes.set(el.dataset.orchNode, el));
    svg.setAttribute("width", String(dag.scrollWidth));
    svg.setAttribute("height", String(dag.scrollHeight));
    nodes.forEach((el) => {
      let deps = [];
      try { deps = JSON.parse(el.dataset.deps || "[]"); } catch (_) { deps = []; }
      const to = el.getBoundingClientRect();
      deps.forEach((id) => {
        const from = nodes.get(id);
        if (!from) return;
        const a = from.getBoundingClientRect();
        const ox = dag.scrollLeft - box.left;
        const oy = dag.scrollTop - box.top;
        let d;
        if (to.left >= a.right - 1) {         // side by side: left to right
          const x1 = a.right + ox, y1 = a.top + a.height / 2 + oy;
          const x2 = to.left + ox, y2 = to.top + to.height / 2 + oy;
          const mx = (x1 + x2) / 2;
          d = `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`;
        } else {                               // stacked (phone): top to bottom
          const x1 = a.left + a.width / 2 + ox, y1 = a.bottom + oy;
          const x2 = to.left + to.width / 2 + ox, y2 = to.top + oy;
          const my = (y1 + y2) / 2;
          d = `M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}`;
        }
        const path = document.createElementNS(SVG, "path");
        path.setAttribute("d", d);
        svg.appendChild(path);
      });
    });
  }

  async function refresh() {
    const before = current();
    const res = await fetch(live.dataset.liveUrl, { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) throw new Error("Live refresh failed");
    const doc = new DOMParser().parseFromString(await res.text(), "text/html");
    const next = doc.querySelector(".orch-live-body");
    if (!next || !before || Number(next.dataset.seq) < Number(before.dataset.seq)) return;
    if (next.dataset.seq === before.dataset.seq && next.dataset.phase === before.dataset.phase) return;
    if (next.dataset.phase !== before.dataset.phase) {
      if (!dirty) { window.location.reload(); return; }
      if (stale) stale.hidden = false;
    }
    // Keep open <details> open across the swap.
    const open = new Set(Array.from(body.querySelectorAll("[data-orch-node] details[open]"))
      .map((d) => d.closest("[data-orch-node]").dataset.orchNode));
    before.replaceWith(document.importNode(next, true));
    body.querySelectorAll("[data-orch-node]").forEach((el) => {
      if (open.has(el.dataset.orchNode)) {
        const det = el.querySelector("details");
        if (det) det.open = true;
      }
    });
    drawEdges();
  }

  let timer = null;
  let refreshing = false;
  let pending = false;
  function schedule() {
    // Events during a fetch (including end) need one trailing refresh.
    if (refreshing) { pending = true; return; }
    if (timer !== null) return;
    timer = setTimeout(async () => {
      timer = null;
      refreshing = true;
      try {
        await refresh();
      } catch (_) {
        if (stale) stale.hidden = false;
      } finally {
        refreshing = false;
        if (pending) { pending = false; schedule(); }
      }
    }, 250);
  }

  // TL-07: BatonStream resumes from the last journal id, backs off and reopens a
  // stream that went silent (the server pings every 15 s).
  let source = null;
  function connect() {
    const first = current();
    if (first && first.dataset.closed === "1") { setConn(i18n.ended); return; }
    if (!window.BatonStream) return;
    setConn(i18n.connecting);
    source = new window.BatonStream(live.dataset.eventsUrl, {
      events: ["journal", "end"],
      resumeParam: "after",
      lastId: (first && first.dataset.seq) || "0",
      onOpen: () => setConn(i18n.connected),
      onEvent: ev => {
        if (ev.type === "end") { source.close(); setConn(i18n.ended); }
        schedule();
      },
      onError: () => setConn(i18n.reconnecting),
    });
  }

  window.addEventListener("resize", () => { window.requestAnimationFrame(drawEdges); });
  drawEdges();
  connect();
})();

/* HX-05: saved teams and "before you approve", on the mandate form. A team only writes in the
 * fields; approving is still the box and the button. The preview asks again when a limit changes. */
(function () {
  "use strict";
  const form = document.querySelector("form[data-mandate]");
  if (!form) return;
  const say = JSON.parse(document.getElementById("orch-i18n").textContent);
  const box = form.querySelector("[data-teams]"), pick = form.querySelector("[data-team]"), note = form.querySelector("[data-team-note]");
  const forget = form.querySelector("[data-team-forget]"), before = form.querySelector("[data-mandate-preview]");
  const numbers = ["max_attempts", "max_concurrent", "max_turns", "max_minutes", "hours"], switches = ["review_each_attempt", "allow_replanning"];
  const field = (name) => form.elements[name];
  const leads = () => Array.from(form.querySelectorAll('input[name="leads"]'));
  let saved = [], timer = 0, turn = 0;

  async function ask(url, options) {
    const res = await fetch(url, Object.assign({ credentials: "same-origin", cache: "no-store" }, options));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : say.team_failed);
    return data;
  }
  const headers = { "Content-Type": "application/json", "X-Baton-CSRF": form.elements.csrf.value };
  function team() {
    const out = { worker: field("worker").value, worker_model: field("worker_model").value.trim(),
      leads: leads().filter((one) => one.checked).map((one) => one.value) };
    numbers.forEach((name) => { out[name] = Number(field(name).value); });
    switches.forEach((name) => { out[name] = field(name).checked; });
    return out;
  }
  function fill(one) {
    const known = Array.from(field("worker").options).some((o) => o.value === one.worker);
    if (known) { field("worker").value = one.worker; field("worker_model").value = one.worker_model; }
    leads().forEach((lead) => { lead.checked = one.leads.includes(lead.value); });
    numbers.forEach((name) => { field(name).value = one[name]; });
    switches.forEach((name) => { field(name).checked = one[name]; });
    field("approve").checked = false;              // other people, other limits: he reads them again
    note.textContent = known ? say.team_filled : say.team_partly;
    look();
  }
  function draw(chosen) {
    pick.replaceChildren(pick.options[0], ...saved.map((one) => new Option(one.name, one.id)));
    pick.value = chosen ? String(chosen) : "";
    forget.hidden = !pick.value;
  }
  pick.addEventListener("change", () => {
    const one = saved.find((s) => String(s.id) === pick.value);
    forget.hidden = !one;
    note.textContent = "";
    if (one) fill(one);
  });
  form.querySelector("[data-team-save]").addEventListener("click", async () => {
    const now = saved.find((s) => String(s.id) === pick.value);
    const name = window.prompt(say.team_name, now ? now.name : "");
    if (!name || !name.trim()) return;
    try {
      const one = await ask("/api/teams", { method: "POST", headers, body: JSON.stringify({ name, team: team() }) });
      saved = (await ask("/api/teams")).teams;
      draw(one.id);
      note.textContent = say.team_saved;
    } catch (error) { note.textContent = error.message; }
  });
  forget.addEventListener("click", async () => {
    const one = saved.find((s) => String(s.id) === pick.value);
    if (!one || !window.confirm(say.team_forget_ask.replace("{name}", one.name))) return;
    try {
      await ask("/api/teams/" + one.id, { method: "DELETE", headers });
      saved = saved.filter((s) => s !== one);
      draw("");
      note.textContent = say.team_forgotten;
    } catch (error) { note.textContent = error.message; }
  });

  async function look() {
    const mine = ++turn, now = team();
    if (!numbers.every((name) => field(name).checkValidity() && Number.isInteger(now[name]))) return;
    const query = new URLSearchParams({ worker: now.worker, worker_model: now.worker_model });
    numbers.forEach((name) => query.set(name, now[name]));
    try {
      const lines = (await ask(form.dataset.preview + "?" + query)).lines;
      if (mine !== turn) return;
      before.querySelector("ul").replaceChildren(...lines.map((line) => {
        const li = document.createElement("li");
        li.textContent = line.text;
        if (line.kind) li.className = "is-" + line.kind;
        return li;
      }));
      before.hidden = !lines.length;
    } catch (_) { if (mine === turn) before.hidden = true; }   // an extra: approving does not need it
  }
  form.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(look, 300); });
  look();
  ask("/api/teams").then((got) => { saved = got.teams; draw(""); box.hidden = false; }).catch(() => {});
})();
