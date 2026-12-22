// HX-24: a page of the PC seen from here. The PC's browser has it open; this draws the pictures
// it sends and returns the taps, the wheel and the keys.
// HX-70: pointing at something of it to comment it (workbench-web-pick.js), its console, its
// failed requests, a search, what to do when it does not come (workbench-web-tools.js), and the
// size, the zoom and light or dark it is seen with.
const DEVICES = {small: [360, 640, true], phone: [390, 844, true], large: [430, 932, true], tablet: [768, 1024, true],
  tablet_large: [1024, 1366, true], laptop: [1280, 800, false], desktop: [1920, 1080, false]};
const ZOOMS = [50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200];
const NONE = "\u200b";       // the hidden field always holds this, so a phone's delete key says something
const WAITED = 10000;        // without an answer, he is told what may be going on
const near = host => /^(localhost|127\.[\d.]+|\[::1\]|0\.0\.0\.0)$|\.localhost$/.test(host);

// Its styles come with it, once.
const dressed = href => document.querySelector(`link[href="${href}"]`) ? null : new Promise((ready, no) => {
  const link = document.createElement("link");
  Object.assign(link, {rel: "stylesheet", href, onload: ready, onerror: () => no(new Error("styles"))});
  document.head.append(link);
});

export async function mount(body, tools) {
  const {make, iconButton, failure, ask, t, folder, sheet, close} = tools;
  const here = new URL(import.meta.url), part = name => import(new URL(name + here.search, here).href);
  const [{picker}, extra] = await Promise.all([part("workbench-web-pick.js"), part("workbench-web-tools.js"), dressed(new URL("workbench-web.css" + here.search, here).href)]);
  const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const touch = matchMedia("(pointer: coarse)").matches, dark = matchMedia("(prefers-color-scheme: dark)");
  const post = (path, data) => ask.post("web" + path, data, csrf);
  let page = "", stream = null, visible = false, w = 0, h = 0, waiting = [], sending = false, turn = 0, sized = "", timer = 0, saying = 0, slow = 0;
  let state = {}, loading = false, bad = false;        // bad: what the browser has now is its own page of error, which is not shown
  let look = {size: "", own: [800, 600], turned: false, zoom: 100, scheme: "system"};
  try { Object.assign(look, JSON.parse(localStorage.getItem("huo-web-look") || "{}")); } catch { /* This page only. */ }
  if (look.size !== "own" && !DEVICES[look.size]) look.size = "";
  const keep = () => { try { localStorage.setItem("huo-web-look", JSON.stringify(look)); } catch { /* This page only. */ } };

  // ------------------------------------------------------------- its controls
  const bar = make("form", "wb-bar wb-web-bar"), moves = make("div", "wb-web-group"), where = make("div", "wb-web-address"), does = make("div", "wb-web-group wb-web-does");
  const field = make("input", "wb-search"), away = make("a", "wb-icon wb-web-away");
  const stage = make("div", "wb-web-stage"), canvas = make("canvas", "wb-web-page"), keys = make("textarea", "wb-web-keys"), note = make("div", "wb-web-note");
  const back = iconButton("left", t("web_back"), () => act({do: "back"})), forward = iconButton("right", t("web_forward"), () => act({do: "forward"}));
  const again = iconButton("reload", t("web_reload"), () => act({do: loading ? "stop" : "reload"}));
  const point = iconButton("point", t("web_point"), () => pick.toggle()), shot = iconButton("camera", t("web_shot"), attach);
  const devices = iconButton("devices", t("web_size"), () => resized({size: look.size ? "" : look.last || "phone"}));
  const type = iconButton("keyboard", t("web_keys"), () => keys.focus()), more = iconButton("more", t("web_more"), menu);
  field.type = "text";
  field.inputMode = "url";
  field.placeholder = t("web_address");
  field.setAttribute("aria-label", t("web_address"));
  for (const [name, value] of [["autocapitalize", "off"], ["autocomplete", "off"], ["spellcheck", "false"], ["enterkeyhint", "go"]]) {
    field.setAttribute(name, value);
    keys.setAttribute(name, value);
  }
  away.append(window.HuoIcon.el("outside"));
  away.title = t("web_away");
  away.setAttribute("aria-label", t("web_away"));
  away.target = "_blank";
  away.rel = "noopener noreferrer";
  away.hidden = true;
  more.setAttribute("aria-haspopup", "menu");
  moves.setAttribute("role", "group");
  moves.setAttribute("aria-label", t("web_moves"));
  moves.append(back, forward, again);
  where.append(field, away);
  canvas.tabIndex = -1;
  canvas.setAttribute("role", "img");
  keys.setAttribute("aria-label", t("web_keys"));
  keys.value = NONE;
  note.setAttribute("role", "status");
  note.hidden = canvas.hidden = true;
  stage.append(canvas, keys, note);

  const talk = extra.talk({...tools, load: () => ask(page + "/log", {}, {}, "web"), clear: () => act({do: "clear"}), give});
  const seek = extra.finder({...tools, find: (text, step) => post(`/${page}/find`, {text, step}), left: () => keys.focus({preventScroll: true})});
  const pick = picker({...tools, stage, canvas, size: () => [w, h], point: what => post(`/${page}/point`, what), wheel: act, give, say, button: point,
    done: () => { if (sheet()) close(); document.querySelector("[data-chat-root] [data-text]")?.focus(); }});
  does.append(point, talk.button, devices, shot, ...(touch ? [type] : []), more);
  bar.append(moves, where, does);
  const ruler = extra.ruler({...tools, devices: DEVICES, change: resized});
  const agent = extra.agent({...tools, stage, spot: ([x, y]) => [canvas.offsetLeft + x * canvas.offsetWidth / w, canvas.offsetTop + y * canvas.offsetHeight / h],
    use: async on => { try { await post(`/${page}/agent`, {on, thread: window.HuoThread?.() || ""}); } catch (error) { say(error.message); } }});
  body.append(bar, agent.box, ruler.box, seek.box, stage, talk.box);

  function usable() {
    const on = Boolean(page), there = on && !state.failed && !bad;
    again.disabled = more.disabled = !on;
    back.disabled = !on || !state.back;
    forward.disabled = !on || !state.forward;
    point.disabled = shot.disabled = type.disabled = !there;
    talk.button.disabled = !on;
    if (!there) pick.stop();
  }
  function menu() {
    const zoom = {text: `${t("web_zoom")} · ${look.zoom} %`, icon: "zoom-in", items: ZOOMS.map(n => ({text: n + " %", on: n === look.zoom, run: () => resized({zoom: n})}))};
    const scheme = {text: t("web_scheme"), icon: "contrast", items: ["system", "light", "dark"].map(name =>
      ({text: t("web_scheme_" + name), on: name === look.scheme, run: () => resized({scheme: name})}))};
    window.HuoMenu.open(more, t("web_more"), [
      {text: t("web_find"), icon: "search", hint: touch ? "" : "Ctrl+F", run: () => seek.open()},
      {text: t("web_fresh"), icon: "refresh", run: () => act({do: "fresh"})},
      ...(!away.hidden && !away.offsetWidth ? [{text: t("web_away"), icon: "outside", run: () => away.click()}] : []), null, zoom, scheme, null,
      {text: t("web_empty"), icon: "eraser", hint: t("web_empty_hint"), run: () => { act({do: "empty"}); say(t("web_emptied")); }}, null,
      {text: t(state.agent ? "web_agent_take" : "web_agent_give"), icon: "bot", run: () => agent.use(!state.agent)},
    ].filter(row => !state.failed || !row || !row.run || ["refresh", "bot"].includes(row.icon)));
  }

  // ------------------------------------------------- the size it is seen with
  function measure() {
    const zoom = look.zoom / 100, device = look.size === "own" ? [...look.own, look.own[0] < 700] : DEVICES[look.size];
    const [fw, fh] = !device ? [Math.max(240, stage.clientWidth), Math.max(240, stage.clientHeight)] : look.turned ? [device[1], device[0]] : device;
    const fits = Math.min(1, stage.clientWidth / fw, stage.clientHeight / fh);
    canvas.style.width = Math.round(fw * fits) + "px";
    canvas.style.height = Math.round(fh * fits) + "px";
    [w, h] = [Math.round(fw / zoom), Math.round(fh / zoom)];
    ruler.show(look, [fw, fh], fits);
    devices.setAttribute("aria-pressed", String(Boolean(look.size)));
    pick.moved();
    // Zoom is what a browser's is: a page with less room, drawn bigger. A big screen needs no more dots than are seen.
    return {width: w, height: h, scale: Math.min(Math.min(2, devicePixelRatio || 1) * zoom, 2600 / w), mobile: device ? device[2] : stage.clientWidth < 700,
      scheme: look.scheme === "system" ? (dark.matches ? "dark" : "light") : look.scheme};
  }
  function resize() {
    if (!stage.clientWidth) return;
    const asked = measure(), now = JSON.stringify(asked);
    if (!page || !visible || now === sized) return;
    sized = now;
    clearTimeout(timer);
    timer = setTimeout(() => post(`/${page}/size`, asked).catch(() => { sized = ""; /* silent: the next change asks again */ }), 200);
  }
  function resized(change) {
    if (change.size) change.last = change.size;
    Object.assign(look, change);
    keep();
    resize();
  }
  dark.addEventListener("change", resize);
  new ResizeObserver(resize).observe(stage);

  // --------------------------------------------------------------- opening it
  const wipe = () => stage.querySelectorAll(".wb-note, .wb-start, .wb-web-trouble").forEach(box => box.remove());
  async function open(url) {
    const mine = ++turn;
    say("");
    wipe();
    canvas.hidden = bad;
    try {
      if (page) { await post(`/${page}/go`, {url}); return; }
      const asked = measure();
      sized = JSON.stringify(asked);
      say(t("web_opening"), {stay: true});
      const got = await post("", {url, ...asked});
      if (mine !== turn) { post(`/${got.id}/close`, {}).catch(() => { /* silent: it closes by itself in some minutes */ }); return; }
      page = got.id;
      usable();
      listen();
    } catch (error) {
      if (mine !== turn) return;
      say("");
      if (error.status === 410) { over(); open(url); return; }
      const refused = ["web_outside", "web_self"].find(key => error.message === t("err_" + key));
      if (error.status === 400 && (page || !refused)) { say(error.message, refused === "web_outside" ? {link: url} : {}); if (page) follow(state); return; }
      canvas.hidden = true;
      if (refused) trouble({failed: refused, url}); else stage.append(failure(error.message, () => open(url)));
    }
  }
  function over() { stream?.close(); stream = null; page = ""; state = {}; bad = false; clearTimeout(slow); slow = 0; agent.show(null); usable(); }
  function listen() {
    if (stream || !page) return;
    const mine = page;
    stream = window.BatonStream(`/api/web/${mine}/events`, {hiddenClose: true,
      onEvent(event) {
        const data = JSON.parse(event.data);
        if (data.closed) { const url = data.url; over(); if (visible) { canvas.hidden = true; start(url); } return; }
        follow(data);
        if (data.note) say(data.note);
        else if (data.tell) say(t(data.tell.key === "web_file" ? "web_file_note" : "err_" + data.tell.key, {name: data.tell.url}), data.tell.key === "web_outside" ? {link: data.tell.url} : {});
        else if (data.frame && !saying) say("");
        if (data.frame && !bad) draw(data.frame);
      },
      onError() {
        if (stream?.source?.readyState !== EventSource.CLOSED) return;
        // Closed on the PC for lack of use, or Huo restarted: open the same address again.
        post(`/${mine}/size`, JSON.parse(sized)).catch(error => { if (error.status === 410 && page === mine) { over(); if (visible) open(field.value); } });
      }});
  }
  function follow(data) {
    const was = state, late = data.loading && !data.answered && !data.failed;
    state = data;
    loading = data.loading;
    if (document.activeElement !== field) field.value = data.url;
    bar.classList.toggle("is-loading", loading);
    if (again.dataset.now !== String(loading)) {
      again.dataset.now = String(loading);
      again.replaceChildren(window.HuoIcon.el(loading ? "x" : "reload"));
      again.title = t(loading ? "web_stop" : "web_reload");
      again.setAttribute("aria-label", again.title);
    }
    let host = "";
    try { const url = new URL(data.url); host = url.hostname; away.href = url.href; } catch { /* silent: no address yet, so there is no link */ }
    away.hidden = !host || (near(host) && !near(location.hostname));        // on the phone, localhost is the phone
    canvas.setAttribute("aria-label", data.title || data.url);
    talk.count(data.said);
    agent.show(data.agent);
    if (was.url !== data.url) pick.left();
    if (data.failed) { bad = true; canvas.width = canvas.height = 1; } else if (data.answered) bad = false;
    if (data.failed) { if (was.failed !== data.failed || was.code !== data.code || was.url !== data.url || !stage.querySelector(".wb-web-trouble")) trouble(data); }
    else if (was.failed || !late) { stage.querySelector(".wb-web-trouble")?.remove(); canvas.hidden = bad; }
    clearTimeout(slow);
    if (late) slow = setTimeout(() => trouble({...state, failed: "web_unreachable", why: "waiting"}), WAITED);
    else if (!data.failed && !loading) extra.remember(folder(), data);
    usable();
  }
  // What is on the page when the page does not come: what happens and what he can do about it.
  function trouble(about) {
    wipe();
    canvas.hidden = bad || about.why !== "waiting";
    stage.append(extra.trouble({...tools, about, servers, open, again: () => page ? act({do: "reload"}) : open(about.url), trust: () => act({do: "trust"}), stop: () => act({do: "stop"})}));
  }
  const picture = new Image();
  let next = "", busy = false;
  async function draw(frame) {
    next = frame;
    if (busy) return;
    busy = true;
    while (next) {
      picture.src = "data:image/jpeg;base64," + next;
      next = "";
      try { await picture.decode(); } catch { continue; /* silent: a newer picture took its place */ }
      if (canvas.width !== picture.naturalWidth) canvas.width = picture.naturalWidth;
      if (canvas.height !== picture.naturalHeight) canvas.height = picture.naturalHeight;
      canvas.getContext("2d").drawImage(picture, 0, 0);
    }
    busy = false;
  }
  function say(text, {stay, link} = {}) {
    clearTimeout(saying);
    saying = 0;
    note.replaceChildren(make("span", "", text));
    if (link && /^https?:\/\//i.test(link)) {
      const out = make("a", "", t("web_away_other"));
      Object.assign(out, {href: link, target: "_blank", rel: "noopener noreferrer", title: link});
      note.append(out);
    }
    note.hidden = !text;
    if (text && !stay) saying = setTimeout(() => { saying = 0; note.hidden = true; }, link ? 15000 : 8000);
  }

  // ------------------------------------------------------------ what he does
  function act(event) {
    const last = waiting.at(-1);
    if (last && event.do === "wheel" && last.do === "wheel") { last.dx += event.dx; last.dy += event.dy; }
    else if (last && event.do === "move" && last.do === "move") waiting[waiting.length - 1] = event;
    else waiting.push(event);
    flush();
  }
  async function flush() {
    if (sending || !waiting.length || !page) return;
    sending = true;
    const events = waiting.splice(0, 100);
    try {
      const got = await post(`/${page}/do`, {events});
      if (touch && got.typing !== undefined) { if (got.typing) keys.focus(); else keys.blur(); }
    } catch (error) {
      waiting = [];
      if (error.status === 410) { over(); open(field.value); } else say(error.message);
    } finally { sending = false; }
    flush();
  }
  const at = event => {
    const box = canvas.getBoundingClientRect();
    return {x: Math.round((event.clientX - box.left) * w / box.width), y: Math.round((event.clientY - box.top) * h / box.height),
      shift: event.shiftKey, ctrl: event.ctrlKey, alt: event.altKey, meta: event.metaKey};
  };
  let held = null;
  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0 || !event.isPrimary) return;
    event.preventDefault();
    canvas.setPointerCapture(event.pointerId);
    held = {...at(event), px: event.clientX, py: event.clientY, moved: false};
    if (event.pointerType !== "touch") { keys.focus({preventScroll: true}); act({do: "down", ...at(event), twice: event.detail === 2}); }
  });
  canvas.addEventListener("pointermove", event => {
    if (!event.isPrimary) return;
    if (event.pointerType !== "touch") { act({do: "move", held: Boolean(held), ...at(event)}); return; }
    if (!held) return;
    const dx = held.px - event.clientX, dy = held.py - event.clientY;
    if (!held.moved && Math.hypot(dx, dy) < 8) return;
    const ratio = w / canvas.getBoundingClientRect().width;
    act({do: "wheel", x: held.x, y: held.y, dx: Math.round(dx * ratio), dy: Math.round(dy * ratio)});
    Object.assign(held, {px: event.clientX, py: event.clientY, moved: true});
  });
  canvas.addEventListener("pointerup", event => {
    if (!held || !event.isPrimary) return;
    if (event.pointerType !== "touch") act({do: "up", ...at(event)});
    else if (!held.moved) act({do: "tap", ...at(event)});
    held = null;
  });
  canvas.addEventListener("pointercancel", () => { held = null; });
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    act({do: "wheel", ...at(event), dx: Math.round(event.deltaX), dy: Math.round(event.deltaY)});
  }, {passive: false});

  const SPECIAL = new Set(["Enter", "Tab", "Backspace", "Delete", "Escape", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown", "Home", "End", "PageUp", "PageDown"]);
  keys.addEventListener("keydown", event => {
    if (event.isComposing) return;
    const command = event.ctrlKey || event.metaKey;
    if (command && !event.altKey && event.key.toLowerCase() === "f") { event.preventDefault(); event.stopPropagation(); seek.open(); return; }
    if (command && (event.altKey || /^[jv]$/i.test(event.key))) return;       // the panel, the terminal, paste
    if (!SPECIAL.has(event.key) && !(command && /^[a-z0-9]$/i.test(event.key))) return;
    if (event.key === "Tab" && event.shiftKey) return;                        // the way out with the keyboard
    event.preventDefault();
    event.stopPropagation();
    act({do: "key", key: event.key.length === 1 ? event.key.toLowerCase() : event.key, shift: event.shiftKey, ctrl: event.ctrlKey, alt: event.altKey, meta: event.metaKey});
  });
  function typed() {
    const text = keys.value.replaceAll(NONE, "");
    if (keys.value === "") act({do: "key", key: "Backspace"});
    else if (text) act({do: "text", text: text.slice(0, 5000)});
    keys.value = NONE;
  }
  keys.addEventListener("input", event => { if (!event.isComposing) typed(); });
  keys.addEventListener("compositionend", typed);

  // ------------------------------------------------------- to his message
  // A note waits in his message as one more thing he added; it goes when he sends it.
  function give(what) {
    const taken = window.HuoAttach?.addNote(what);
    if (taken && !what.image && sheet()) window.BatonNotify?.toast(t("web_given"), {kind: "ok"});      // beside the chat, he sees it arrive
    return Boolean(taken);
  }
  // The picture he sees goes as any other image. A field with a password goes covered.
  async function attach() {
    try {
      const {hide} = await post(`/${page}/point`, {do: "hide"});
      window.HuoAttach?.addPicture(pick.cut([0, 0, w, h], hide));
      if (sheet()) close();
      document.querySelector("[data-chat-root] [data-text]")?.focus();
    } catch (error) { say(error.message); }
  }

  // ------------------------------------------------------------ nothing open yet
  const servers = async () => (await ask("servers", {folder: folder()}, {}, "web")).servers;
  async function start(url) {
    wipe();
    const box = make("div", "wb-start wb-web-start");
    stage.append(box);
    if (url) field.value = url;
    const mine = ++turn;
    const from = () => start(url);
    try {
      const found = await servers();
      if (mine === turn) box.replaceChildren(...extra.beginning({...tools, servers: found, open, again: from}));
    } catch (error) { if (mine === turn) box.replaceChildren(failure(error.message, from)); }
  }

  bar.addEventListener("submit", event => {
    event.preventDefault();
    if (field.value.trim()) { field.blur(); open(field.value.trim()); }
  });
  field.addEventListener("focus", () => field.select());
  field.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !state.url) return;
    event.preventDefault();
    event.stopPropagation();
    field.value = state.url;
    keys.focus({preventScroll: true});
  });
  usable();
  measure();
  return {
    show(url) {
      visible = true;
      if (url) open(url);
      else if (page) { listen(); resize(); }
      else if (!stage.querySelector(".wb-start, .wb-web-trouble")) start();
    },
    hide() { visible = false; pick.stop(); stream?.close(); stream = null; },
    close() { turn++; if (page) post(`/${page}/close`, {}).catch(() => { /* silent: it closes by itself in some minutes */ }); over(); },
  };
}
