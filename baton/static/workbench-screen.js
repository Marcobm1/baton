// HX-23, HX-71: one terminal of the page: xterm.js in its pane, the keys that are not the shell's,
// what is pasted, and the search in what it printed. The shell lives in Huo; which terminals there
// are and how they share the space is workbench-terminal.js's.
const FONT = '"IBM Plex Mono", "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace';
const COLOURS = {
  background: "var(--bg)", foreground: "var(--ink)", cursor: "var(--accent)", cursorAccent: "var(--bg)",
  selectionBackground: "var(--accent-soft)", black: "var(--ink)", red: "var(--bad)", green: "var(--ok)", yellow: "var(--warn)",
  blue: "var(--info)", magenta: "color-mix(in srgb, var(--bad) 55%, var(--info))", cyan: "color-mix(in srgb, var(--ok) 50%, var(--info))",
  white: "var(--muted)", brightBlack: "var(--faint)", brightRed: "var(--bad)", brightGreen: "var(--ok)", brightYellow: "var(--warn)",
  brightBlue: "var(--info)", brightMagenta: "color-mix(in srgb, var(--bad) 55%, var(--info))",
  overviewRulerBorder: "var(--bg)", brightCyan: "color-mix(in srgb, var(--ok) 50%, var(--info))", brightWhite: "var(--ink)"};
const FOUND = {match: "color-mix(in srgb, var(--accent) 28%, var(--bg))", here: "color-mix(in srgb, var(--accent) 62%, var(--bg))", rule: "var(--accent)"};
const SIZE = "huo-terminal-size", LEAST = 9, MOST = 24;

export function terminals({make, iconButton, addToMessage, t, call, tell, touch, Terminal, FitAddon, WebLinksAddon, SearchAddon}) {
  // xterm wants plain colours: the page's own, painted on one pixel and read back.
  function read(colours) {
    const probe = document.body.appendChild(make("i")), pixel = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
    const out = Object.fromEntries(Object.entries(colours).map(([name, value]) => {
      probe.style.color = value;
      pixel.fillStyle = getComputedStyle(probe).color;
      pixel.fillRect(0, 0, 1, 1);
      return [name, "#" + [...pixel.getImageData(0, 0, 1, 1).data].slice(0, 3).map(n => n.toString(16).padStart(2, "0")).join("")];
    }));
    probe.remove();
    return out;
  }
  const open = new Set();
  const repaint = () => setTimeout(() => open.forEach(one => one.paint()), 60);
  new MutationObserver(repaint).observe(document.documentElement, {attributes: true, attributeFilter: ["class", "data-theme"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", repaint);

  // The size of its letters, on this device and for all of them.
  const usual = touch ? 12 : 13;
  let size = usual;
  try { size = Math.min(MOST, Math.max(LEAST, Number(localStorage.getItem(SIZE)) || usual)); } catch { /* This page only. */ }
  function letters(by) {
    size = by ? Math.min(MOST, Math.max(LEAST, size + by)) : usual;
    try { localStorage.setItem(SIZE, size); } catch { /* This page only. */ }
    open.forEach(one => { one.term.options.fontSize = size; one.fit(); });
  }

  // "localhost" is the PC: from another device it opens in the web view (HX-24).
  function openLink(link) {
    if (!/^https?:/i.test(link)) return;
    const near = host => /^(localhost|.*\.localhost|127\.[\d.]+|0\.0\.0\.0|\[::1?\])$/.test(host);
    if (near(new URL(link).hostname) && !near(location.hostname)) document.dispatchEvent(new CustomEvent("huo:web", {detail: link}));
    else window.open(link, "_blank", "noopener,noreferrer");
  }

  // `hooks`: held(data) what the phone's Ctrl and Alt do to a key; picked, ended, again, split, move, create.
  function screen(info, mine, hooks) {
    const pane = make("div", "wb-pane"), host = make("div", "wb-term"), note = make("div", "wb-term-over"), pick = make("button", "btn small wb-term-pick", t("comment_add"));
    pane.setAttribute("role", "group");
    note.hidden = pick.hidden = true;
    pick.type = "button";
    pane.append(host, pick, note);
    const term = new Terminal({fontFamily: FONT, fontSize: size, lineHeight: 1.25, theme: read(COLOURS), scrollback: 5000,
      minimumContrastRatio: 4.5, cursorBlink: true, macOptionIsMeta: true, overviewRuler: {width: 8},
      allowProposedApi: true});                         // the marks of a search are drawn with one of them
    const fit = new FitAddon(), search = new SearchAddon();
    term.loadAddon(fit);
    term.loadAddon(search);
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
    let position = 0, replaying = 0, waiting = "", sending = false, drawn = false, shape = "", timer = 0, over = false;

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
      over = one.over = true;
      term.options.cursorBlink = false;
      const again = make("button", "btn small", t("term_new"));
      again.type = "button";
      again.addEventListener("click", () => hooks.again(info));
      note.replaceChildren(make("span", "", code == null ? t("term_gone") : t("term_over", {code})), again);
      note.hidden = false;
      hooks.ended(info, code);
    }
    term.onData(data => { if (!replaying) send(hooks.held(data)); });

    // ------------------------------------------------------------ copy and paste
    pick.addEventListener("pointerdown", event => event.preventDefault());           // keep the selection
    pick.addEventListener("click", () => {
      const text = term.getSelection();
      if (!text) return;
      term.clearSelection();
      addToMessage("```\n" + text.replace(/\s+$/, "") + "\n```");
    });
    term.onSelectionChange(() => { pick.hidden = Boolean(bar?.isConnected) || !term.getSelection().trim(); });
    function copy() {
      window.BatonNotify.copy(term.getSelection());
      term.clearSelection();
    }
    // A shell that does not take a paste as one text runs each line as it arrives: he is asked first,
    // and one line that was copied with its end waits for his Enter.
    function put(text) {
      text = text.replace(/\r\n?/g, "\n");
      if (!term.modes.bracketedPasteMode) {
        text = text.replace(/\n+$/, "");
        if (text.includes("\n")) { ask(text); return; }
      }
      if (text) term.paste(text);
      term.focus();
    }
    function ask(text) {
      const yes = make("button", "btn small", t("term_paste")), no = make("button", "btn ghost small", t("cancel")), said = make("pre", "", text.length > 4000 ? text.slice(0, 4000) + "…" : text);
      const box = make("form", "wb-term-over wb-term-asks"), foot = make("div", "wb-comment-bar");
      const done = () => { box.remove(); term.focus(); };
      no.type = "button";
      box.setAttribute("role", "alertdialog");
      box.setAttribute("aria-label", t("term_paste_many", {n: text.split("\n").length}));
      foot.append(no, yes);
      box.append(make("span", "", t("term_paste_many", {n: text.split("\n").length})), said, foot);
      no.addEventListener("click", done);
      box.addEventListener("submit", event => { event.preventDefault(); done(); term.paste(text); });
      box.addEventListener("keydown", event => { if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); done(); } });
      pane.querySelector(".wb-term-asks")?.remove();
      pane.append(box);
      yes.focus();
    }
    host.addEventListener("paste", event => {
      event.preventDefault();
      event.stopPropagation();                          // before xterm's own, which asks nothing
      put(event.clipboardData.getData("text/plain"));
    }, true);
    async function paste() {
      try { put(await navigator.clipboard.readText()); } catch { tell(new Error(t("term_no_paste"))); }
    }

    // ------------------------------------------------------------ search
    let bar = null, input = null, count = null;
    // The one he is at is also selected, and a selection is drawn over the marks: it takes their colour.
    const paint = on => { term.options.theme = {...read(COLOURS), ...(on ? {selectionBackground: read(FOUND).here} : {})}; };
    function look(step) {
      const what = input.value, colours = read(FOUND);
      const how = {decorations: {matchBackground: colours.match, matchOverviewRuler: colours.rule, activeMatchBackground: colours.here, activeMatchColorOverviewRuler: colours.rule}};
      if (!what) { search.clearDecorations(); term.clearSelection(); say(-1, 0); return; }
      if (!step) term.clearSelection();                 // the newest first: it is what he has just seen go by
      if (step === 1) search.findNext(what, how); else search.findPrevious(what, how);
    }
    function say(at, n) {
      count.textContent = n ? (at < 0 ? n + "+" : (at + 1) + "/" + n) : input.value ? t("term_find_none") : "";
      bar.classList.toggle("is-none", !n && Boolean(input.value));
      bar.querySelectorAll("[data-step]").forEach(button => { button.disabled = !n; });
    }
    function find() {
      if (!bar) {
        bar = make("div", "chat-find wb-term-find");
        bar.setAttribute("role", "search");
        input = make("input");
        input.type = "text";
        input.maxLength = 200;
        input.placeholder = t("term_find");
        input.setAttribute("aria-label", t("term_find"));
        count = make("span");
        count.setAttribute("role", "status");
        const before = iconButton("up", t("term_find_before"), () => look(-1)), after = iconButton("down", t("term_find_after"), () => look(1));
        before.dataset.step = after.dataset.step = "";
        bar.append(input, count, before, after, iconButton("x", t("term_find_close"), shut));
        let wait = 0;
        input.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => look(0), 120); });
        bar.addEventListener("keydown", event => {
          if (event.isComposing) return;
          if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); shut(); }
          else if ((event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey && event.code === "KeyF") { event.preventDefault(); input.select(); }
          else if (event.key === "Enter" && event.target === input) { event.preventDefault(); look(event.shiftKey ? -1 : 1); }
        });
        search.onDidChangeResults(({resultIndex, resultCount}) => { if (bar.isConnected) say(resultIndex, resultCount); });
      }
      const chosen = term.getSelection().trim();
      if (chosen && chosen.length < 80 && !chosen.includes("\n")) input.value = chosen;
      pick.hidden = true;
      pane.append(bar);
      paint(true);
      input.focus();
      input.select();
      look(0);
    }
    function shut() {
      bar.remove();
      paint(false);
      search.clearDecorations();
      term.clearSelection();                            // or the next Ctrl+C would copy instead of stopping
      term.focus();
    }

    // ------------------------------------------------------------ keys
    const KEYS = [
      [e => !e.shiftKey && e.code === "KeyF", find],
      [e => e.shiftKey && e.code === "KeyC", () => { if (term.hasSelection()) copy(); }],
      [e => e.shiftKey && e.code === "KeyA", () => term.selectAll()],
      [e => e.shiftKey && e.key === "Home", () => term.scrollToTop()],
      [e => e.shiftKey && e.key === "End", () => term.scrollToBottom()],
      [e => e.shiftKey && e.code === "KeyD", () => hooks.split("row")],
      [e => e.shiftKey && e.code === "KeyE", () => hooks.split("column")],
      [e => e.shiftKey && e.key === "ArrowLeft", () => hooks.move(-1)],
      [e => e.shiftKey && e.key === "ArrowRight", () => hooks.move(1)],
      [e => e.shiftKey && e.code === "Backquote", () => hooks.create()],
      [e => e.key === "+" || e.key === "=", () => letters(1)],
      [e => e.key === "-" && !e.shiftKey, () => letters(-1)],
      [e => e.key === "0" && !e.shiftKey, () => letters(0)]];
    term.attachCustomKeyEventHandler(event => {
      const command = event.ctrlKey || event.metaKey;
      if (command && !event.shiftKey && (event.code === "KeyJ" || (event.altKey && event.code === "KeyB"))) return false;   // the page's own
      if (!command || event.altKey) return true;                                              // AltGr writes [ ] { } @ in Spanish
      if (event.code === "KeyV") return false;                                                // the browser pastes
      if (event.type !== "keydown") return true;
      if (event.code === "KeyC" && !event.shiftKey && term.hasSelection()) { copy(); event.preventDefault(); return false; }
      const own = KEYS.find(([is]) => is(event));
      if (!own) return true;
      event.preventDefault();
      event.stopPropagation();
      own[1]();
      return false;
    });

    function resize() {
      if (!host.offsetParent) return;
      fit.fit();
      const now = term.cols + "x" + term.rows;
      if (now === shape || over) return;
      shape = now;
      clearTimeout(timer);
      timer = setTimeout(() => call(`/${info.id}/size`, {cols: term.cols, rows: term.rows})
        .catch(() => { shape = ""; /* silent: the next change of size asks again */ }), 150);
    }
    const watch = new ResizeObserver(resize);
    pane.addEventListener("pointerdown", () => hooks.picked(info), true);
    pane.addEventListener("focusin", () => hooks.picked(info));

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

    const one = {info, pane, term, send, find, paste, over: false, fit: resize, paint: () => paint(Boolean(bar?.isConnected)),
      place: () => position,
      // What it printed, from the stream of the page.
      take(kind, data) {
        if (kind === "end") { finish(data.code); return; }
        if (data.reset) term.reset();
        position = data.at;
        // A terminal this page has just opened asks its first questions to this page.
        const old = data.old && !mine;
        if (old) replaying++;
        term.write(data.text, () => { if (old) replaying--; });
      },
      show(focus) {
        pane.hidden = false;
        if (!drawn) { drawn = true; term.open(host); watch.observe(host); open.add(one); }
        resize();
        if (focus) term.focus();
      },
      async clear() {
        // The next shortcut belongs to this pane. A slow reply must not take focus back from another one.
        term.focus();
        try { await call(`/${info.id}/clear`, {}); term.clear(); } catch (error) { tell(error); }
      },
      dispose() { watch.disconnect(); clearTimeout(timer); over = one.over = true; open.delete(one); term.dispose(); pane.remove(); }};
    return one;
  }
  return {screen, letters};
}
