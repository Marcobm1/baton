// HX-23: terminals of the PC in the chat's folder, under the conversation or in the panel.
// The shell lives in Huo: this page only draws it, sends the keys and comes back to where it was.
// What was printed before is drawn without answering the questions it may hold. One terminal is
// workbench-screen.js; here are the tabs, those that share the space (HX-71) and the phone's keys.
// The keys a phone has not. An arrow is written as the program asked for it, and with what is held.
const KEYS = [["Esc", "\x1b"], ["Tab", "\t"], ["Ctrl", null], ["↑", "\x1b[A"], ["↓", "\x1b[B"], ["←", "\x1b[D"], ["→", "\x1b[C"],
  ["^C", "\x03"], ["paste", null], ["Alt", null], ["|", "|"], ["/", "/"], ["-", "-"], ["~", "~"],
  ["Home", "\x1b[H"], ["End", "\x1b[F"], ["PgUp", "\x1b[5~"], ["PgDn", "\x1b[6~"]];
const TOGETHER = 4;                      // terminals side by side, as T3 Code
const GROUPS = "huo-terminal-groups";
let loading = null;

export function ready(tools) {
  return loading ||= (async () => {
    const file = name => "/static/" + name + tools.version;
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = file("xterm-6.0.0.css");
    const styled = new Promise((resolve, reject) => { css.onload = resolve; css.onerror = reject; });
    document.head.append(css);
    const [{Terminal}, {FitAddon}, {WebLinksAddon}, {SearchAddon}, {terminals}] = await Promise.all([import(file("xterm-6.0.0.mjs")),
      import(file("xterm-addon-fit-0.11.0.mjs")), import(file("xterm-addon-web-links-0.12.0.mjs")), import(file("xterm-addon-search-0.16.0.mjs")),
      import(file("workbench-screen.js")), styled, document.fonts.load('13px "IBM Plex Mono"')]);
    return build({...tools, Terminal, FitAddon, WebLinksAddon, SearchAddon}, terminals);
  })().catch(error => { loading = null; throw error; });
}

function build(tools, terminals) {
  const {make, iconButton, failure, t} = tools;
  const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const touch = matchMedia("(pointer: coarse)").matches;
  async function call(path, body) {
    const response = await fetch("/api/terminals" + path, body === undefined ? {cache: "no-store"} : {
      method: "POST", headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(data.detail || t("failed")), {status: response.status});
    return data;
  }
  const tell = error => window.BatonNotify.toast(error.message, {kind: "bad"});
  const {screen, letters} = terminals({...tools, call, tell, touch});
  let typing = null;                     // HX-55: {text, run, done}, for the terminal of the next look
  let wanted = "";                       // HX-38: the terminal asked for by its id, shown at the next look
  // On a phone each one has the whole space; the groups wait for a wider screen.
  const roomy = matchMedia("(min-width: 600px)");
  const nameOf = info => info.title || (info.command ? info.name : `${info.name} ${info.number}`);
  function kept() { try { return JSON.parse(localStorage.getItem(GROUPS)) || {}; } catch { return {}; } }

  // ------------------------------------------------ the terminals of one folder
  function mount(body, folder, {hide} = {}) {
    const bar = make("div", "wb-bar wb-term-bar"), strip = make("div", "wb-tabs"), stage = make("div", "wb-term-stage"), keys = make("div", "wb-keys");
    strip.setAttribute("role", "tablist");
    strip.setAttribute("aria-label", t("terminal"));
    const beside = iconButton("split-beside", t("term_beside") + " (Ctrl+Shift+D)", () => split("row"));
    const stack = iconButton("split-stack", t("term_stack") + " (Ctrl+Shift+E)", () => split("column"));
    const more = iconButton("more", t("term_more"), () => window.HuoMenu.open(more, t("term_more"), options()));
    more.setAttribute("aria-haspopup", "menu");
    bar.append(strip, iconButton("plus", t("term_new"), () => create()), make("span", "wb-gap"), beside, stack, more);
    if (hide) bar.append(iconButton("x", t("term_hide"), hide));
    const screens = new Map();
    let list = [], groups = [], now = null, visible = false, key = "", turn = 0, shells = [], shell = "", naming = null;

    // ------------------------------------------------ the keys of a phone
    const held = {ctrl: false, alt: false}, holds = {ctrl: make("button", "wb-key", "Ctrl"), alt: make("button", "wb-key", "Alt")};
    const hold = (name, on) => { held[name] = on; holds[name].setAttribute("aria-pressed", String(on)); };
    // What he holds counts for the next key, typed or pressed here.
    function withHeld(data) {
      const {ctrl, alt} = held, arrow = data.match(/^\x1b\[([A-DFH])$/);
      if (arrow && (ctrl || alt)) data = `\x1b[1;${1 + (alt ? 2 : 0) + (ctrl ? 4 : 0)}${arrow[1]}`;
      else if (arrow && now?.term.modes.applicationCursorKeysMode) data = "\x1bO" + arrow[1];
      else if (data.length === 1) data = (alt ? "\x1b" : "") + (ctrl ? String.fromCharCode(data.toUpperCase().charCodeAt(0) & 31) : data);
      else return data;
      if (ctrl) hold("ctrl", false);
      if (alt) hold("alt", false);
      return data;
    }
    if (touch) {
      keys.setAttribute("role", "toolbar");
      keys.setAttribute("aria-label", t("term_keys"));
      for (const [name, code] of KEYS) {
        const hand = name.toLowerCase(), button = holds[hand] || make("button", "wb-key", name === "paste" ? t("term_paste") : name);
        button.type = "button";
        button.addEventListener("pointerdown", event => event.preventDefault());     // the keyboard stays up
        button.addEventListener("click", () => {
          if (holds[hand]) hold(hand, !held[hand]);
          else if (name === "paste") now?.paste();
          else { now?.send(withHeld(code)); now?.term.focus(); }
        });
        keys.append(button);
      }
      hold("ctrl", false);
      hold("alt", false);
    }
    body.append(bar, stage, ...(touch ? [keys] : []));

    // ------------------------------------------------ those that share the space
    const groupOf = id => groups.find(group => group.ids.includes(id));
    const together = () => { const group = now && groupOf(now.info.id); return group && roomy.matches ? group.ids : now ? [now.info.id] : []; };
    function keep() {
      const all = kept();
      delete all[key];
      const shared = groups.filter(group => group.ids.length > 1);
      try { localStorage.setItem(GROUPS, JSON.stringify(Object.fromEntries([[key, {groups: shared, now: now?.info.id || ""}], ...Object.entries(all)].slice(0, 12)))); } catch { /* This page only. */ }
    }
    // Every terminal of the list is in one group, in the order of its first.
    function settle(from = groups) {
      const free = new Set(list.map(info => info.id)), next = [];
      for (const group of from) {
        const ids = (Array.isArray(group.ids) ? group.ids : []).filter(id => free.delete(id)).slice(0, TOGETHER);
        if (!ids.length) continue;
        const sizes = Array.isArray(group.sizes) && group.sizes.length === ids.length && group.sizes.every(n => n > 0) ? group.sizes : ids.map(() => 1);
        next.push({ids, dir: group.dir === "column" ? "column" : "row", sizes});
      }
      const placed = new Set(next.flatMap(group => group.ids)), at = id => list.findIndex(info => info.id === id);
      list.forEach(info => { if (!placed.has(info.id)) next.push({ids: [info.id], dir: "row", sizes: [1]}); });
      groups = next.sort((a, b) => Math.min(...a.ids.map(at)) - Math.min(...b.ids.map(at)));
    }
    function leave(id) {
      const group = groupOf(id);
      if (!group) return;
      group.ids.splice(group.ids.indexOf(id), 1);
      group.sizes = group.ids.map(() => 1);
      groups = groups.filter(one => one.ids.length);
    }
    function join(id, beside_, dir) {
      leave(id);
      const group = groupOf(beside_);
      group.ids.splice(group.ids.indexOf(beside_) + 1, 0, id);
      group.sizes = group.ids.map(() => 1);
      if (dir) group.dir = dir;
    }
    // The panes of the group on the page in their order, with an edge to drag between two.
    function arrange() {
      const ids = together(), group = now && groupOf(now.info.id);
      stage.querySelectorAll(".wb-term-grip").forEach(edge => edge.remove());
      stage.classList.toggle("is-column", group?.dir === "column");
      stage.classList.toggle("is-shared", ids.length > 1);
      for (const [id, one] of screens) if (!ids.includes(id)) one.pane.hidden = true;
      let at = stage.firstChild;
      ids.forEach((id, i) => {
        const {pane} = screens.get(id);
        pane.style.flexGrow = ids.length > 1 ? group.sizes[i] : 1;
        pane.classList.toggle("is-now", id === now.info.id);
        for (const node of i ? [edge(group, i), pane] : [pane]) {
          if (node === at) at = at.nextSibling; else stage.insertBefore(node, at);
        }
      });
    }
    function edge(group, i) {
      const line = make("div", "wb-term-grip"), sides = () => [group.ids[i - 1], group.ids[i]].map(id => screens.get(id).pane);
      line.tabIndex = 0;
      line.setAttribute("role", "separator");
      line.setAttribute("aria-orientation", group.dir === "row" ? "vertical" : "horizontal");
      line.setAttribute("aria-label", t("term_share"));
      line.setAttribute("aria-valuemin", 15);
      line.setAttribute("aria-valuemax", 85);
      const part = () => group.sizes[i - 1] / (group.sizes[i - 1] + group.sizes[i]);
      function share(first) {
        const both = group.sizes[i - 1] + group.sizes[i];
        first = Math.max(.15, Math.min(.85, first));
        group.sizes[i - 1] = both * first;
        group.sizes[i] = both * (1 - first);
        sides().forEach((pane, n) => { pane.style.flexGrow = group.sizes[i - 1 + n]; });
        line.setAttribute("aria-valuenow", Math.round(first * 100));
      }
      share(part());
      line.addEventListener("pointerdown", event => {
        event.preventDefault();
        line.setPointerCapture(event.pointerId);
        const row = group.dir === "row", from = row ? event.clientX : event.clientY, was = part();
        const room = sides().reduce((sum, pane) => sum + (row ? pane.offsetWidth : pane.offsetHeight), 0);
        const move = next => share(was + ((row ? next.clientX : next.clientY) - from) / room);
        line.addEventListener("pointermove", move);
        line.addEventListener("lostpointercapture", () => { line.removeEventListener("pointermove", move); keep(); }, {once: true});
      });
      line.addEventListener("keydown", event => {
        const step = {ArrowLeft: -.05, ArrowUp: -.05, ArrowRight: .05, ArrowDown: .05}[event.key];
        if (step) { event.preventDefault(); share(part() + step); keep(); }
      });
      return line;
    }

    // ------------------------------------------------ what they print: one stream for all
    let stream = null, heard = [];
    function hear() {
      const on = visible ? together().filter(id => !screens.get(id).over) : [];
      if (on.length && stream && on.every(id => heard.includes(id))) return;
      stream?.close();
      stream = null;
      heard = on;
      if (!on.length) return;
      stream = window.BatonStream(() => "/api/terminals/events?of=" + on.filter(id => screens.has(id)).map(id => id + ":" + screens.get(id).place()).join(), {events: ["end"],
        onEvent(event) {
          const data = JSON.parse(event.data);
          screens.get(data.id)?.take(event.type, data);
        }});
    }

    // ------------------------------------------------ the tabs
    const hooks = {
      held: withHeld,
      picked(info) { if (now?.info.id !== info.id && screens.has(info.id)) { now = screens.get(info.id); mark(); keep(); } },
      ended(info, code) { info.ended = true; info.code = code; draw(); hear(); },
      again(info) { again(info); },
      split: dir => split(dir), move: by => move(by), create: () => create(),
    };
    function mark() {
      for (const [id, one] of screens) one.pane.classList.toggle("is-now", id === now?.info.id);
      draw();
    }
    function tab(info) {
      const on = info.id === now?.info.id, box = make("div", "wb-tab" + (on ? " is-active" : "") + (info.ended ? " is-over" : ""));
      const name = nameOf(info), choose = make("button", "wb-tab-name");
      if (naming?.info.id === info.id) { box.append(naming.input); return box; }
      choose.type = "button";
      choose.title = name;
      choose.setAttribute("role", "tab");
      choose.setAttribute("aria-selected", String(on));
      choose.tabIndex = on || !now ? 0 : -1;
      choose.append(make("span", "", name));
      choose.addEventListener("click", () => use(info, true));
      choose.addEventListener("dblclick", () => rename(info));
      choose.addEventListener("keydown", event => {
        const step = {ArrowRight: 1, ArrowLeft: -1}[event.key];
        if (event.key === "F2") { event.preventDefault(); rename(info); }
        if (step) { event.preventDefault(); move(step, false); strip.querySelector("[aria-selected=true]")?.focus(); }
      });
      box.addEventListener("contextmenu", event => { event.preventDefault(); window.HuoMenu.open(choose, name, about(info)); });
      box.append(choose, iconButton("x", t("term_end", {name}), () => end(info)));
      return box;
    }
    const byId = id => list.find(info => info.id === id);
    function draw() {
      const writing = naming && document.activeElement === naming.input;
      strip.replaceChildren(...groups.flatMap(group => {
        const tabs = group.ids.map(id => tab(byId(id)));
        if (tabs.length < 2 || !roomy.matches) return tabs;
        const box = make("div", "wb-tab-group");
        box.setAttribute("role", "presentation");
        box.append(...tabs);
        return [box];
      }));
      if (writing) naming.input.focus();
      screens.forEach(one => one.pane.setAttribute("aria-label", nameOf(one.info)));
      const full = !now || !roomy.matches || groupOf(now.info.id).ids.length >= TOGETHER;
      beside.disabled = stack.disabled = full;
      beside.hidden = stack.hidden = !roomy.matches;
      more.disabled = !now;
      strip.querySelector(".is-active")?.scrollIntoView({block: "nearest", inline: "nearest"});
    }
    // What can be done with one, from its tab: right-click or a long press.
    function about(info) {
      const group = groupOf(info.id), mine = now && groupOf(now.info.id);
      return [
        {text: t("term_rename"), icon: "edit", run: () => rename(info)},
        ...(roomy.matches && mine && mine !== group && mine.ids.length < TOGETHER ? [{text: t("term_join", {name: nameOf(now.info)}), icon: "split-beside", run: () => { join(info.id, now.info.id); use(info, true); }}] : []),
        ...(roomy.matches && group.ids.length > 1 ? [{text: t("term_apart"), icon: "window", run: () => { leave(info.id); settle(); use(info, true); }}] : []),
        null, {text: t("term_end", {name: nameOf(info)}), icon: "x", run: () => end(info)}];
    }
    function options() {
      const group = groupOf(now.info.id);
      const rows = [
        {text: t("term_find"), icon: "search", hint: "Ctrl+F", run: () => now.find()},
        {text: t("term_all"), icon: "select", hint: "Ctrl+Shift+A", run: () => { now.term.focus(); now.term.selectAll(); }},
        {text: t("term_last"), icon: "down", hint: "Ctrl+Shift+End", run: () => { now.term.scrollToBottom(); now.term.focus(); }},
        ...(window.isSecureContext && navigator.clipboard?.readText ? [{text: t("term_paste"), icon: "paste", hint: "Ctrl+V", run: () => now.paste()}] : []),
        ...(now.info.ended ? [] : [{text: t("term_clear"), icon: "eraser", run: () => now.clear()}]),
        {text: t("term_rename"), icon: "edit", run: () => rename(now.info)},
        null,
        {text: t("term_bigger"), icon: "a-arrow-up", hint: "Ctrl +", run: () => letters(1)},
        {text: t("term_smaller"), icon: "a-arrow-down", hint: "Ctrl −", run: () => letters(-1)},
        ...(together().length > 1 ? [null, {text: t(group.dir === "row" ? "term_turn_stack" : "term_turn_beside"), icon: group.dir === "row" ? "split-stack" : "split-beside",
          run: () => { group.dir = group.dir === "row" ? "column" : "row"; arrange(); keep(); }}] : []),
        ...(shells.length > 1 ? [null, {text: t("term_with"), icon: "terminal", items: shells.map(one => ({text: one.name, on: one.id === shell, run: () => create(true, one.id)}))}] : []),
      ];
      return touch ? rows.map(row => row && {...row, hint: ""}) : rows;
    }
    function rename(info) {
      const input = make("input", "wb-tab-input");
      let done = false;
      input.type = "text";
      input.maxLength = 60;
      input.value = nameOf(info);
      input.setAttribute("aria-label", t("term_name"));
      async function finish(save, back = true) {
        if (done) return;
        done = true;
        naming = null;
        if (save && input.value.trim() !== nameOf(info)) {
          try { info.title = (await call(`/${info.id}/name`, {name: input.value})).title; } catch (error) { tell(error); }
        }
        draw();
        if (back) now?.term.focus();
      }
      input.addEventListener("keydown", event => {
        event.stopPropagation();
        if (event.key === "Enter" && !event.isComposing) { event.preventDefault(); finish(true); }
        if (event.key === "Escape") { event.preventDefault(); finish(false); }
      });
      // Going elsewhere keeps it, and he stays where he went.
      input.addEventListener("blur", () => { if (input.isConnected) finish(Boolean(input.value.trim()), false); });
      naming = {info, input};
      draw();
      input.focus();
      input.select();
    }

    function use(info, focus, mine = false) {
      const group = groupOf(info.id);
      for (const id of roomy.matches ? group.ids : [info.id]) {
        if (!screens.has(id)) screens.set(id, screen(byId(id), mine && id === info.id, hooks));
      }
      now = screens.get(info.id);
      arrange();
      draw();
      keep();
      if (!visible) return;
      for (const id of together()) screens.get(id).show(focus && id === info.id);
      hear();
    }
    async function start(kind) {
      const info = await call("", {folder: key, ...(kind ? {shell: kind} : {})});
      if (kind) shell = kind;
      return info.folder === key ? info : null;
    }
    async function create(focus = true, kind = "") {
      try {
        const info = await start(kind);
        if (!info) return;
        list.push(info);
        settle();
        use(info, focus, true);
      } catch (error) { if (list.length) tell(error); else stage.append(failure(error.message, () => { stage.querySelector(".wb-note")?.remove(); create(); })); }
    }
    async function split(dir) {
      const from = now?.info.id;
      if (!from || !roomy.matches || groupOf(from).ids.length >= TOGETHER) return;
      try {
        const info = await start("");
        if (!info || !groupOf(from)) return;
        list.push(info);
        settle();
        join(info.id, from, dir);
        use(info, true, true);
      } catch (error) { tell(error); }
    }
    // One that ended gives its place to a new one.
    async function again(old) {
      try {
        const info = await start("");
        if (!info) return;
        const group = groupOf(old.id);
        list.push(info);
        group.ids[group.ids.indexOf(old.id)] = info.id;
        drop(old);
        use(info, true, true);
      } catch (error) { tell(error); }
    }
    function move(by, focus = true) {
      const ids = groups.flatMap(group => group.ids), at = ids.indexOf(now?.info.id);
      if (ids.length > 1) use(byId(ids[(at + by + ids.length) % ids.length]), focus);
    }
    function drop(info) {
      call(`/${info.id}/close`, {}).catch(tell);
      screens.get(info.id)?.dispose();
      screens.delete(info.id);
      list.splice(list.indexOf(info), 1);
      if (now?.info.id === info.id) now = null;
    }
    function end(info) {
      const order = groups.flatMap(group => group.ids), mates = groupOf(info.id).ids, near = mates.length > 1 ? mates : order;
      const at = near.indexOf(info.id), next = near[at - 1] || near[at + 1], was = now?.info.id === info.id;
      leave(info.id);
      drop(info);
      if (!was) { arrange(); draw(); keep(); return; }
      if (next) { use(byId(next), true); return; }
      arrange();
      draw();
      keep();
      hear();
      if (hide) hide(); else stage.append(empty());
    }
    function empty() {
      const box = make("div", "wb-note wb-term-empty"), button = make("button", "btn small", t("term_new"));
      button.type = "button";
      button.addEventListener("click", () => { box.remove(); create(); });
      box.append(button);
      return box;
    }
    function clear() {
      stream?.close();
      stream = null;
      screens.forEach(one => one.dispose());
      screens.clear();
      stage.querySelectorAll(".wb-note, .wb-term-grip").forEach(box => box.remove());
      list = [];
      groups = [];
      now = naming = null;
      draw();
    }
    async function look(focus) {
      const mine = ++turn;
      if (key !== folder()) { clear(); key = folder(); }
      try {
        const got = await call("?folder=" + encodeURIComponent(key));
        if (mine !== turn || !visible) return;
        ({shells, shell} = got);
        const known = new Map(list.map(info => [info.id, info])), saved = kept()[key];
        for (const [id, one] of screens) if (!got.terminals.some(info => info.id === id) && !one.info.ended) { one.dispose(); screens.delete(id); if (now === one) now = null; }
        list = [...got.terminals.map(info => known.has(info.id) ? Object.assign(known.get(info.id), {title: info.title}) : info),
          ...list.filter(info => info.ended && screens.has(info.id) && !got.terminals.some(one => one.id === info.id))];
        settle(Array.isArray(saved?.groups) ? saved.groups : groups);        // also what he did in the other place, under the chat or in the panel
        const asked = byId(wanted);
        wanted = "";
        if (typing && (!now || now.info.ended || now.info.command)) {
          const plain = list.filter(info => !info.ended && !info.command).pop();
          if (plain) use(plain, focus); else await create(focus);
        }
        if (typing) { if (now) use(now.info, focus); await write(); return; }
        if (asked) use(asked, focus, true);
        else if (now) use(now.info, focus);
        else if (list.length) use(byId(saved?.now) || list[list.length - 1], focus);
        else if (!stage.querySelector(".wb-note")) await create(focus);
      } catch (error) { if (mine === turn) { clear(); stage.append(failure(error.message, () => { clear(); look(focus); })); } }
    }

    // It waits for the shell to say something: what is typed before that is lost in some.
    async function write() {
      const {text, run, done} = typing, one = now;
      typing = null;
      if (!one) { done("failed"); return; }
      for (let i = 0; i < 60 && !one.term.buffer.active.getLine(0)?.translateToString(true); i++) await new Promise(go => setTimeout(go, 100));
      // Several lines go in as one text where the shell takes them so; elsewhere each one runs, and he is asked.
      if (text.includes("\n") && !one.term.modes.bracketedPasteMode && !run) { done("asks"); return; }
      one.term.paste(text + (run && !one.term.modes.bracketedPasteMode ? "\n" : ""));
      one.term.focus();
      done("typed");
    }

    // The phone's keyboard covers the page instead of making it smaller: stay above it.
    const sheet = body.closest(".workbench"), port = window.visualViewport;
    function above() {
      const covered = visible && sheet && innerWidth < 1100 && port ? Math.max(0, innerHeight - port.height - port.offsetTop) : 0;
      if (sheet) sheet.style.bottom = covered > 60 ? covered + "px" : "";
    }
    port?.addEventListener("resize", above);
    roomy.addEventListener("change", () => { if (visible && now) use(now.info, false); });
    return {
      show(focus = true) { visible = true; look(focus); above(); },
      hide() { visible = false; turn++; hear(); above(); },
      moved() { if (visible) look(false); },
    };
  }

  // ------------------------------------------------------- under the conversation
  function drawer(root, folder, changed) {
    const grip = make("div", "wb-drawer-grip"), inside = make("div", "wb-surface");
    grip.tabIndex = 0;
    grip.setAttribute("role", "separator");
    grip.setAttribute("aria-orientation", "horizontal");
    grip.setAttribute("aria-label", t("resize"));
    root.append(grip, inside);
    const KEY = "huo-terminal-height";
    let tall = 280, shown = false;
    try { tall = Number(localStorage.getItem(KEY)) || 280; } catch { /* This page only. */ }
    function height(px) {
      tall = Math.round(Math.max(180, Math.min(px, root.parentElement.clientHeight * .75)));
      root.style.height = tall + "px";
      grip.setAttribute("aria-valuenow", tall);
    }
    const keep = () => { try { localStorage.setItem(KEY, tall); } catch { /* This page only. */ } };
    grip.addEventListener("pointerdown", event => {
      event.preventDefault();
      grip.setPointerCapture(event.pointerId);
      const from = event.clientY, was = tall, move = next => height(was + from - next.clientY);
      grip.addEventListener("pointermove", move);
      grip.addEventListener("lostpointercapture", () => { grip.removeEventListener("pointermove", move); keep(); }, {once: true});
    });
    grip.addEventListener("keydown", event => {
      const step = {ArrowUp: 24, ArrowDown: -24}[event.key];
      if (step) { event.preventDefault(); height(tall + step); keep(); }
    });
    const handle = {
      isOpen: () => shown,
      open(focus) { shown = true; root.hidden = false; height(tall); view.show(focus); changed(true); },
      hide() { shown = false; root.hidden = true; view.hide(); changed(false); },
      moved() { if (shown) view.moved(); },
    };
    const view = mount(inside, folder, {hide: handle.hide});
    return handle;
  }
  return {mount, drawer, want(id) { wanted = id; }, type(text, run) { return new Promise(done => { typing = {text, run, done}; }); }};
}
