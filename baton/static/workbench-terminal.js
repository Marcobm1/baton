// HX-23: terminals of the PC in the chat's folder, under the conversation or in the panel.
// The shell lives in Huo: this page only draws it (xterm.js), sends the keys and comes back to
// where it was. What was printed before is drawn without answering the questions it may hold.
const FONT = '"IBM Plex Mono", "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace';
const COLOURS = {
  background: "var(--bg)", foreground: "var(--ink)", cursor: "var(--accent)", cursorAccent: "var(--bg)",
  selectionBackground: "var(--accent-soft)", black: "var(--ink)", red: "var(--bad)", green: "var(--ok)", yellow: "var(--warn)",
  blue: "var(--info)", magenta: "color-mix(in srgb, var(--bad) 55%, var(--info))", cyan: "color-mix(in srgb, var(--ok) 50%, var(--info))",
  white: "var(--muted)", brightBlack: "var(--faint)", brightRed: "var(--bad)", brightGreen: "var(--ok)", brightYellow: "var(--warn)",
  brightBlue: "var(--info)", brightMagenta: "color-mix(in srgb, var(--bad) 55%, var(--info))",
  overviewRulerBorder: "var(--bg)", brightCyan: "color-mix(in srgb, var(--ok) 50%, var(--info))", brightWhite: "var(--ink)"};
const KEYS = [["Esc", "\x1b"], ["Tab", "\t"], ["Ctrl", null], ["↑", "\x1b[A"], ["↓", "\x1b[B"], ["←", "\x1b[D"], ["→", "\x1b[C"],
  ["^C", "\x03"], ["|", "|"], ["/", "/"], ["-", "-"], ["~", "~"]];
let loading = null;

export function ready(tools) {
  return loading ||= (async () => {
    const file = name => "/static/" + name + tools.version;
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = file("xterm-6.0.0.css");
    const styled = new Promise((resolve, reject) => { css.onload = resolve; css.onerror = reject; });
    document.head.append(css);
    const [{Terminal}, {FitAddon}, {WebLinksAddon}] = await Promise.all([import(file("xterm-6.0.0.mjs")),
      import(file("xterm-addon-fit-0.11.0.mjs")), import(file("xterm-addon-web-links-0.12.0.mjs")), styled,
      document.fonts.load('13px "IBM Plex Mono"')]);
    return build({...tools, Terminal, FitAddon, WebLinksAddon});
  })().catch(error => { loading = null; throw error; });
}

function build({make, iconButton, failure, addToMessage, t, Terminal, FitAddon, WebLinksAddon}) {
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

  // xterm wants plain colours: the page's own, painted on one pixel and read back.
  function theme() {
    const probe = document.body.appendChild(make("i")), pixel = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
    const read = value => {
      probe.style.color = value;
      pixel.fillStyle = getComputedStyle(probe).color;
      pixel.fillRect(0, 0, 1, 1);
      return "#" + [...pixel.getImageData(0, 0, 1, 1).data].slice(0, 3).map(n => n.toString(16).padStart(2, "0")).join("");
    };
    const out = Object.fromEntries(Object.entries(COLOURS).map(([name, value]) => [name, read(value)]));
    probe.remove();
    return out;
  }
  let typing = null;                     // HX-55: {text, run, done}, for the terminal of the next look
  let wanted = "";                       // HX-38: the terminal asked for by its id, shown at the next look
  const open = new Set();
  const repaint = () => setTimeout(() => { const now = theme(); open.forEach(one => { one.term.options.theme = now; }); }, 60);
  new MutationObserver(repaint).observe(document.documentElement, {attributes: true, attributeFilter: ["class", "data-theme"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", repaint);

  // "localhost" is the PC: from another device it opens in the web view (HX-24).
  function openLink(link) {
    if (!/^https?:/i.test(link)) return;
    const near = host => /^(localhost|.*\.localhost|127\.[\d.]+|0\.0\.0\.0|\[::1?\])$/.test(host);
    if (near(new URL(link).hostname) && !near(location.hostname)) document.dispatchEvent(new CustomEvent("huo:web", {detail: link}));
    else window.open(link, "_blank", "noopener,noreferrer");
  }

  // ------------------------------------------------------------ one terminal
  function screen(info, mine, {ctrl, selected, ended}) {
    const host = make("div", "wb-term");
    const term = new Terminal({fontFamily: FONT, fontSize: touch ? 12 : 13, lineHeight: 1.25, theme: theme(), scrollback: 5000,
      minimumContrastRatio: 4.5, cursorBlink: true, macOptionIsMeta: true, allowProposedApi: false, overviewRuler: {width: 8}});
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.loadAddon(new WebLinksAddon((event, link) => openLink(link)));
    // HX-55: a file named in what a command says opens in the panel.
    term.registerLinkProvider({provideLinks(y, done) {
      const line = term.buffer.active.getLine(y - 1)?.translateToString(true) || "";
      const near = window.HuoFiles ? window.HuoFiles.within(line) : [];
      if (!near.length) { done(undefined); return; }
      window.HuoFiles.known(near.map(one => one.text)).then(found => done(near.filter(one => found[one.text]).map(one => ({
        text: one.text, range: {start: {x: one.at + 1, y}, end: {x: one.at + one.text.length, y}},
        activate: () => window.HuoFiles.open(found[one.text])}))));
    }});
    let stream = null, position = 0, replaying = 0, waiting = "", sending = false, drawn = false, size = "", timer = 0, over = false;

    // One request at a time and in order; what he types meanwhile goes in the next one.
    async function flush() {
      if (sending || !waiting || over) return;
      sending = true;
      const text = waiting.slice(0, 60000);
      waiting = waiting.slice(text.length);
      try { await call(`/${info.id}/input`, {text}); }
      catch (error) { waiting = ""; if (error.status === 404 || error.status === 410) finish(null); else tell(error); }
      finally { sending = false; }
      flush();
    }
    function send(text) { waiting += text; flush(); }
    function finish(code) {
      if (over) return;
      over = true;
      stream?.close();
      stream = null;
      term.options.cursorBlink = false;
      ended(info, code);
    }
    term.onData(data => {
      if (replaying) return;
      send(ctrl() && data.length === 1 ? String.fromCharCode(data.toUpperCase().charCodeAt(0) & 31) : data);
    });
    term.onSelectionChange(() => selected(term.getSelection()));
    term.attachCustomKeyEventHandler(event => {
      const command = event.ctrlKey || event.metaKey;
      if (command && !event.shiftKey && (event.code === "KeyJ" || (event.altKey && event.code === "KeyB"))) return false;   // the page's own
      if (command && event.code === "KeyV") return false;                                     // the browser pastes
      if (command && event.code === "KeyC" && term.hasSelection() && event.type === "keydown") {
        window.BatonNotify.copy(term.getSelection());
        term.clearSelection();
        event.preventDefault();
        return false;
      }
      return true;
    });

    function listen() {
      if (stream || over) return;
      stream = window.BatonStream(() => `/api/terminals/${info.id}/events?after=${position}`, {events: ["end"],
        onEvent(event) {
          const data = JSON.parse(event.data);
          if (event.type === "end") { finish(data.code); return; }
          if (data.reset) term.reset();
          position = Number(event.lastEventId);
          // A terminal this page has just opened asks its first questions to this page.
          const old = data.old && !mine;
          if (old) replaying++;
          term.write(data.text, () => { if (old) replaying--; });
        },
        onError() {                         // refused for good: it was closed on another device, or Huo restarted
          if (stream?.source?.readyState !== EventSource.CLOSED) return;
          call(`?folder=${encodeURIComponent(info.folder)}`).then(({terminals}) => {
            if (!terminals.some(one => one.id === info.id)) finish(null);
          }).catch(() => { /* silent: no network; the stream keeps trying */ });
        }});
    }
    function resize() {
      if (!host.offsetParent) return;
      fit.fit();
      const now = term.cols + "x" + term.rows;
      if (now === size || over) return;
      size = now;
      clearTimeout(timer);
      timer = setTimeout(() => call(`/${info.id}/size`, {cols: term.cols, rows: term.rows})
        .catch(() => { size = ""; /* silent: the next change of size asks again */ }), 150);
    }
    const watch = new ResizeObserver(resize);

    // A finger scrolls the history; a tap still opens the keyboard.
    let at = 0, rest = 0;
    host.addEventListener("touchstart", event => { at = event.touches[0].clientY; rest = 0; }, {passive: true});
    host.addEventListener("touchmove", event => {
      if (event.touches.length !== 1) return;
      const y = event.touches[0].clientY, row = host.clientHeight / term.rows;
      rest += at - y;
      at = y;
      const lines = Math.trunc(rest / row);
      if (!lines) return;
      rest -= lines * row;
      event.preventDefault();
      if (term.buffer.active.type === "normal") term.scrollLines(lines);
      else send((lines > 0 ? "\x1b[B" : "\x1b[A").repeat(Math.abs(lines)));          // less, vim: arrows
    }, {passive: false});

    const one = {info, host, term, send,
      show(focus) {
        host.hidden = false;
        if (!drawn) { drawn = true; term.open(host); watch.observe(host); open.add(one); }
        resize();
        listen();
        if (focus) term.focus();
      },
      hide() { host.hidden = true; stream?.close(); stream = null; },
      dispose() { watch.disconnect(); stream?.close(); stream = null; over = true; open.delete(one); term.dispose(); host.remove(); }};
    return one;
  }

  // ------------------------------------------------ the terminals of one folder
  function mount(body, folder, {hide} = {}) {
    const bar = make("div", "wb-bar wb-term-bar"), strip = make("div", "wb-tabs"), stage = make("div", "wb-term-stage");
    const note = make("div", "wb-term-over"), pick = make("button", "btn small wb-term-pick", t("comment_add")), keys = make("div", "wb-keys");
    strip.setAttribute("role", "tablist");
    strip.setAttribute("aria-label", t("terminal"));
    note.hidden = pick.hidden = true;
    pick.type = "button";
    pick.addEventListener("pointerdown", event => event.preventDefault());           // keep the selection
    pick.addEventListener("click", () => {
      const text = now?.term.getSelection();
      if (!text) return;
      now.term.clearSelection();
      addToMessage("```\n" + text.replace(/\s+$/, "") + "\n```");
    });
    bar.append(strip, iconButton("plus", t("term_new"), () => create()), make("span", "wb-gap"));
    if (hide) bar.append(iconButton("x", t("term_hide"), hide));
    const screens = new Map();
    let list = [], now = null, visible = false, key = "", sticky = false, turn = 0;

    const ctrlKey = make("button", "wb-key", "Ctrl");
    const setSticky = on => { sticky = on; ctrlKey.setAttribute("aria-pressed", String(on)); };
    if (touch) {
      keys.setAttribute("role", "toolbar");
      keys.setAttribute("aria-label", t("term_keys"));
      for (const [name, code] of KEYS) {
        const button = code === null ? ctrlKey : make("button", "wb-key", name);
        button.type = "button";
        button.addEventListener("pointerdown", event => event.preventDefault());     // the keyboard stays up
        button.addEventListener("click", () => { if (code === null) setSticky(!sticky); else { now?.send(code); now?.term.focus(); } });
        keys.append(button);
      }
      setSticky(false);
    }
    stage.append(note, pick);
    body.append(bar, stage, ...(touch ? [keys] : []));

    const hooks = {
      ctrl() { const was = sticky; if (was) setSticky(false); return was; },
      selected(text) { pick.hidden = !text.trim(); },
      ended(info, code) { info.ended = true; info.code = code; draw(); },
    };
    function draw() {
      strip.replaceChildren(...list.map(info => {
        const on = info.id === now?.info.id, tab = make("div", "wb-tab" + (on ? " is-active" : "") + (info.ended ? " is-over" : ""));
        const name = info.command ? info.name : `${info.name} ${info.number}`, choose = make("button", "wb-tab-name");
        choose.type = "button";
        choose.setAttribute("role", "tab");
        choose.setAttribute("aria-selected", String(on));
        choose.append(make("span", "", name));
        choose.addEventListener("click", () => use(info, true));
        tab.append(choose, iconButton("x", t("term_end", {name}), () => end(info)));
        return tab;
      }));
      const over = now?.info.ended;
      note.hidden = !over;
      if (over) {
        const again = make("button", "btn small", t("term_new"));
        again.type = "button";
        again.addEventListener("click", () => { const old = now.info; end(old, false); create(); });
        note.replaceChildren(make("span", "", now.info.code == null ? t("term_gone") : t("term_over", {code: now.info.code})), again);
      }
    }
    function use(info, focus, mine = false) {
      now?.hide();
      pick.hidden = true;
      let one = screens.get(info.id);
      if (!one) {
        one = screen(info, mine, hooks);
        screens.set(info.id, one);
        stage.prepend(one.host);
      }
      now = one;
      draw();
      if (visible) one.show(focus);
    }
    async function create(focus = true) {
      try {
        const info = await call("", {folder: key});
        if (info.folder !== key) return;
        list.push(info);
        use(info, focus, true);
      } catch (error) { if (list.length) tell(error); else stage.append(failure(error.message, () => { stage.querySelector(".wb-note")?.remove(); create(); })); }
    }
    function end(info, next = true) {
      call(`/${info.id}/close`, {}).catch(tell);
      screens.get(info.id)?.dispose();
      screens.delete(info.id);
      const at = list.indexOf(info);
      list.splice(at, 1);
      if (now?.info.id === info.id) now = null;
      if (now) { draw(); return; }
      const other = list[Math.max(0, at - 1)];
      if (other) use(other, true);
      else if (next) { draw(); hide ? hide() : stage.append(empty()); }
    }
    function empty() {
      const box = make("div", "wb-note wb-term-empty"), button = make("button", "btn small", t("term_new"));
      button.type = "button";
      button.addEventListener("click", () => { box.remove(); create(); });
      box.append(button);
      return box;
    }
    function clear() {
      screens.forEach(one => one.dispose());
      screens.clear();
      stage.querySelectorAll(".wb-note").forEach(box => box.remove());
      list = [];
      now = null;
      draw();
    }
    async function look(focus) {
      const mine = ++turn;
      if (key !== folder()) { clear(); key = folder(); }
      try {
        const got = (await call("?folder=" + encodeURIComponent(key))).terminals;
        if (mine !== turn || !visible) return;
        const known = new Map(list.map(info => [info.id, info]));
        for (const [id, one] of screens) if (!got.some(info => info.id === id) && !one.info.ended) { one.dispose(); screens.delete(id); if (now === one) now = null; }
        list = [...got.map(info => known.get(info.id) || info), ...list.filter(info => info.ended && screens.has(info.id) && !got.some(one => one.id === info.id))];
        const asked = list.find(info => info.id === wanted);
        wanted = "";
        if (typing && (!now || now.info.ended || now.info.command)) {
          const plain = list.filter(info => !info.ended && !info.command).pop();
          if (plain) use(plain, focus); else await create(focus);
        }
        if (typing) { now?.show(focus); await write(); return; }
        if (asked) use(asked, focus, true);
        else if (now) { draw(); now.show(focus); }
        else if (list.length) use(list[list.length - 1], focus);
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
    return {
      show(focus = true) { visible = true; look(focus); above(); },
      hide() { visible = false; turn++; now?.hide(); above(); },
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
