// HX-24: a page of the PC seen from here. The PC's browser has it open; this draws the pictures
// it sends and returns the taps, the wheel and the keys.
const SIZES = {fit: null, phone: [390, 844, true], tablet: [768, 1024, true], desktop: [1280, 800, false]};
const NONE = "\u200b";       // the hidden field always holds this, so a phone's delete key says something

export function mount(body, {make, iconButton, failure, ask, t, folder, sheet, close}) {
  const csrf = document.querySelector("[data-chat-root]").dataset.csrf;
  const touch = matchMedia("(pointer: coarse)").matches;
  const bar = make("form", "wb-bar wb-web-bar"), field = make("input", "wb-search"), pick = make("select", "wb-scope wb-web-size");
  const stage = make("div", "wb-web-stage"), canvas = make("canvas", "wb-web-page"), keys = make("textarea", "wb-web-keys"), note = make("p", "wb-web-note");
  const back = iconButton("left", t("web_back"), () => act({do: "back"})), again = iconButton("reload", t("web_reload"), () => act({do: "reload"}));
  field.type = "text";
  field.inputMode = "url";
  field.placeholder = t("web_address");
  field.setAttribute("aria-label", t("web_address"));
  for (const [name, value] of [["autocapitalize", "off"], ["autocomplete", "off"], ["spellcheck", "false"], ["enterkeyhint", "go"]]) {
    field.setAttribute(name, value);
    keys.setAttribute(name, value);
  }
  pick.setAttribute("aria-label", t("web_size"));
  pick.append(...Object.keys(SIZES).map(name => new Option(t("web_" + name), name)));
  const type = iconButton("keyboard", t("web_keys"), () => keys.focus());
  const shot = iconButton("camera", t("web_shot"), attach);
  bar.append(back, again, field, pick, ...(touch ? [type] : []), shot);
  canvas.tabIndex = -1;
  canvas.setAttribute("role", "img");
  keys.setAttribute("aria-label", t("web_keys"));
  keys.value = NONE;
  note.setAttribute("role", "status");
  note.hidden = canvas.hidden = true;
  stage.append(canvas, keys, note);
  body.append(bar, stage);
  let page = "", stream = null, visible = false, size = "fit", w = 0, h = 0, waiting = [], sending = false, turn = 0, sized = "", timer = 0, saying = 0;
  try { size = localStorage.getItem("huo-web-size") || "fit"; } catch { /* This page only. */ }
  pick.value = SIZES[size] === undefined ? (size = "fit") : size;

  const post = (path, data) => ask.post("web" + path, data, csrf);
  const usable = on => [back, again, shot, type].forEach(b => { b.disabled = !on; });
  usable(false);

  function measure() {
    const fixed = SIZES[size];
    [w, h] = fixed || [Math.max(240, stage.clientWidth), Math.max(240, stage.clientHeight)];
    const fits = Math.min(1, stage.clientWidth / w, stage.clientHeight / h);
    canvas.style.width = Math.round(w * fits) + "px";
    canvas.style.height = Math.round(h * fits) + "px";
    return {width: w, height: h, scale: Math.min(2, devicePixelRatio || 1), mobile: fixed ? fixed[2] : stage.clientWidth < 700};
  }
  async function open(url) {
    const mine = ++turn;
    say("");
    stage.querySelectorAll(".wb-note, .wb-start").forEach(box => box.remove());
    canvas.hidden = false;
    try {
      if (page) { await post(`/${page}/go`, {url}); return; }
      const asked = measure();
      sized = JSON.stringify(asked);
      say(t("web_opening"), true);
      const got = await post("", {url, ...asked});
      if (mine !== turn) { post(`/${got.id}/close`, {}).catch(() => { /* silent: it closes by itself in some minutes */ }); return; }
      page = got.id;
      usable(true);
      listen();
    } catch (error) {
      if (mine !== turn) return;
      say("");
      if (error.status === 410) { over(); open(url); return; }
      if (error.status === 400) { say(error.message); return; }
      canvas.hidden = true;
      stage.append(failure(error.message, () => open(url)));
    }
  }
  function over() { stream?.close(); stream = null; page = ""; usable(false); }
  function listen() {
    if (stream || !page) return;
    const mine = page;
    stream = window.BatonStream(`/api/web/${mine}/events`, {hiddenClose: true,
      onEvent(event) {
        const data = JSON.parse(event.data);
        if (data.closed) { const url = data.url; over(); if (visible) { canvas.hidden = true; start(url); } return; }
        if (document.activeElement !== field) field.value = data.url;
        bar.classList.toggle("is-loading", data.loading);
        if (data.failed) say(t("err_" + data.failed)); else if (data.note) say(data.note); else if (data.frame && !saying) say("");
        if (data.frame) draw(data.frame);
      },
      onError() {
        if (stream?.source?.readyState !== EventSource.CLOSED) return;
        // Closed on the PC for lack of use, or Huo restarted: open the same address again.
        post(`/${mine}/size`, JSON.parse(sized)).catch(error => { if (error.status === 410 && page === mine) { over(); if (visible) open(field.value); } });
      }});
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
  function say(text, stay) {
    clearTimeout(saying);
    saying = 0;
    note.textContent = text;
    note.hidden = !text;
    if (text && !stay) saying = setTimeout(() => { saying = 0; note.hidden = true; }, 8000);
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

  // The picture he sees goes to the message as any other image, for him to send.
  function attach() {
    canvas.toBlob(blob => {
      const input = document.querySelector("[data-attach-input]");
      if (!blob || !input) return;
      const carry = new DataTransfer();
      carry.items.add(new File([blob], "web.png", {type: "image/png"}));
      input.files = carry.files;
      input.dispatchEvent(new Event("change", {bubbles: true}));
      if (sheet()) close();
      document.querySelector("[data-chat-root] [data-text]")?.focus();
    }, "image/png");
  }

  // ------------------------------------------------------------ nothing open yet
  async function start(url) {
    stage.querySelectorAll(".wb-note, .wb-start").forEach(box => box.remove());
    const box = make("div", "wb-start");
    stage.append(box);
    if (url) field.value = url;
    const mine = ++turn;
    let servers = [];
    try { servers = (await ask("servers", {folder: folder()}, {}, "web")).servers; }
    catch (error) { if (mine === turn) box.replaceChildren(failure(error.message, () => start(url))); return; }
    if (mine !== turn) return;
    box.replaceChildren(make("p", "wb-start-title", t(servers.length ? "web_servers" : "web_none")), ...servers.map(server => {
      const row = make("button", "wb-start-row");
      row.type = "button";
      row.append(window.HuoIcon.el("globe"), make("span", "", "localhost:" + server.port), make("span", "muted small", server.name));
      row.addEventListener("click", () => open("localhost:" + server.port));
      return row;
    }));
    const look = make("button", "wb-start-row muted", t("web_look"));
    look.type = "button";
    look.prepend(window.HuoIcon.el("reload"));
    look.addEventListener("click", () => start());
    box.append(look);
  }

  bar.addEventListener("submit", event => {
    event.preventDefault();
    if (field.value.trim()) { field.blur(); open(field.value.trim()); }
  });
  field.addEventListener("focus", () => field.select());
  function resize() {
    if (!page || !visible || !stage.clientWidth) return;
    const asked = measure(), now = JSON.stringify(asked);
    if (now === sized) return;
    sized = now;
    clearTimeout(timer);
    timer = setTimeout(() => post(`/${page}/size`, asked).catch(() => { sized = ""; /* silent: the next change asks again */ }), 200);
  }
  pick.addEventListener("change", () => {
    size = pick.value;
    try { localStorage.setItem("huo-web-size", size); } catch { /* This page only. */ }
    resize();
  });
  new ResizeObserver(resize).observe(stage);
  return {
    show(url) {
      visible = true;
      if (url) open(url);
      else if (page) { listen(); resize(); }
      else if (!stage.querySelector(".wb-start")) start();
    },
    hide() { visible = false; stream?.close(); stream = null; },
    close() { turn++; if (page) post(`/${page}/close`, {}).catch(() => { /* silent: it closes by itself in some minutes */ }); over(); },
  };
}
