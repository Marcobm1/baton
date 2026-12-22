// HX-07: a finished run read again, event by event, and what stands out in it. All of it comes in
// one reply; playing it is only this page moving through what it has. Used by the Work tab and by
// the task's own page (run-replay.js).
const RUN_MS = 20000;

export function draw(place, {id, ask, csrf, t}) {
  const words = (key, values) => Object.entries(values || {}).reduce((text, [k, v]) => text.replace("{" + k + "}", v), t("o_" + key));
  const make = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text) node.textContent = text; return node; };
  const press = (text, cls, act) => { const node = make("button", cls, text); node.type = "button"; node.addEventListener("click", act); return node; };
  const root = make("div", "rp");
  place.append(root);
  root.append(make("p", "rp-note", "…"));
  let play = 0, wait = 0, rows = [], at = 0, paint = () => {};
  const path = "/api/work/task/" + encodeURIComponent(id);
  const here = () => root.isConnected;

  function stop() { clearInterval(play); play = 0; }
  const clock = (one, start) => {
    if (one.at === null || start === null) return t("o_unknown");
    const s = Math.max(0, Math.round(one.at - start)), h = Math.floor(s / 3600);
    return "+" + (h ? h + ":" : "") + String(Math.floor(s / 60) % 60).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  };
  function finding(one) {
    const li = make("li", "rp-find");
    li.dataset.sure = one.sure;
    li.dataset.rule = one.rule;
    const values = {n: "", what: "", time: "", ...one.words};
    let text = one.rule === "opinion" ? values.what : words("r_" + one.rule, values);
    if (!values.what) text = text.replace(/:\s*$/, "");
    const from = make("span", "rp-from");
    from.append(make("span", "rp-sure", t("o_" + one.sure)));
    one.events.slice(0, 4).forEach(n => {
      const jump = press("#" + n, "rp-jump", () => show(n, true));
      jump.setAttribute("aria-label", words("event", {n}));
      from.append(jump);
    });
    if (one.events.length > 4) from.append(make("span", "", "+" + (one.events.length - 4)));
    li.append(make("span", "rp-text", text), from);
    return li;
  }
  function list(items) { const ul = make("ul", "rp-finds"); ul.append(...items.map(finding)); return ul; }
  function part(title, ...inside) { const box = make("section", "rp-part"); box.append(make("h3", "", title), ...inside); return box; }

  function player(data) {
    const box = make("div", "rp-player"), go = press("", "rp-play", () => play ? (stop(), face()) : run());
    const range = make("input"), count = make("span", "rp-count"), line = make("ol", "rp-line");
    range.type = "range"; range.min = "1"; range.max = String(data.events.length); range.value = range.max;
    range.setAttribute("aria-label", t("o_where"));
    function face() {
      const name = t(play ? "o_pause" : "o_play");
      go.replaceChildren(window.HuoIcon.el(play ? "pause" : "play"));
      go.setAttribute("aria-label", name);
      go.title = name;
    }
    rows = data.events.map(one => {
      const li = make("li", "rp-event"), text = make("span", "rp-what");
      li.dataset.kind = one.kind;
      li.dataset.n = one.n;
      if (one.tool) text.append(make("b", "", one.tool), " ");
      text.append(one.text);
      one.kinds.forEach(kind => text.append(" ", make("span", "rp-kind", t("o_k_" + kind))));
      li.append(make("span", "rp-n", "#" + one.n), make("time", "rp-time", clock(one, data.from)), text);
      return {one, li};
    });
    line.append(...rows.map(row => row.li));
    paint = () => {
      const now = rows[at];
      rows.forEach((row, i) => { row.li.classList.toggle("is-ahead", i > at); row.li.classList.toggle("is-now", i === at && at < rows.length - 1); });
      range.value = String(at + 1);
      range.setAttribute("aria-valuetext", words("event", {n: now.one.n}) + ". " + now.one.text);
      count.textContent = words("at", {n: at + 1, all: rows.length}) + " · " + clock(now.one, data.from);
    };
    function run() {
      if (at >= rows.length - 1) at = 0;
      play = setInterval(() => {
        if (!here() || at >= rows.length - 1) { stop(); face(); return; }
        at += 1;
        paint();
        keep(rows[at].li);
      }, Math.min(900, Math.max(60, RUN_MS / rows.length)));
      paint();
      face();
    }
    range.addEventListener("input", () => { stop(); face(); at = Number(range.value) - 1; paint(); keep(rows[at].li); });
    at = rows.length - 1;
    box.append(go, range, count);
    face();
    paint();
    const parts = [box, line];
    if (data.total > data.events.length) parts.push(make("p", "rp-note", words("cut", {n: data.total - data.events.length})));
    return parts;
  }
  // Only its own list moves, never the page under him.
  function keep(li) {
    const line = li.parentElement, top = li.offsetTop - line.offsetTop;
    if (top < line.scrollTop || top + li.offsetHeight > line.scrollTop + line.clientHeight) line.scrollTop = top - line.clientHeight / 2;
  }
  function show(n, focus) {
    stop();
    const i = rows.findIndex(row => row.one.n === n);
    if (i < 0) return;
    at = i;
    paint();
    keep(rows[i].li);
    rows[i].li.classList.remove("is-found");
    void rows[i].li.offsetWidth;            // starts the mark again if it is still there
    rows[i].li.classList.add("is-found");
    if (focus) { rows[i].li.tabIndex = -1; rows[i].li.focus({preventScroll: true}); rows[i].li.scrollIntoView({block: "nearest"}); }
  }

  // ------------------------------------------------------------ another agent's opinion
  function opinions(data) {
    const inside = [];
    if (data.opinion) {
      const said = data.opinion;
      const when = new Date(said.at * 1000).toLocaleString(document.documentElement.lang, {dateStyle: "medium", timeStyle: "short"});
      inside.push(make("p", "rp-note", words("said", {who: said.label, when})), said.findings.length ? list(said.findings) : make("p", "rp-note", t("o_said_none")));
      if (said.dropped) inside.push(make("p", "rp-note", words("dropped", {n: said.dropped})));
    }
    if (data.asking && !data.asking.error) {
      const line = make("p", "rp-note is-asking", words("asking", {who: data.asking.label}));
      line.setAttribute("role", "status");
      inside.push(line);
      const again = () => { if (!here()) return; if (document.hidden) document.addEventListener("visibilitychange", again, {once: true}); else load(true); };
      wait = setTimeout(again, 2000);
    } else if (data.choices.length) {
      const form = make("form", "rp-ask"), who = make("select");
      who.setAttribute("aria-label", t("o_ask_who"));
      data.choices.forEach(c => c.models.forEach(m => who.add(new Option(c.label + " · " + m.label, JSON.stringify([c.agent, m.id])))));
      const send = make("button", "btn ghost small", t(data.opinion ? "o_again" : "o_ask"));
      send.type = "submit";
      form.append(who, send);
      form.addEventListener("submit", async event => {
        event.preventDefault();
        send.disabled = true;
        try {
          const [agent, model] = JSON.parse(who.value);
          await ask(path + "/observe", {method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf()}, body: JSON.stringify({agent, model})});
          if (here()) load(true);
        } catch (error) { send.disabled = false; wrong(form, error.message); }
      });
      inside.push(make("p", "rp-note", t("o_ask_note")), form);
      if (data.asking) wrong(form, data.asking.label + ": " + data.asking.error);
    }
    if (!inside.length) return null;
    const box = part(t("o_ask_title"), ...inside);
    box.classList.add("rp-other");
    return box;
  }
  function wrong(near, text) {
    const line = make("p", "warn rp-wrong", text);
    line.setAttribute("role", "alert");
    near.parentElement?.querySelector(".rp-wrong")?.remove();
    near.after(line);
    if (!near.parentElement) queueMicrotask(() => near.after(line));
  }

  // `again`: only the opinion changed, so what he is looking at stays where it is.
  async function load(again) {
    clearTimeout(wait);
    let data;
    try { data = await ask(path + "/replay"); }
    catch (error) { if (here() && !again) root.replaceChildren(make("p", "warn", error.message)); return; }
    if (!here()) return;
    const other = opinions(data);
    if (again) {
      const was = root.querySelector(".rp-other");
      if (was && other) was.replaceWith(other); else if (other) root.append(other);
      return;
    }
    if (!data.events.length) { root.replaceChildren(make("p", "rp-note", t("o_empty"))); return; }
    const how = data.coverage.source;
    root.replaceChildren(
      make("p", "rp-note", words(how, {n: data.coverage.calls}) + (how === "none" ? "" : " " + t("o_trust"))),
      part(t("o_stands"), data.findings.length ? list(data.findings) : make("p", "rp-note", t("o_nothing"))),
      part(t("o_steps"), ...player(data)), ...(other ? [other] : []));
  }
  load();
}
