// HX-45, HX-83: "Read aloud", with a voice of this device: the text goes to nobody. A bar over the
// message box pauses it, changes its speed or its voice, and goes back to where it is; what is being
// read is coloured, the conversation follows it, and a press on a word goes on from there.
//   HuoRead.attach(meta)          its button under an answer
//   HuoRead.part(message, range)  only what he has selected
//   HuoRead.stop()
(() => {
  "use strict";
  const log = document.querySelector("[data-chat-root] [data-log], [data-saved-log]");
  if (!("speechSynthesis" in window) || !log) return;
  const T = JSON.parse(document.getElementById("chat-strings").textContent).read || {}, t = key => T[key] || key;
  const icon = name => window.HuoIcon.el(name), LANG = document.documentElement.lang === "es" ? "es" : "en";
  const KEEP = "huo-read", SPEEDS = [.75, 1, 1.25, 1.5, 1.75, 2];
  // What a listener does not need: controls, code, drawings. A long formula is said to be one.
  const SKIP = "pre, .code-block, svg, button, .msg-tools, .visual, [aria-hidden=true], [hidden]";
  const BLOCKS = "p, li, h1, h2, h3, h4, h5, h6, td, th, blockquote, summary";
  let liked = {speed: 1, voice: {}};
  try { liked = {...liked, ...JSON.parse(localStorage.getItem(KEEP) || "{}")}; } catch { /* silent: the usual voice at its usual speed */ }
  const keep = () => { try { localStorage.setItem(KEEP, JSON.stringify(liked)); } catch { /* silent: for this page only */ } };

  let now = null;           // {body, text, bits, parts, at, from, lang, voice, paused, button}
  let turn = 0;             // each time it starts to say something; what an older one tells is not heard

  // ------------------------------------------------------------- what is said
  // The words with where each piece of them is on the page: [{from, text, node, start} or {from, text, el}].
  function words(body, range) {
    const bits = [];
    let text = "";
    const put = (said, more) => { if (said) { bits.push({from: text.length, text: said, ...more}); text += said; } };
    const line = () => { if (text && !text.endsWith("\n")) text += "\n"; };
    (function walk(node) {
      if (range && !range.intersectsNode(node)) return;
      if (node.nodeType === Node.TEXT_NODE) {
        const start = range?.startContainer === node ? range.startOffset : 0, end = range?.endContainer === node ? range.endOffset : node.data.length;
        put(node.data.slice(start, end).replace(/\s/g, " "), {node, start});
        return;
      }
      if (node.nodeType !== Node.ELEMENT_NODE || node.matches(SKIP)) return;
      if (node.localName === "huo-math") {
        const tex = node.getAttribute("tex") || "";
        put(/\\|\^|_|[{}]/.test(tex) ? t("formula") : tex, {el: node});
        return;
      }
      if (node.localName === "br") { line(); return; }
      const block = node.matches(BLOCKS);
      if (block) line();
      node.childNodes.forEach(walk);
      if (block) line();
    })(body);
    return {text, bits};
  }
  // Short ones: some browsers go quiet in the middle of a long one. "session.py" and "3.5" are not two.
  function pieces(text) {
    const out = [];
    for (const found of text.matchAll(/\S.*?(?:[.!?…;:]+(?=\s|$)|$)/gm)) {
      let at = found.index, part = found[0];
      while (part.length > 220) { let cut = part.lastIndexOf(" ", 220); if (cut < 1) cut = 220; out.push([at, at + cut]); at += cut; part = part.slice(cut); }
      if (/[\p{L}\p{N}]/u.test(part)) out.push([at + part.search(/\S/), at + part.trimEnd().length]);
    }
    return out;
  }
  // The language of the text, not of the page: an English answer read with a Spanish voice is noise.
  const COMMON = {es: /^(el|la|los|las|de|que|y|en|un|una|es|se|no|con|por|para|lo|su|al|del|está|más)$/, en: /^(the|of|and|to|in|is|it|that|for|on|with|as|are|this|be|or|not|you|a|an)$/};
  function language(text) {
    const said = (text.toLowerCase().match(/[a-záéíóúñü]+/g) || []).slice(0, 400), hits = kind => said.filter(one => COMMON[kind].test(one)).length;
    const es = hits("es"), en = hits("en");
    return es === en ? LANG : es > en ? "es" : "en";
  }
  function voices() {
    return new Promise(done => {
      const ready = speechSynthesis.getVoices();
      if (ready.length) { done(ready); return; }
      const once = () => { speechSynthesis.removeEventListener("voiceschanged", once); done(speechSynthesis.getVoices()); };
      speechSynthesis.addEventListener("voiceschanged", once);
      setTimeout(once, 1200);
    });
  }
  // Only a voice that is in this device: the others send the text to their maker.
  const mine = async lang => (await voices()).filter(one => one.localService && one.lang.toLowerCase().startsWith(lang));

  // ------------------------------------------------------------- saying it
  function say(from) {
    if (!now) return;
    const it = now, id = ++turn, left = it.parts.filter(([, end]) => end > from);
    speechSynthesis.cancel();
    it.at = Math.min(from, it.text.length);
    if (!left.length) { stop(); return; }
    left.forEach(([start, end], n) => {
      const begin = Math.max(start, from), one = new SpeechSynthesisUtterance(it.text.slice(begin, end));
      one.voice = it.voice;
      one.lang = it.voice.lang;
      one.rate = liked.speed;
      const here = () => id === turn && now === it;
      one.onstart = () => { if (here()) shown(begin, 0, [start, end]); };
      one.onboundary = event => { if (here() && event.name !== "sentence") shown(begin + event.charIndex, event.charLength || 0, [start, end]); };
      one.onend = one.onerror = () => { if (here() && n === left.length - 1) stop(); };
      speechSynthesis.speak(one);
    });
  }
  async function read(body, range, button) {
    stop();
    const {text, bits} = words(body, range), parts = pieces(text), lang = language(text);
    if (!parts.length) return;
    const it = now = {body, text, bits, parts, at: 0, lang, voice: null, paused: false, button};
    press(true);
    const own = await mine(lang);
    if (now !== it) return;
    if (!own.length) {
      stop();
      window.BatonNotify.toast(t("no_voice"), {kind: "bad"});
      return;
    }
    it.voice = own.find(one => one.voiceURI === liked.voice[lang]) || own.find(one => one.default) || own.find(one => one.lang === navigator.language) || own[0];
    draw();
    document.documentElement.toggleAttribute("data-reading", true);
    ink(true);
    scrolled = 0;
    say(0);
  }
  // Stopped and said again from the same word: pausing is not there on Android, and a speed is of the next one.
  function pause(on = !now?.paused) {
    if (!now || !now.voice || now.paused === on) return;
    now.paused = on;
    if (on) { turn++; speechSynthesis.cancel(); } else say(now.at);
    draw();
  }
  function stop() {
    const was = now;
    now = null;
    turn++;
    speechSynthesis.cancel();
    if (!was) return;
    press(false, was.button);
    paint(null);
    ink(false);
    bar.remove();
    document.documentElement.toggleAttribute("data-reading", false);
  }
  addEventListener("pagehide", stop);

  // ------------------------------------------------------------- where it is
  const inks = window.Highlight && CSS.highlights ? {part: new Highlight(), word: new Highlight()} : null;
  if (inks) inks.word.priority = 1;
  function ink(on) {                       // the browser has them only while something is read
    if (inks) for (const [name, one] of [["huo-read", inks.part], ["huo-read-word", inks.word]]) if (on) CSS.highlights.set(name, one); else CSS.highlights.delete(name);
  }
  function range(from, to) {
    const spot = at => now.bits.findLast(one => one.from <= at) || now.bits[0], a = spot(from), b = spot(Math.max(from, to - 1)), out = document.createRange();
    if (!a || !a.node && !a.el || !now.body.isConnected) return null;
    try {
      if (a.node) out.setStart(a.node, Math.min(a.node.length, a.start + from - a.from)); else out.setStartBefore(a.el);
      if (b.node) out.setEnd(b.node, Math.min(b.node.length, b.start + to - b.from)); else out.setEndAfter(b.el);
    } catch { return null; /* silent: the answer was drawn again under it, and only the colour is lost */ }
    return out;
  }
  function paint(part, word) {
    inks?.part.clear();
    inks?.word.clear();
    if (!part) return;
    inks?.part.add(part);
    if (word) inks?.word.add(word);
  }
  function shown(at, length, [start, end]) {
    now.at = at;
    const size = length || (now.text.slice(at, end).match(/^\S+/)?.[0].length ?? 0), word = size ? range(at, at + size) : null;
    now.spot = word || range(start, end);
    paint(range(start, end), word);
    follow();
  }
  // It follows in the middle of the screen, and leaves him alone for a while when he moves it himself.
  const scroller = log.closest("[data-chat-scroll]") || document.scrollingElement;
  let scrolled = 0;
  for (const kind of ["wheel", "touchmove"]) scroller.addEventListener(kind, () => { scrolled = performance.now(); requestAnimationFrame(away); }, {passive: true});
  scroller.addEventListener("scroll", () => { if (now) away(); }, {passive: true});
  addEventListener("keydown", event => { if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End"].includes(event.key) && !event.target.closest("textarea, input")) scrolled = performance.now(); });
  function place() {
    const box = now?.spot?.getBoundingClientRect(), view = scroller.getBoundingClientRect();
    return box && box.height ? {top: box.top - view.top, bottom: box.bottom - view.top, tall: scroller.clientHeight} : null;
  }
  function away() {
    const at = place(), out = at && (at.bottom < 0 ? "up" : at.top > at.tall ? "down" : "");
    jump.hidden = !out;
    if (out) jump.replaceChildren(icon(out), t("jump"));
  }
  function follow(asked) {
    const at = place();
    if (at && (asked || performance.now() - scrolled > 3000) && (at.top < at.tall * .15 || at.bottom > at.tall * .8)) {
      scroller.scrollBy({top: at.top - at.tall * .4, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
    }
    away();
  }
  // A press on a word goes on from it. Links and buttons keep theirs, and so does selecting.
  log.addEventListener("click", event => {
    if (!now?.voice || !now.body.contains(event.target) || event.target.closest("a, button, summary, input, pre, img") || !getSelection().isCollapsed) return;
    const at = document.caretPositionFromPoint?.(event.clientX, event.clientY), old = !at && document.caretRangeFromPoint?.(event.clientX, event.clientY);
    const node = at?.offsetNode || old?.startContainer, offset = at ? at.offset : old?.startOffset;
    const bit = now.bits.find(one => one.node === node && offset >= one.start && offset <= one.start + one.text.length);
    if (!bit) return;
    const spot = bit.from + offset - bit.start, begin = now.text.slice(0, spot).search(/\S+$/);
    scrolled = 0;
    now.paused = false;
    draw();
    say(begin < 0 ? spot : begin);
  });

  // ------------------------------------------------------------- the bar
  const bar = document.createElement("div"), state = document.createElement("span");
  bar.className = "read-bar";
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", t("aloud"));
  state.setAttribute("role", "status");
  function key(name, label, run) {
    const one = document.createElement("button");
    one.type = "button";
    if (name) one.append(icon(name));
    if (label) { one.title = label; one.setAttribute("aria-label", label); }
    one.addEventListener("click", run);
    return one;
  }
  const play = key("", "", () => pause()), how = key("", t("how"), choose), off = key("stop", t("stop"), stop);
  const jump = key("", "", () => { scrolled = 0; follow(true); });
  jump.className = "read-jump";
  how.className = "read-how";
  how.setAttribute("aria-haspopup", "menu");
  bar.append(play, state, jump, how, off);
  const speed = n => new Intl.NumberFormat(LANG).format(n) + "×";
  function draw() {
    const label = t(now.paused ? "go_on" : "pause");
    play.replaceChildren(icon(now.paused ? "play" : "pause"));
    play.title = label;
    play.setAttribute("aria-label", label);
    state.textContent = t(now.paused ? "paused" : "reading");
    how.replaceChildren(speed(liked.speed), icon("down"));
    jump.hidden = true;
    if (!bar.isConnected) (document.querySelector("[data-form]") || log).before(bar);
  }
  async function choose() {
    const own = await mine(now.lang), again = () => { keep(); draw(); if (!now.paused) say(now.at); };
    window.HuoMenu.open(how, t("how"), [
      ...SPEEDS.map(n => ({text: speed(n), on: n === liked.speed, run: () => { liked.speed = n; again(); }})),
      ...(own.length > 1 ? [null, ...own.slice(0, 12).map(one => ({text: one.name.replace(/^Microsoft /, "").replace(/ - .*$/, ""), icon: "speaker", on: one === now.voice, run: () => {
        liked.voice[now.lang] = one.voiceURI;
        now.voice = one;
        again();
      }}))] : [])]);
  }

  // ------------------------------------------------------------- its button under an answer
  function press(on, button = now?.button) {
    if (!button) return;
    const label = t(on ? "stop" : "aloud");
    button.firstElementChild.replaceWith(icon(on ? "stop" : "speaker"));
    button.lastElementChild.textContent = button.title = label;
    button.setAttribute("aria-label", label);
    button.classList.toggle("is-on", on);
  }
  window.HuoRead = {
    stop,
    part: (message, range) => read(message.querySelector(".msg-body"), range),
    attach(meta) {
      if (!meta || meta.querySelector("[data-msg-read]")) return;
      const button = window.BatonChat.answerAction("speaker", t("aloud"));
      button.setAttribute("data-msg-read", "");
      button.addEventListener("click", () => {
        if (now?.button === button) stop(); else read(meta.closest(".msg").querySelector(".msg-body"), null, button);
      });
      meta.append(button);
    }
  };
})();
