// HX-90: the card of a copy being prepared, in the conversation: the copy itself and his commands for a new one, each
// with how it is, its time and the last lines it printed. The server does the work (`baton/copy_setup.py`) and goes on
// when he looks elsewhere; this only asks how it is. The agent starts when what it waits for is done, or when he says.
(() => {
  const strings = document.getElementById("wb-strings"), root = document.querySelector("[data-chat-root]");
  if (!strings || !root) return;
  const T = JSON.parse(strings.textContent), URL_ = "/api/workbench/copies/setup";
  const t = (key, words = {}) => (T["wb_setup_" + key] || key).replace(/\{(\w+)\}/g, (all, name) => name in words ? words[name] : all);
  const make = (tag, cls = "", text = "") => { const el = document.createElement(tag); if (cls) el.className = cls; if (text) el.textContent = text; return el; };
  const ICONS = {wait: "circle-dashed", going: "", ok: "check", bad: "x", off: "minus"};
  const terminals = !!document.querySelector("[data-terminal-toggle]");
  const spent = n => n < 60 ? t("seconds", {n}) : t("minutes", {m: Math.floor(n / 60), n: n % 60});
  let at = null;                    // the one the first message waits for

  async function call(path, body) {
    const response = await fetch(path, body === undefined ? {cache: "no-store"} : {method: "POST",
      headers: {"Content-Type": "application/json", "X-Baton-CSRF": root.dataset.csrf}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({})), detail = data.detail;
    if (!response.ok) throw Object.assign(new Error(detail?.text || (typeof detail === "string" ? detail : T.wb_failed)), {status: response.status});
    return data;
  }
  const tell = error => window.BatonNotify.toast(error.message, {kind: "bad"});

  function mark(state) {
    const one = make("span", "setup-mark");
    one.setAttribute("role", "img");
    one.setAttribute("aria-label", t("is_" + state));
    if (ICONS[state]) one.append(window.HuoIcon.el(ICONS[state]));
    return one;
  }

  // One card. `now` is what the server says; `on` what each button does.
  function card(now, on) {
    const box = make("section", "setup-card"), head = make("button", "setup-head"), title = make("span", "setup-title"), time = make("span", "setup-time");
    const list = make("ol", "setup-stages"), acts = make("div", "setup-acts"), said = make("span", "sr-only");
    const open = new Map();        // the commands whose lines he asked to see, and how high he made them
    let folded = null, started = false, was = "";
    head.type = "button";
    box.setAttribute("aria-label", t("going"));
    said.setAttribute("role", "status");
    head.addEventListener("click", () => { folded = !box.classList.contains("is-folded"); draw(now); });
    box.append(head, said, list, acts);

    function stage(one) {
      const row = make("li", "setup-stage"), line = make("div", "setup-line"), name = make("span", "setup-name", one.key === "copy" ? t("copy") : one.name), note = make("span", "setup-note");
      row.dataset.state = one.state;
      row.dataset.key = one.key;
      note.textContent = one.why || (one.waits && !started && one.state !== "ok" ? t("waits") : "");
      line.append(mark(one.state), name, note, make("span", "setup-time", one.seconds || one.state === "going" ? spent(one.seconds) : ""));
      row.append(line);
      if (one.key !== "command") return row;
      const tool = (icon, label, act, pressed) => {
        const b = make("button", "setup-tool");
        b.type = "button";
        b.title = label;
        b.setAttribute("aria-label", label + ": " + one.name);
        b.dataset.at = one.id + icon;
        if (pressed !== undefined) b.setAttribute("aria-expanded", String(pressed));
        b.append(window.HuoIcon.el(icon));
        b.addEventListener("click", act);
        line.append(b);
      };
      const whole = open.has(one.id);
      if (one.state !== "wait" && one.why !== T.wb_err_term_many) tool("file", t("output"), () => { if (whole) open.delete(one.id); else open.set(one.id, ""); on.more(open.size > 0); }, whole);
      if (one.terminal && terminals) tool("terminal", t("see"), () => window.HuoTerminal.show(one.terminal));
      const lines = whole ? one.said : one.state === "going" || one.state === "bad" ? one.said.split("\n").slice(-4).join("\n") : "";
      if (lines || whole) {
        const out = make("pre", "setup-out" + (whole ? " is-whole" : ""), lines || t("silent"));
        if (whole) out.tabIndex = 0;
        row.append(out);
        if (whole) {
          out.dataset.of = one.id;
          row.append(window.HuoGrip(out, t("tall"), open.get(one.id), height => open.set(one.id, height)));
          requestAnimationFrame(() => {
            if (!out.style.height) out.style.height = Math.min(out.scrollHeight + 2, 224) + "px";
            out.scrollTop = out.scrollHeight;
          });
        }
      }
      return row;
    }
    function draw(next) {
      now = next;
      const going = now.phase === "going", copy = now.stages[0].state === "ok", held = on.waiting(), focus = box.contains(document.activeElement) ? document.activeElement.dataset.at || "head" : "";
      started = !held;
      const word = t(now.phase === "bad" && !copy ? "bad" : now.phase === "bad" ? held ? "bad" : "ok" : now.phase);
      box.dataset.state = now.phase;
      box.classList.toggle("is-folded", folded ?? (!held && now.phase !== "bad"));
      title.textContent = word;
      time.textContent = spent(now.seconds);
      head.dataset.at = "head";
      head.setAttribute("aria-expanded", String(!box.classList.contains("is-folded")));
      head.replaceChildren(mark(now.phase), title, make("span", "setup-note", now.branch), time, window.HuoIcon.el("down"));
      if (was !== now.phase) { was = now.phase; said.textContent = word; }
      list.querySelectorAll(".setup-out.is-whole").forEach(el => { if (open.has(el.dataset.of)) open.set(el.dataset.of, el.style.height); });
      root.classList.toggle("is-preparing", held);
      const seen = [...list.querySelectorAll(".setup-out.is-whole")].map(el => el.scrollTop + el.clientHeight < el.scrollHeight - 8);
      if (!seen.some(Boolean) && !list.querySelector(".grip.is-held")) list.replaceChildren(...now.stages.map(stage));         // he is reading further up: do not move it
      acts.replaceChildren();
      const button = (key, act, kind = "ghost") => {
        const b = make("button", "btn small " + kind, t(key));
        b.type = "button";
        b.dataset.at = key;
        b.addEventListener("click", () => { acts.querySelectorAll("button").forEach(each => { each.disabled = true; }); act(); });
        acts.append(b);
      };
      if (now.phase === "bad") button("retry", on.retry, held ? "" : "ghost");
      if (held && copy) button("now", on.now);
      if (now.key && terminals && now.phase !== "off") button("terminal", on.terminal);
      if (held) { button("here", on.here); button("cancel", on.cancel); }
      else if (going) button("stop", on.stop);
      else button("hide", on.hide);
      if (focus) box.querySelector(`[data-at="${CSS.escape(focus)}"]`)?.focus();
    }
    return {box, draw: next => draw(next || now)};
  }

  // Follow one until it is over. `wait`: the first message waits for it, and gets how it went: "copy", "here" (no copy: in
  // the folder itself) or "cancel".
  function follow(now, put, still, wait, made) {
    let timer = 0, over = false, more = false, given = !made, turn = 0, done = null;
    const ended = wait ? new Promise((yes, no) => { done = {yes, no}; }) : null;
    const free = () => { done = null; at = null; root.classList.remove("is-preparing"); };
    const settle = how => { if (done) { const {yes} = done; free(); yes(how); one.draw(); } };
    const press = (what, then) => async () => {
      try {
        const next = await call(`${URL_}/${now.id}/${what}`, {});
        turn++;
        now = next;
        if (then) then(next);
        see();
      } catch (error) { tell(error); one.draw(); }
    };
    const gone = how => next => {
      if (next.stays) window.BatonNotify.toast(next.stays, {kind: "info", ms: 9000});
      else if (how === "cancel") window.BatonNotify.toast(t("kept"), {kind: "info"});
      over = true;
      one.box.remove();
      settle(how);
      if (!next.stays && next.key) document.querySelector(`[data-oc-folder] option[value="${CSS.escape(next.key)}"]`)?.remove();
    };
    const one = card(now, {
      waiting: () => !!done,
      more: on => { more = on; clearTimeout(timer); one.draw(); ask(); },
      retry: press("retry"), stop: press("stop"), hide: press("dismiss", () => { over = true; one.box.remove(); }),
      cancel: press("cancel", gone("cancel")), here: press("cancel", gone("here")),
      now: () => settle("copy"),
      terminal: async () => {
        try { await window.HuoTerminal.show((await call("/api/terminals", {folder: now.key})).id); } catch (error) { tell(error); }
        one.draw();
      },
    });
    function see() {
      if (over) return;
      if (!given && now.stages[0].state === "ok") { given = true; made(now); }
      if (!still()) { over = true; if (given) settle("copy"); else later(); return; }      // his other conversation: only what is said when it is made
      one.draw(now);
      if (now.go) settle("copy");
      clearTimeout(timer);
      const its = now.key && document.querySelector(`[data-oc-folder] option[value="${CSS.escape(now.key)}"]`);
      if (its && its.dataset.branch !== now.branch) { its.dataset.branch = now.branch; document.dispatchEvent(new CustomEvent("huo:folder")); }
      if (now.phase === "going" || now.naming) timer = setTimeout(ask, now.seconds < 20 && now.phase === "going" ? 500 : 1500);
    }
    async function later() {
      settle("copy");
      while (!given) {
        await new Promise(next => setTimeout(next, 1500));
        try { now = await call(`${URL_}/${now.id}`); } catch { return; /* It is over, or Huo is not there. */ }
        if (now.stages[0].state === "ok") { given = true; made(now); }
        if (now.phase !== "going") return;
      }
    }
    async function ask() {
      const mine = ++turn;
      try {
        const next = await call(`${URL_}/${now.id}${more ? "?more=true" : ""}`);
        if (mine === turn) { now = next; see(); }
      } catch (error) {
        if (mine !== turn || over) return;
        if (!error.status) { timer = setTimeout(ask, 2000); return; }           // Huo is starting again, or there is no network
        const kept = now.key && await call(`${URL_}?folder=${encodeURIComponent(now.key)}`).catch(() => null);
        if (kept?.setup) { now = kept.setup; see(); return; }
        over = true;
        one.box.remove();
        if (done) { const {no} = done; free(); no(error); }
      }
    }
    put(one.box);
    if (wait) at = {cancel: () => one.box.querySelector('[data-at="cancel"]')?.click()};
    see();
    return ended;
  }

  window.HuoSetup = {
    begin: async (body, put, still, made) => follow(await call("/api/workbench/copies/begin", body), put, still, true, made),
    // A conversation opened again: only while something goes on, or to say what went wrong.
    look: async (folder, put, still) => {
      try {
        const {setup} = await call(`${URL_}?folder=${encodeURIComponent(folder)}`);
        if (setup && still() && (setup.phase === "going" || setup.phase === "bad")) follow(setup, put, still, false, null);
      } catch { /* The conversation is the same without it. */ }
    },
    stop: () => { if (at) at.cancel(); return !!at; },
  };
})();
