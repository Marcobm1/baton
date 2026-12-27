// HX-75: /settings shows one section at a time, finds a setting by its words and opens the one an
// address points to; and draws what Huo tells about itself: its disk, its programs and its log.
(() => {
  const root = document.querySelector("[data-settings]");
  if (!root) return;
  const T = JSON.parse(document.getElementById("st-strings").textContent);
  const csrf = document.querySelector('meta[name="huo-csrf"]').content;
  const say = (text, words) => Object.entries(words).reduce((out, [k, v]) => out.replace("{" + k + "}", v), text || "");
  const $ = what => root.querySelector(what);
  const panels = [...root.querySelectorAll("[data-panel]")], links = [...root.querySelectorAll("[data-st-to]")];
  // UX-05. The pane can cross this breakpoint when just the history column moves.
  const compact = () => getComputedStyle(root).getPropertyValue("--settings-single").trim() === "1";
  const make = (tag, cls = "", text = "") => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  async function api(path, body) {
    const answer = await fetch("/api/settings/" + path, body === undefined ? {cache: "no-store"} : {
      method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(body)});
    const got = await answer.json().catch(() => ({}));       // silent: the status says it
    if (!answer.ok) throw new Error(got.detail || "HTTP " + answer.status);
    return got;
  }

  // ---------------------------------------------------------------- sections
  const started = {};
  function show(name) {
    const panel = panels.find(one => one.dataset.panel === name);
    if (panel) root.dataset.now = name; else delete root.dataset.now;
    panels.forEach(one => one.classList.toggle("is-now", one === panel));
    links.forEach(link => link.dataset.stTo === name ? link.setAttribute("aria-current", "true") : link.removeAttribute("aria-current"));
    $("[data-st-back]").hidden = !panel;
    if (panel && starts[name] && !started[name]) { started[name] = true; starts[name](); }
    return panel;
  }
  // Where the address points: a section (#s-look), one row of any of them (#own-chat_names) or nothing.
  function go(first) {
    let id = "";
    try { id = decodeURIComponent(location.hash.slice(1)); } catch { /* silent: an address nobody wrote */ }
    const target = id && document.getElementById(id), panel = target && target.closest("[data-panel]");
    if (!panel || !root.contains(panel)) {
      show(root.dataset.open || (compact() ? "" : panels[0].dataset.panel));
      delete root.dataset.open;
      const told = first && $(".st-panel.is-now :is(.mach-ok, .warn, .mach-token)");
      if (told) told.scrollIntoView({block: "center"});
      return;
    }
    const other = root.dataset.now !== panel.dataset.panel;
    show(panel.dataset.panel);
    if (target === panel) {
      if (first || other) window.scrollTo(0, 0);
      if (!first && other) panel.querySelector("h3").focus({preventScroll: true});
      return;
    }
    for (let box = target.closest("details"); box; box = box.parentElement.closest("details")) box.open = true;
    const row = target.closest(".set-row, .mach-drawer, .agent-row") || target;
    if (!first && compact()) {
      row.tabIndex = -1;
      row.focus({preventScroll: true});
    }
    row.classList.remove("is-found");
    requestAnimationFrame(() => {
      row.scrollIntoView({block: row.offsetHeight > innerHeight * .7 ? "start" : "center"});
      row.classList.add("is-found");
    });
  }
  window.addEventListener("hashchange", () => go(false));
  new ResizeObserver(() => { if (!root.dataset.now && !compact()) go(false); }).observe(root);
  function back() {
    const target = list.hidden ? found.querySelector("a[href='" + CSS.escape(location.hash) + "']") :
      links.find(link => link.dataset.stTo === root.dataset.now);
    history.pushState(null, "", location.pathname);
    show("");
    window.scrollTo(0, 0);
    (target || search).focus();
  }
  $("[data-st-back]").addEventListener("click", event => { event.preventDefault(); back(); });
  root.addEventListener("keydown", event => {
    if (event.key !== "Escape" || event.defaultPrevented || event.isComposing || event.keyCode === 229 ||
        !root.dataset.now || !compact() || event.target.closest("dialog, input, textarea, select, [contenteditable], [aria-expanded=true]") ||
        document.querySelector("dialog[open], :popover-open")) return;
    event.preventDefault();
    back();
  });
  window.addEventListener("popstate", () => { if (!location.hash) go(false); });

  // ------------------------------------------------------------------ search
  const search = $("[data-st-search]"), found = $("[data-st-found]"), none = $("[data-st-none]"), list = $("[data-st-sections]");
  const plain = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  let rows = null;
  function index() {
    rows = [...root.querySelectorAll(".set-row, .mach-drawer, .agent-row")].map(row => {
      const head = row.querySelector("h4, summary > span"), at = row.id || (head && (head.id || head.querySelector("[id]")?.id));
      if (!head || !at || row.hidden) return null;
      const panel = row.closest("[data-panel]"), section = panel.querySelector("h3").textContent;
      return {id: at, name: head.textContent.trim(), section, head: plain(head.textContent), words: plain(section + " " + row.textContent)};
    }).filter(Boolean);
  }
  function look() {
    const words = plain(search.value).split(/\s+/).filter(Boolean);
    list.hidden = !!words.length;
    found.hidden = !words.length;
    if (!words.length) { none.hidden = true; return; }
    if (!rows) index();
    const hits = rows.filter(row => words.every(word => row.words.includes(word)))
      .sort((a, b) => words.every(w => b.head.includes(w)) - words.every(w => a.head.includes(w)));
    found.replaceChildren(...hits.slice(0, 12).map(row => {
      const item = make("li"), link = make("a");
      link.href = "#" + encodeURIComponent(row.id);
      link.append(make("span", "", row.name), make("small", "", row.section));
      link.addEventListener("click", () => { if (location.hash === link.hash) go(false); });       // the same one again
      item.append(link);
      return item;
    }));
    none.hidden = !!hits.length;
  }
  $(".st-search").hidden = false;
  search.addEventListener("input", look);
  search.addEventListener("keydown", event => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Enter") { event.preventDefault(); found.querySelector("a")?.click(); }
    if (event.key === "Escape" && search.value) { event.preventDefault(); search.value = ""; look(); }
    if (event.key === "ArrowDown") { const to = (found.hidden ? list : found).querySelector("a"); if (to) { event.preventDefault(); to.focus(); } }
  });
  $(".st-nav").addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape" && event.target !== search) { event.preventDefault(); search.focus(); return; }
    const all = [...(found.hidden ? list : found).querySelectorAll("a")], at = all.indexOf(document.activeElement);
    if (at < 0 || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    (all[at + (event.key === "ArrowDown" ? 1 : -1)] || (event.key === "ArrowUp" ? search : all[at])).focus();
  });

  // ------------------------------------------------------- what it tells of itself
  const size = bytes => {
    const units = ["B", "KB", "MB", "GB", "TB"];
    let n = bytes, at = 0;
    while (n >= 1024 && at < 4) { n /= 1024; at++; }
    return n.toLocaleString(document.documentElement.lang, {maximumFractionDigits: at < 2 || n >= 100 ? 0 : 1}) + " " + units[at];
  };
  const visible = name => root.dataset.now === name && !document.hidden;
  // Again every so often while its section is on screen; one that failed is asked for again too.
  function every(name, seconds, run) {
    let busy = false;
    const once = async () => {
      if (busy) return;
      busy = true;
      try { await run(); } finally { busy = false; }
    };
    once();
    if (seconds) setInterval(() => { if (visible(name)) once(); }, seconds * 1000);
    return once;
  }

  // HX-89: who the login of GitHub is and what it can do, as GitHub says it.
  function github() {
    const box = $("[data-github]"), said = $("[data-github-said]"), button = $("[data-github-again]");
    box.hidden = false;
    async function ask(body) {
      button.disabled = true;
      said.setAttribute("aria-busy", "true");
      try {
        const got = await api("github", body), who = make("p", "st-github-who" + (got.ok ? "" : " set-warn"));
        who.append(window.HuoIcon.el(got.ok ? "circle-check" : "warn"), make("strong", "", got.text), ...(got.about ? [make("span", "", got.about)] : []));
        const nodes = [who];
        if (got.can.length) { const list = make("ul"); list.append(...got.can.map(text => make("li", "", text))); nodes.push(list); }
        if (got.note) nodes.push(make("p", "", got.note));
        if (got.command) {
          const row = make("div", "out-copy"), text = make("pre"), copy = make("button", "btn ghost small", T.stj_copy);
          text.append(make("code", "", got.command));
          copy.type = "button";
          copy.addEventListener("click", () => window.BatonNotify.copyAndTell(got.command));
          row.append(text, copy);
          nodes.push(row);
        }
        said.replaceChildren(...nodes);
      } catch (error) { said.replaceChildren(make("p", "set-warn", T.stj_failed + " " + error.message)); }
      finally { button.disabled = false; said.removeAttribute("aria-busy"); }
    }
    button.addEventListener("click", () => ask({}));
    ask();
  }

  const starts = {
    git() { github(); },
    keys() { shortcuts(); },
    projects() { window.HuoProjects.mount($("[data-projects]")); },
    mcp() {
      const box = $("[data-mcp]");
      import(box.dataset.mcp).then(m => m.mount(box)).catch(error => { console.warn("The MCP servers failed to load:", error?.name); window.BatonNotify.toast(T.stj_failed, {kind: "bad"}); });
    },
    storage() {
      const box = $("[data-disk]"), line = $("[data-disk-line]");
      box.hidden = false;
      every("storage", 0, async () => {
        try {
          const got = await api("storage"), all = got.parts.reduce((sum, one) => sum + one.bytes, 0);
          const hue = i => "color-mix(in srgb, var(--accent) " + Math.max(16, 100 - i * 17) + "%, var(--track))";
          line.textContent = say(T.stj_disk, {size: size(all), free: size(got.free), total: size(got.total)}) + (got.parts.every(one => one.whole) ? "" : " " + T.stj_disk_part);
          $("[data-disk-bar]").replaceChildren(...got.parts.map((one, i) => {
            const bit = make("span");
            bit.style.setProperty("--hue", hue(i));
            bit.style.flexGrow = one.bytes / Math.max(1, all) * 1000;
            return bit;
          }));
          $("[data-disk-parts]").replaceChildren(...got.parts.map((one, i) => {
            const row = make("div"), mark = make("i");
            mark.style.setProperty("--hue", hue(i));
            row.append(mark, make("dt", "", T["stj_part_" + one.key] || one.key), make("dd", "", (one.whole ? "" : "> ") + size(one.bytes)));
            return row;
          }));
        } catch (error) { line.textContent = T.stj_failed + " " + error.message; }
      });
      cleaning();
    },
    diagnostics() { programs(); log(); }
  };

  // HX-90: the copies that go by themselves, where the new ones live, and the old logs and files.
  function cleaning() {
    const box = $("[data-cleaning]"), said = $("[data-clean-said]"), look = $("[data-clean-look]");
    const old = $("[data-old-files]"), oldLine = $("[data-old-line]"), oldDo = $("[data-old-do]");
    const place = $("[data-copies-place]"), field = $("[data-place-now]"), usual = $("[data-place-usual]"), told = $("[data-place-said]");
    const when = at => new Date(at * 1000).toLocaleString(document.documentElement.lang, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
    // The second press does it; any other thing he does takes it back.
    function twice(button, run) {
      const name = button.textContent;
      let sure = false;
      const back = () => { sure = false; button.textContent = name; button.classList.remove("danger"); };
      button.addEventListener("blur", back);
      button.addEventListener("click", async () => {
        if (!sure) { sure = true; button.textContent = T.clj_sure; button.classList.add("danger"); return; }
        back();
        button.disabled = true;
        try { await run(); } finally { button.disabled = false; }
      });
    }
    function list(title, rows) {
      const part = make("div", "cl-list"), ul = make("ul");
      part.append(make("h5", "", title), ul);
      ul.append(...rows.map(one => {
        const item = make("li"), name = make("span", "", one.name);
        if (one.branch) name.append(" ", make("code", "", one.branch));
        item.append(name, make("small", "", one.why + (one.size ? " · " + size(one.size) : "")));
        return item;
      }));
      return part;
    }
    function report(title, got, would) {
      const part = make("section", "cl-report"), rest = [];
      part.append(make("p", "cl-title", title));
      if (got.gone.length) part.append(list(would ? T.clj_would : T.clj_gone, got.gone));
      else rest.push(would ? T.clj_look_none : T.clj_none_gone);
      if (got.kept.length) part.append(list(would ? T.clj_would_stay : T.clj_kept, got.kept));
      if (got.rest) rest.push(say(T.clj_rest, {n: got.rest}));
      if (rest.length) part.append(make("p", "muted small", rest.join(" · ")));
      return part;
    }
    let state = null;
    function draw() {
      box.hidden = place.hidden = old.hidden = false;
      look.disabled = !state.on || !state.n;
      const last = [["copies", T.clj_part_copies], ["tasks", T.clj_part_tasks]].filter(([key]) => state[key])
        .map(([key, name]) => report(name + " · " + say(T.clj_last, {when: when(state[key].at)}), state[key]));
      said.replaceChildren(...(last.length ? last : [make("p", "muted small", state.on ? state.n ? T.clj_last_none : T.clj_no_copies : T.clj_no_rule)]));
      if (document.activeElement !== field) field.value = state.place || state.usual;
      usual.hidden = !state.place;
      const {logs, files, days} = state.old, all = logs.bytes + files.bytes, some = logs.n + files.n;
      oldLine.textContent = some ? say(T.clj_old, {days, logs: size(logs.bytes), files: size(files.bytes)}) : say(T.clj_old_none, {days});
      const button = make("button", "btn ghost small", say(T.clj_old_do, {size: size(all)}));
      button.type = "button";
      button.dataset.oldDo = "";
      button.hidden = !some;
      twice(button, async () => {
        try {
          const done = await api("cleaning/old", {what: ["logs", "files"]});
          state.old = done.old;
          draw();
          window.BatonNotify.toast([say(T.clj_old_done, {size: size(done.bytes)}), done.left ? say(T.clj_old_left, {n: done.left}) : ""].filter(Boolean).join(" "), {kind: "ok"});
        } catch (error) { window.BatonNotify.toast(error.message, {kind: "bad"}); }
      });
      old.querySelector("[data-old-do]").replaceWith(button);
    }
    look.addEventListener("click", async () => {
      look.disabled = true;
      said.replaceChildren(make("p", "muted small", T.clj_looking));
      try {
        const got = await api("cleaning/look"), part = report(T.clj_part_copies, got, true);
        if (got.gone.length) {
          const go = make("button", "btn ghost small", T.clj_do);
          go.type = "button";
          twice(go, async () => {
            try {
              const done = await api("cleaning/run", {});
              window.BatonNotify.toast(say(T.clj_done, {n: done.gone.length}), {kind: "ok"});
              await read();
            } catch (error) { window.BatonNotify.toast(error.message, {kind: "bad"}); }
          });
          part.append(go);
        }
        said.replaceChildren(part);
      } catch (error) { said.replaceChildren(make("p", "set-warn", T.stj_failed + " " + error.message)); }
      look.disabled = false;
    });
    async function put(where) {
      told.hidden = false;
      try {
        await api("cleaning/place", {place: where});
        told.className = "mach-ok";
        told.textContent = T.clj_place_saved;
        field.removeAttribute("aria-invalid");
        await read(true);
      } catch (error) { told.className = "set-warn"; told.textContent = error.message; field.setAttribute("aria-invalid", "true"); field.focus(); }
    }
    place.querySelector("form").addEventListener("submit", event => { event.preventDefault(); put(field.value); });
    usual.addEventListener("click", () => put(""));
    async function read(field_too) {
      state = await api("cleaning");
      if (field_too) field.value = state.place || state.usual;
      draw();
    }
    read().catch(error => { box.hidden = false; said.replaceChildren(make("p", "set-warn", T.stj_failed + " " + error.message)); });
  }

  // HX-81: press "Change" and then the keys. Esc leaves it as it was.
  function shortcuts() {
    const box = $("[data-keys]"), all = $("[data-keys-reset]"), rows = [...box.querySelectorAll("[data-key]")];
    let now = JSON.parse(document.getElementById("huo-keys").textContent), stop = null;
    const button = (icon, name, press) => {
      const node = make("button", "st-key-act");
      node.type = "button";
      node.append(window.HuoIcon.el(icon));
      node.title = name;
      node.setAttribute("aria-label", name);
      node.addEventListener("click", press);
      return node;
    };
    const own = node => { node.classList.add("is-own"); return node; };        // changed: it always shows the way back
    async function save(row, body) {
      try {
        const got = await api("keys", {name: row ? row.dataset.key : "", ...body});
        now = got.keys;
        window.HuoKey.take(now);
        draw();
        if (got.lost.length) window.BatonNotify.toast(say(T.stj_key_lost, {name: got.lost.join(", ")}));
        else if (!row) window.BatonNotify.toast(T.stj_key_all, {kind: "ok"});
      } catch (error) { draw(); window.BatonNotify.toast(error.message, {kind: "bad"}); }
      row?.querySelector(".st-key-press, .st-key-act")?.focus();
    }
    function record(row, at) {
      stop?.();
      const place = row.querySelector("[data-key-now]"), one = now[row.dataset.key], field = make("button", "st-key-press is-waiting", T.stj_key_press);
      field.type = "button";
      const keys = event => {
        event.preventDefault();
        event.stopPropagation();
        if (event.key === "Escape" && !event.ctrlKey && !event.altKey && !event.metaKey) { stop(); draw(); row.querySelector(".st-key-press, .st-key-act")?.focus(); return; }
        if (/^(Control|Shift|Alt|Meta|AltGraph|Dead|CapsLock)$/.test(event.key)) return;       // still on the way
        const press = window.HuoKey.name(event);
        if (!press || !/^(Ctrl\+|Alt\+|(Shift\+)?F\d)/.test(press)) { field.textContent = T.stj_key_more; return; }
        stop();
        save(row, {keys: at < one.k.length ? one.k.map((k, i) => i === at ? press : k) : [...one.k, press]});
      };
      stop = () => { field.removeEventListener("keydown", keys); stop = null; };
      field.addEventListener("keydown", keys);
      field.addEventListener("blur", () => { if (stop) { stop(); draw(); } });
      place.replaceChildren(field);
      field.focus();
    }
    function draw() {
      rows.forEach(row => {
        const one = now[row.dataset.key], place = row.querySelector("[data-key-now]"), name = row.querySelector("h4").textContent;
        const caps = press => window.HuoKey.parts(press).map(part => make("kbd", "", part));
        if (one.f) { place.replaceChildren(...one.k.flatMap(caps)); return; }
        const shown = one.k.map((press, i) => {
          const node = make("button", "st-key-press");
          node.type = "button";
          node.title = T.stj_key_change;
          node.setAttribute("aria-label", name + ": " + window.HuoKey.parts(press).join(" ") + ". " + T.stj_key_change);
          node.append(...caps(press));
          node.addEventListener("click", () => record(row, i));
          return node;
        });
        if (!shown.length) {
          const none = make("button", "st-key-press is-none", T.stj_key_none);
          none.type = "button";
          none.setAttribute("aria-label", name + ": " + T.stj_key_none + ". " + T.stj_key_change);
          none.addEventListener("click", () => record(row, 0));
          shown.push(none);
        }
        place.replaceChildren(
          ...(one.o ? [own(button("undo", T.stj_key_reset + ": " + name, () => save(row, {reset: true})))] : []), ...shown,
          ...(one.k.length ? [button("x", T.stj_key_drop + ": " + name, () => save(row, {keys: one.k.slice(0, -1)}))] : []));
      });
      all.hidden = !Object.values(now).some(one => one.o);
    }
    all.addEventListener("click", () => save(null, {reset: true}));
    draw();
  }

  function programs() {
    const box = $("[data-programs]"), about = $("[data-programs-huo]"), mine = $("[data-programs-mine]"), top = $("[data-programs-top]");
    box.hidden = false;
    const number = (value, high) => make("span", "st-number" + (high ? " is-high" : ""), value);
    const percent = value => Math.round(value) + " %";
    function row(one) {
      const line = make("li"), name = make("span"), act = make("span", "st-end");
      const title = one.name || one.program;
      if (one.href) { const link = make("a", "", title); link.href = one.href; name.append(link); } else name.append(title);
      const kind = T["stj_kind_" + one.kind];
      name.append(" ", make("small", "", [kind, one.name ? one.program : "", one.parts > 1 ? say(T.stj_parts, {count: one.parts}) : ""].filter(Boolean).join(" · ")));
      if (one.kind === "other") {
        const end = make("button", "btn ghost small", T.stj_end);
        end.type = "button";
        end.addEventListener("click", async () => {
          if (!end.dataset.sure) {                      // the second press ends it
            end.dataset.sure = "1";
            end.textContent = T.stj_end_sure;
            setTimeout(() => { delete end.dataset.sure; end.textContent = T.stj_end; }, 5000);
            return;
          }
          end.disabled = true;
          try { await api("programs/end", {pid: one.pid, since: one.since}); line.remove(); }
          catch (error) { window.BatonNotify.toast(error.message, {kind: "bad"}); }
          finally { end.disabled = false; again(); }
        });
        act.append(end);
      }
      line.append(name, number(percent(one.cpu), one.cpu >= 50), number(size(one.memory)), act);
      return line;
    }
    const again = every("diagnostics", 10, async () => {
      if (mine.querySelector("[data-sure]")) return;      // he is about to press it
      try {
        const got = await api("programs");
        about.textContent = say(T.stj_huo, {cpu: percent(got.huo.cpu), memory: size(got.huo.memory), count: got.mine.length});
        mine.replaceChildren(...got.mine.map(row));
        top.replaceChildren(...got.top.map(one => {
          const line = make("li");
          line.append(make("span", "", one.name), number(percent(one.cpu), one.cpu >= 50), number(size(one.memory)), make("span", "st-end"));
          return line;
        }));
      } catch (error) { about.textContent = T.stj_failed + " " + error.message; }
    });
    $("[data-programs-again]").addEventListener("click", again);
  }

  function log() {
    const box = $("[data-log]"), lines = $("[data-log-lines]"), end = $("[data-log-end]"), find = $("[data-log-find]"), follow = $("[data-log-follow]");
    const levels = [...box.querySelectorAll("[data-log-level]")];
    let level = "all", last = "", turn = 0;
    box.hidden = false;
    async function load() {
      const mine = ++turn;
      try {
        const got = await api("log?" + new URLSearchParams({level, q: find.value.trim()}));
        if (mine !== turn) return;
        const same = JSON.stringify(got.entries.slice(0, 3)) + got.entries.length;
        if (same === last) return;
        last = same;
        const nodes = got.entries.map(one => {
          const line = make("li", one.level === "info" ? "" : "is-" + one.level);
          const at = make("time", "", one.at.slice(5));
          at.dateTime = one.at.replace(" ", "T");
          line.append(at, make("span", "", one.text));
          return line;
        });
        lines.replaceChildren(...(nodes.length ? nodes : [make("p", "", T.stj_log_empty)]));
        end.hidden = !got.more;
        end.textContent = say(T.stj_log_more, {count: got.entries.length});
      } catch (error) {
        if (mine === turn) { last = ""; lines.replaceChildren(make("p", "", T.stj_failed + " " + error.message)); }
      }
    }
    load();
    // It follows while he is at the top, where the latest is: what he reads does not move.
    setInterval(() => { if (visible("diagnostics") && follow.checked && lines.scrollTop < 8 && !String(getSelection())) load(); }, 4000);
    levels.forEach(one => one.addEventListener("click", () => {
      level = one.dataset.logLevel;
      levels.forEach(other => other.setAttribute("aria-pressed", String(other === one)));
      lines.scrollTop = 0;
      load();
    }));
    let timer = 0;
    find.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { lines.scrollTop = 0; load(); }, 250); });
    $("[data-log-copy]").addEventListener("click", () => window.BatonNotify.copyAndTell(
      [...lines.querySelectorAll("li")].map(line => line.firstChild.dateTime.replace("T", " ") + " " + line.lastChild.textContent).join("\n")));
  }

  root.classList.add("is-ready");
  go(true);
})();
