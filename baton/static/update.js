// HX-95: Huo's own update, and the one of its app: a round button in the list, the sidebar and
// "More", there only while it has something to say. A press opens a small card with what is new.
//
// The server says how it stands (`update_view.py`); the page adds what only it knows: that it was
// drawn by the version before (live.js), and that he has read what the last one brought.
(() => {
  "use strict";
  const box = document.getElementById("huo-update"), spots = [...document.querySelectorAll("[data-update-spot]")];
  if (!box || !spots.length) return;
  const T = JSON.parse(box.textContent), csrf = document.querySelector("meta[name=huo-csrf]")?.content || "", READ = "huo-update-read";
  let huo = T.now, at = Date.now(), stale = false, app = null, timer = 0, from = null, asked = 0;
  const fill = (text, values) => String(text || "").replace(/\{(\w+)\}/g, (all, key) => values[key] ?? all);
  const kept = value => {
    try { if (value === undefined) return localStorage.getItem(READ); localStorage.setItem(READ, value); } catch { /* silent: no storage, so it is not told twice */ }
    return value === undefined ? huo.version : value;
  };
  if (!kept()) kept(huo.version);                 // the first time here nothing is news

  // ------------------------------------------------------------------ what there is to say
  const spent = () => huo.ago + (Date.now() - at) / 1000;
  const minutes = seconds => Math.max(1, Math.round(seconds / 60));
  /** The one that counts most: {kind, tone, part (0 to 1, or null), of ("huo" or "app")}. */
  function now() {
    const a = app?.update?.state;
    if (stale) return { kind: "reload", tone: "go" };
    if (a === "available" || a === "ready") return { kind: a, tone: "go", of: "app" };
    if (huo.state === "available" && huo.why === "asked") return { kind: "available", tone: "go" };
    if (huo.state === "restarting") return { kind: "restarting", tone: "work", part: null };
    if (huo.state === "testing") return { kind: "testing", tone: "work", part: huo.about ? Math.min(.96, spent() / huo.about) : null };
    if (a === "downloading") return { kind: a, tone: "work", part: (app.update.percent || 0) / 100, of: "app" };
    if (a === "installing") return { kind: a, tone: "work", part: null, of: "app" };
    if (huo.state === "failed") return { kind: "failed", tone: "bad" };
    if (a === "failed") return { kind: a, tone: "bad", of: "app" };
    if (huo.state === "available") return { kind: "available", tone: "wait" };
    if (huo.state === "current" && huo.fresh && kept() !== huo.version) return { kind: "updated", tone: "news" };
    return null;
  }
  const words = one => one.of === "app" ? `${T.app}: ${appLine()}` : T[one.kind];
  const appLine = () => fill(T["app_" + app.update.state], { v: app.update.version || "", n: Math.round(app.update.percent || 0) });

  function draw() {
    const one = now();
    for (const spot of spots) {
      spot.hidden = !one;
      if (!one) continue;
      const said = words(one), ring = spot.querySelector(".up-ring");
      spot.dataset.tone = one.tone;
      spot.classList.toggle("is-spin", one.tone === "work" && one.part === null);
      if (ring) ring.style.setProperty("--part", String(Math.round((one.part ?? .25) * 100)));
      spot.title = said;
      spot.setAttribute("aria-label", said);
      const text = spot.querySelector("[data-update-text]");
      if (text) text.textContent = said;
    }
    document.querySelectorAll("[data-update-dot]").forEach(dot => { dot.hidden = !one || one.tone === "work" || one.tone === "wait"; });
    if (card.matches(":popover-open")) one || stay ? paint() : card.hidePopover();
  }

  // ------------------------------------------------------------------ the card
  const make = (tag, name, text) => { const el = document.createElement(tag); if (name) el.className = name; if (text) el.textContent = text; return el; };
  const card = make("div", "up-card");
  let stay = false;                              // open with nothing left to say: what he is reading stays
  card.id = "up-card";
  card.popover = "auto";
  card.setAttribute("role", "dialog");
  card.setAttribute("aria-label", T.button);
  document.body.append(card);

  function button(text, run, main) {
    const el = make("button", main ? "btn small" : "btn ghost small", text);
    el.type = "button";
    el.addEventListener("click", run);
    return el;
  }
  function go(text) {
    const el = button(text, start, true);
    el.setAttribute("aria-disabled", String(waits()));          // not `disabled`, which would let go of the focus
    return el;
  }
  function link(text, href) {
    const el = make("a", "btn ghost small", text);
    el.href = href;
    return el;
  }
  function bar(part) {
    const el = make("div", "up-bar" + (part === null ? " is-spin" : "")), in_ = make("span");
    in_.style.width = part === null ? "" : Math.round(part * 100) + "%";
    el.append(in_);
    return el;
  }
  function notes() {
    if (!huo.notes?.length) return [];
    const list = make("ul", "up-notes"), repo = /^[\w.-]+\/[\w.-]+$/.test(huo.repo || "") ? huo.repo : "";
    for (const one of huo.notes) {
      const row = make("li"), title = repo ? make("a", "", one.title) : make("span", "", one.title);
      if (repo) { title.href = `https://github.com/${repo}/pull/${Number(one.number)}`; title.target = "_blank"; title.rel = "noopener"; }
      row.append(title);
      list.append(row);
    }
    return [make("h4", "", T.new), list];
  }
  /** HX-94: the conversations at work, which the restart stops, and what becomes of each. */
  function stops() {
    if (!huo.stops?.length || (huo.state !== "available" && huo.state !== "testing")) return [];
    const list = make("ul", "up-notes");
    for (const one of huo.stops) {
      const row = make("li"), name = make(one.href ? "a" : "span", "", one.name);
      if (one.href) name.href = one.href;
      row.append(name, make("small", one.goes_on ? "" : "is-cut", one.goes_on ? T.goes_on : T.cut));
      list.append(row);
    }
    return [make("h4", "", T.stops), list];
  }
  /** He pressed, and the server has not begun yet: at most a few seconds. */
  const waits = () => Date.now() - asked < 15000;
  async function start() {
    if (waits()) return;
    asked = Date.now();
    paint();
    try {
      const answer = await fetch("/api/update", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf }, body: '{"do":"now"}' });
      if (!answer.ok) throw new Error((await answer.json().catch(() => ({}))).detail || String(answer.status));
      setTimeout(load, 1500);
    } catch (error) {
      asked = 0;
      paint();
      window.BatonNotify?.toast(error instanceof TypeError ? T.no_answer : error.message, { kind: "bad" });
    }
  }
  function paint() {
    const state = stale ? "reload" : huo.state === "current" ? (huo.fresh ? "updated" : "current") : huo.state, had = card.contains(document.activeElement);
    const parts = [make("h3", "", T[state] || T.current)], does = make("div", "up-do");
    if (state === "testing") {
      const n = minutes(spent()), m = minutes(huo.about);
      parts.push(bar(huo.about ? Math.min(.96, spent() / huo.about) : null),
        make("p", "", fill(huo.about && m >= n ? T.time_of : T.time, { n, m }) + " · " + T.testing_hint));
    }
    if (state === "restarting") parts.push(bar(null));
    if (state === "failed") {
      parts.push(make("p", "", T.failed_hint));
      does.append(go(T.retry), link(T.why, "/settings#updates"));
    }
    if (state === "available") {
      parts.push(make("p", "", T["why_" + huo.why] || T.why_asked));
      does.append(go(T.go));
    }
    if (state === "reload") does.append(button(T.reload_go, () => location.reload(), true));
    parts.push(...stops(), ...notes());
    if (state !== "failed") does.append(link(T.all, "/settings#brought"));
    if (does.childElementCount) parts.push(does);
    if (app && app.update.state && app.update.state !== "off") {
      const row = make("div", "up-app"), say = make("p"), a = app.update.state;
      say.append(make("strong", "", `${T.app} ${app.version}`), document.createTextNode(appLine()));
      row.append(say);
      if (a === "available") row.append(button(T.app_get, () => window.HuoApp.say({ do: "download" }), true));
      if (a === "ready") row.append(button(window.HuoApp.is === "android" ? T.app_put_android : T.app_put, () => window.HuoApp.say({ do: "install" }), true));
      if (a === "failed") row.append(button(T.retry, () => window.HuoApp.say({ do: "check" })));
      if (a === "downloading") row.append(bar((app.update.percent || 0) / 100));
      parts.push(row);
    }
    card.replaceChildren(...parts);
    if (had && !card.contains(document.activeElement)) card.querySelector("button, a")?.focus();
  }
  function place() {
    if (!from?.isConnected) return;
    const r = from.getBoundingClientRect(), wide = card.offsetWidth, edge = 8, above = r.top - edge * 2;
    if (from.closest(".rail")) {                 // HX-126: beside the rail, up from the button
      card.style.left = r.right + edge * 2 + "px";
      card.style.maxHeight = r.bottom - edge * 2 + "px";
      card.style.top = Math.max(edge, r.bottom - card.offsetHeight) + "px";
      return;
    }
    card.style.left = Math.max(edge, Math.min(innerWidth - wide - edge, r.right - wide)) + "px";
    card.style.maxHeight = Math.max(180, above) + "px";
    card.style.top = Math.max(edge, r.top - card.offsetHeight - edge) + "px";
  }
  for (const spot of spots) {
    spot.setAttribute("aria-haspopup", "dialog");
    spot.setAttribute("aria-controls", card.id);
    spot.setAttribute("aria-expanded", "false");
    spot.addEventListener("click", async () => {
      if (card.matches(":popover-open")) { card.hidePopover(); return; }
      from = spot;
      const one = now();
      stay = one?.kind === "updated";
      paint();
      card.showPopover();
      place();
      card.querySelector("button, a")?.focus({ preventScroll: true });
      if (stay) { kept(huo.version); draw(); }
      await load();                                // with its notes, which only this asks for
      place();
    });
  }
  card.addEventListener("toggle", event => {
    const open = event.newState === "open";
    from?.setAttribute("aria-expanded", String(open));
    if (!open) { stay = false; draw(); }
  });
  card.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();                     // only the card closes, not the list behind it
    card.hidePopover();
    from?.focus({ preventScroll: true });
  });
  addEventListener("resize", () => { if (card.matches(":popover-open")) place(); });

  // ------------------------------------------------------------------ keeping up
  async function load() {
    clearTimeout(timer);
    try {
      const answer = await fetch("/api/update", { credentials: "same-origin", cache: "no-store" });
      if (answer.ok) { huo = await answer.json(); at = Date.now(); if (huo.state !== "available" && huo.state !== "failed") asked = 0; }
    } catch { /* silent: the dot of the connection says it, and this asks again */ }
    draw();
    plan();
  }
  function plan() {
    clearTimeout(timer);
    if (document.hidden) return;
    timer = setTimeout(load, waits() ? 3000 : huo.state === "testing" || huo.state === "restarting" ? 20000 : 120000);
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) clearTimeout(timer); else if (Date.now() - at > 20000) load(); else plan(); });
  // live.js: an answer came from another version than the one that drew this page. With the button in
  // sight it says so, and there is no need of a notice over the page. One in a closed menu is not in sight.
  document.addEventListener("huo:build", event => {
    stale = true;
    draw();
    if (spots.some(spot => spot.checkVisibility() && spot.getBoundingClientRect().right > 0)) event.preventDefault();
  });
  document.addEventListener("huo:shell", event => { app = event.detail; draw(); });
  if (window.HuoApp?.now) app = window.HuoApp.now;
  draw();
  plan();
})();
