// HX-63: a block an agent opened with ```html visual <title> (or svg) is drawn where it was written,
// in a closed frame (frame.js). Its code is one press away, and is what stays when it cannot be drawn.
//   HuoVisual.scan(body)   chat-common.js, after it writes an answer
//   HuoVisual.tab(key)     workbench.js, for a tab of the side panel
(() => {
  "use strict";
  let T = {};
  try { T = JSON.parse(document.getElementById("chat-strings").textContent).vis || {}; } catch { /* silent: a page without them does not draw */ }
  const t = (key, words = {}) => Object.entries(words).reduce((text, [k, v]) => text.replace("{" + k + "}", v), T[key] || key);
  const MOST = 200000, TALL = 4000, OPEN = 8, FIRST = 280, BUSY = "huo-visual-busy";
  const kept = new Map();                   // key -> {key, html, svg, title, tall}
  const drawn = new Set();                  // the ones with a frame now
  let born = 0, fallen = [];
  // HX-100: the browser ends a process some ten seconds after the last drawing left it. One drawn before goes into the hung
  // one, is never seen, and keeps it going for ever: a whole core of his PC.
  const REST = 13000;
  let rests = 0;
  const icon = name => window.HuoIcon.el(name);

  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function button(name, label, run) {
    const one = make("button", "visual-btn");
    one.type = "button";
    one.title = label;
    one.setAttribute("aria-label", label);
    one.append(icon(name));
    one.addEventListener("click", () => run(one));
    return one;
  }
  function keyOf(text) {
    let a = 0x811c9dc5, b = 0x1b873593;
    for (let i = 0; i < text.length; i++) { const c = text.charCodeAt(i); a = Math.imul(a ^ c, 0x01000193); b = Math.imul(b ^ c, 0x85ebca6b) + a | 0; }
    return (a >>> 0).toString(36) + (b >>> 0).toString(36) + text.length.toString(36);
  }
  function host(address) {
    try { const to = new URL(address); return (to.origin === location.origin ? to.pathname : to.host).slice(0, 80); } catch { return address.slice(0, 80); }
  }

  // On a phone the frame shares the page's process: one that never ends stops the whole page. The
  // ones open are written down while they are, so after a reload that one waits for him to ask.
  let before = [];
  try { before = JSON.parse(sessionStorage.getItem(BUSY)) || []; } catch { /* silent: no storage, no memory of it */ }
  function busy() {
    try {
      const now = document.hidden ? [] : [...drawn].filter(one => one.seen).map(one => one.what.key);
      if (now.length) sessionStorage.setItem(BUSY, JSON.stringify(now)); else sessionStorage.removeItem(BUSY);
    } catch { /* silent: the same */ }
  }
  addEventListener("pagehide", () => { try { sessionStorage.removeItem(BUSY); } catch { /* silent: the same */ } });
  document.addEventListener("visibilitychange", () => {
    for (const one of drawn) one.frame.huo.pause(document.hidden || !one.seen);
    busy();
  });

  // ------------------------------------------------------------ what can be done with one
  const copy = what => window.BatonNotify.copyAndTell(what.html);
  const full = what => what.full ||= window.HuoFrame.carry(what.html);          // with its pictures of the folder
  async function save(what) {
    const link = make("a"), name = what.title.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 100) || "visual";
    link.href = URL.createObjectURL(new Blob([window.HuoFrame.file(await full(what), what.svg)], {type: what.svg ? "image/svg+xml" : "text/html"}));
    link.download = name + (what.svg ? ".svg" : ".html");
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  }
  // It says what it cannot do by itself; a link he may press is a real one, with its whole address.
  function note(at, text, act) {
    at.replaceChildren(make("span", "", text), ...(act ? [act] : []));
    at.hidden = false;
  }
  function linkNote(at, address) {
    const open = make("a", "", t("open"));
    open.href = address;
    open.target = "_blank";
    open.rel = "noopener noreferrer";
    open.title = address;
    note(at, t("link", {host: host(address)}), open);
  }

  // ------------------------------------------------------------ in the conversation
  class Visual {
    constructor(block) {
      const html = block.querySelector("pre code").textContent, svg = block.dataset.kind === "svg", key = keyOf((svg ? "s" : "h") + html);
      this.block = block;
      this.what = kept.get(key) || {key, html, svg, title: block.dataset.visual || t("label"), tall: 0};
      kept.set(key, this.what);
      this.seen = false;
      this.box = make("div", "visual");
      this.stage = make("div", "visual-stage");
      this.note = make("p", "visual-note");
      this.note.hidden = true;
      this.note.setAttribute("role", "status");
      const bar = make("div", "visual-bar"), tools = make("span", "visual-tools");
      tools.setAttribute("role", "group");
      tools.setAttribute("aria-label", this.what.title);
      this.full = button("maximize", t("full"), from => enlarge(this.what, from));
      const copied = button("copy", t("copy"), () => copy(this.what));
      copied.classList.add("visual-copy");
      tools.append(button("code", t("code"), () => { this.show(false); this.back.focus(); }), copied, button("download", t("save"), () => save(this.what)),
        ...(window.HuoPanel ? [button("rightpanel", t("panel"), () => window.HuoPanel.open("visual:" + key))] : []), this.full);
      bar.append(make("span", "visual-name", this.what.title), tools);
      this.box.append(this.stage, bar);
      block.querySelector(":scope > .code-head").after(this.box, this.note);
      this.back = make("button", "code-wrap", t("see"));
      this.back.type = "button";
      this.back.addEventListener("click", () => { this.show(true); this.full.focus(); });
      block.querySelector(".code-tools").prepend(this.back);
      const why = "cut" in block.dataset ? "cut" : html.length > MOST ? "big" : !html.trim() ? "empty" : before.includes(key) ? "before" : T.off ? "off" : "";
      if (["cut", "big", "empty"].includes(why)) this.back.hidden = true;
      if (why) this.fail(why); else this.show(true);
    }
    show(on) {
      if (on) { this.note.hidden = true; this.error = ""; before = before.filter(key => key !== this.what.key); }
      this.block.classList.toggle("is-drawn", on);
      if (on) near.observe(this.block); else { near.unobserve(this.block); this.drop(); }
    }
    look(seen) {                              // near the screen or not
      this.seen = seen;
      if (seen && !this.frame) this.mount();
      else this.frame?.huo.pause(!seen);
      busy();
      if (seen) return;
      // Many in one chat: the ones he left longest ago go, and are drawn again if he comes back.
      const away = [...drawn].filter(one => !one.seen);
      if (drawn.size > OPEN) away.slice(0, drawn.size - OPEN).forEach(one => one.drop());
    }
    mount() {
      const {svg, title, tall} = this.what;
      this.stage.style.minHeight = (tall || FIRST) + "px";
      this.stage.classList.add("is-coming");
      clearTimeout(this.later);
      const left = rests - performance.now();
      if (left > 0) { this.later = setTimeout(() => { if (this.seen && !this.frame && this.block.classList.contains("is-drawn")) this.mount(); }, left); return; }
      this.frame = window.HuoFrame.make(full(this.what), title, {fit: true, themed: true, svg, most: TALL, said: (what, value, real) => this.hear(what, value, real)});
      this.stage.append(this.frame);
      this.born = ++born;
      drawn.add(this);
      busy();
    }
    drop() {
      this.frame?.remove();
      this.frame = null;
      clearTimeout(this.wait);
      clearTimeout(this.later);
      drawn.delete(this);
      busy();
    }
    hear(what, value, real) {
      if (what === "height") {
        // Two gutters and nothing between them: it may still be thinking.
        const bare = real <= 20;
        clearTimeout(this.wait);
        if (bare) this.wait = setTimeout(() => this.fail(this.error ? "script" : this.refused ? "net" : "empty"), 2500);
        else {
          this.what.tall = value;
          this.stage.style.minHeight = "";
          this.stage.classList.remove("is-coming");
          if (this.error && this.note.hidden) note(this.note, t("err_script", {error: this.error}));
          document.dispatchEvent(new Event("huo:grew"));         // who keeps the end of the chat in sight
        }
      } else if (what === "error") { this.error ||= value; if (this.what.tall) note(this.note, t("err_script", {error: value})); }
      else if (what === "refused") { this.refused ||= host(value); note(this.note, t("err_net", {host: this.refused})); }
      else if (what === "link") linkNote(this.note, value);
      else if (what === "over") this.box.classList.toggle("is-near", value);
      else if (what === "failed") this.fail(what);
      else if (what === "stopped") this.fall(value);
    }
    // The browser keeps all of them in one process, apart from Huo's: one that never ends takes the
    // others with it, and only closing them all frees it. All but the last to open are drawn again.
    fall(hung) {
      this.fail("stopped");
      fallen.push(this);
      if (hung) {
        rests = performance.now() + REST;
        for (const one of [...drawn]) if (!one.seen) one.drop();        // out of sight they are not asked, and they hold it too
      }
      clearTimeout(this.constructor.rise);
      this.constructor.rise = setTimeout(() => {
        const last = fallen.sort((a, b) => a.born - b.born).pop();
        fallen.forEach(one => { if (one !== last && one.block.isConnected && !one.block.classList.contains("is-drawn")) one.show(true); });
        fallen = [];
      }, 2500);
    }
    // It could not be: the code is there to be read, and why.
    fail(why) {
      const again = make("button", "", t("again"));
      again.type = "button";
      again.addEventListener("click", () => this.show(true));
      this.show(false);
      if (why === "off") return;
      note(this.note, t("err_" + why, {error: this.error || "", host: this.refused || "", size: Math.round(this.what.html.length / 1024) + " KB"}), this.back.hidden ? null : again);
    }
  }
  const near = new IntersectionObserver(seen => seen.forEach(entry => entry.target._visual?.look(entry.isIntersecting)), {rootMargin: "300px", scrollMargin: "300px"});
  function scan(root = document) {
    root.querySelectorAll(".code-block[data-visual]").forEach(block => { block._visual ||= new Visual(block); });
    for (const one of [...drawn]) if (!one.block.isConnected) one.drop();          // the answer was written again
  }

  // ------------------------------------------------------------ large, over everything
  function enlarge(what, opener) {
    const box = make("dialog", "visual-full"), card = make("div", "visual-card"), wide = make("div"), foot = make("div", "visual-foot"), said = make("p", "visual-note");
    let zoom = 1;
    const close = button("x", t("close"), () => box.close()), size = make("button", "visual-size");
    const frame = window.HuoFrame.make(full(what), what.title, {fit: true, themed: true, svg: what.svg, most: 20000, said(kind, value) {
      if (kind === "key") box.close();
      if (kind === "link") linkNote(said, value);
      if (kind === "stopped" || kind === "failed") { frame.remove(); note(said, t("err_" + kind)); }
    }});
    const scale = to => {
      zoom = Math.min(2, Math.max(.5, to));
      wide.style.zoom = zoom;                 // the page has less room, not blurred letters
      size.textContent = Math.round(zoom * 100) + " %";
      less.disabled = zoom === .5;
      more.disabled = zoom === 2;
    };
    const less = button("minus", t("smaller"), () => scale(zoom - .25)), more = button("plus", t("larger"), () => scale(zoom + .25));
    size.type = "button";
    size.title = t("real");
    size.addEventListener("click", () => scale(1));
    said.hidden = true;
    box.setAttribute("aria-label", what.title);
    close.classList.add("visual-close");
    card.tabIndex = 0;
    wide.append(frame);
    card.append(wide, said);
    foot.append(make("span", "visual-name", what.title), less, size, more);
    box.append(close, card, foot);
    box.addEventListener("click", event => { if (event.target === box) box.close(); });
    box.addEventListener("keydown", event => event.stopPropagation());        // the page's own keys wait
    box.addEventListener("close", () => { box.remove(); if (opener.isConnected) opener.focus(); });
    document.body.append(box);
    scale(1);
    box.showModal();
    close.focus();
  }

  // ------------------------------------------------------------ beside the conversation
  function tab(key) {
    const what = kept.get(key);
    return what && {title: what.title, icon: "image", hint: what.title, mount(body) {
      const bar = make("div", "wb-bar"), list = make("div", "wb-list"), said = make("p", "visual-note");
      bar.append(make("span", "visual-name", what.title), make("span", "wb-gap"), ...[["copy", t("copy"), () => copy(what)], ["download", t("save"), () => save(what)],
        ["maximize", t("full"), from => enlarge(what, from)]].map(([name, label, run]) => { const one = button(name, label, run); one.className = "wb-icon"; return one; }));
      said.hidden = true;
      const frame = window.HuoFrame.make(full(what), what.title, {themed: true, svg: what.svg, said(kind, value) {
        if (kind === "link") linkNote(said, value);
        if (kind === "error") note(said, t("err_script", {error: value}));
        if (kind === "refused") note(said, t("err_net", {host: host(value)}));
        if (kind === "stopped" || kind === "failed") { frame.remove(); note(said, t("err_" + kind)); }
      }});
      list.append(frame);
      body.append(bar, said, list);
      return {show: () => frame.huo.pause(false), hide: () => frame.huo.pause(true)};
    }};
  }
  window.HuoVisual = {scan, tab};
  scan();
})();
