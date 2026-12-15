/* Town Hall orchestration page (HU-03).
 *
 * - Follows the objective's journal over Server-Sent Events, reconnecting with
 *   backoff; the browser resends Last-Event-ID, so no event is missed.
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

  let source = null;
  let delay = 1000;
  function connect() {
    const first = current();
    if (first && first.dataset.closed === "1") { setConn(i18n.ended); return; }
    const url = live.dataset.eventsUrl + "?after=" + encodeURIComponent((first && first.dataset.seq) || "0");
    setConn(i18n.connecting);
    source = new EventSource(url);
    source.onopen = () => { delay = 1000; setConn(i18n.connected); };
    source.addEventListener("journal", schedule);
    source.addEventListener("end", () => {
      source.close();
      setConn(i18n.ended);
      schedule();
    });
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        setConn(i18n.reconnecting);
        setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30000);
      } else {
        setConn(i18n.reconnecting);
      }
    };
  }

  window.addEventListener("resize", () => { window.requestAnimationFrame(drawEdges); });
  drawEdges();
  connect();
})();
