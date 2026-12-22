// HX-45: small things of reading and writing in the chat.
// - What he selects in an answer brings up what can be done with it: quote it, ask about it aside,
//   hear it. (With a mouse: on a phone the system has its own menu, and "Quote" is under the answer.)
// - Typing or pasting anywhere goes to the message box.
// - ↑ in an empty box brings back what he sent before, ↓ the way back.
// - "Read aloud", with a voice of this device: the text goes to nobody.
(function () {
  "use strict";
  var root = document.querySelector("[data-chat-root]"), box = root && root.querySelector("[data-text]");
  if (!root) return;
  var es = document.documentElement.lang === "es";
  function say(a, b) { return es ? a : b; }
  function icon(name) { return window.HuoIcon.el(name); }
  var EDITS = "input, textarea, select, [contenteditable]:not([contenteditable=false])";
  var BUSY = "dialog, [role=menu], [role=listbox], [popover], .wb-term, .wb-term-stage, .wb-web-stage";

  // ------------------------------------------------------------- read aloud
  var reading = null;                        // {button, end}
  function plain(node) {
    var copy = node.cloneNode(true);
    copy.querySelectorAll(".code-block, pre, svg, button, .msg-tools").forEach(function (el) { el.remove(); });
    copy.querySelectorAll("p, li, h1, h2, h3, h4, h5, h6, td, th, blockquote, br").forEach(function (el) { el.after(document.createTextNode("\n")); });
    return copy.textContent;
  }
  // The language of the text, not of the page: an English answer read with a Spanish voice is noise.
  function language(text) {
    var words = text.toLowerCase().match(/[a-záéíóúñü]+/g) || [], hits = { es: 0, en: 0 };
    var common = { es: /^(el|la|los|las|de|que|y|en|un|una|es|se|no|con|por|para|lo|su|al|del|está|más)$/, en: /^(the|of|and|to|in|is|it|that|for|on|with|as|are|this|be|or|not|you|a|an)$/ };
    words.slice(0, 400).forEach(function (w) { ["es", "en"].forEach(function (l) { if (common[l].test(w)) hits[l]++; }); });
    return hits.es === hits.en ? (es ? "es" : "en") : hits.es > hits.en ? "es" : "en";
  }
  function pieces(text) {                    // short ones: some browsers go quiet in a long one
    var out = [];
    text.split(/\n+/).forEach(function (line) {
      (line.trim().match(/[^.!?…;:]+[.!?…;:]*\s*/g) || []).forEach(function (part) {
        while (part.length > 220) { var cut = part.lastIndexOf(" ", 220); if (cut < 1) cut = 220; out.push(part.slice(0, cut)); part = part.slice(cut); }
        if (/[\p{L}\p{N}]/u.test(part)) out.push(part.trim());
      });
    });
    return out;
  }
  function voices() {
    return new Promise(function (done) {
      var now = speechSynthesis.getVoices();
      if (now.length) return done(now);
      var once = function () { speechSynthesis.removeEventListener("voiceschanged", once); done(speechSynthesis.getVoices()); };
      speechSynthesis.addEventListener("voiceschanged", once);
      setTimeout(once, 1200);
    });
  }
  function stop() {
    var was = reading;
    reading = null;
    speechSynthesis.cancel();
    if (was) was.end();
  }
  function read(text, end) {
    stop();
    var mine = reading = { end: end || function () {} }, parts = pieces(text), lang = language(text);
    if (!parts.length) { stop(); return; }
    voices().then(function (all) {
      if (reading !== mine) return;
      // Only a voice that is in this device: the others send the text to their maker.
      var own = all.filter(function (v) { return v.localService && v.lang.toLowerCase().indexOf(lang) === 0; });
      if (!own.length) {
        stop();
        window.BatonNotify.toast(say("Este dispositivo no tiene una voz propia en ese idioma.", "This device has no voice of its own for that language."), { kind: "bad" });
        return;
      }
      var voice = own.find(function (v) { return v.default; }) || own.find(function (v) { return v.lang === navigator.language; }) || own[0];
      parts.forEach(function (part, n) {
        var one = new SpeechSynthesisUtterance(part);
        one.voice = voice;
        one.lang = voice.lang;
        one.onerror = one.onend = function () { if (reading === mine && n === parts.length - 1) stop(); };
        speechSynthesis.speak(one);
      });
    });
  }
  if ("speechSynthesis" in window) window.addEventListener("pagehide", stop);
  window.HuoRead = "speechSynthesis" in window ? {
    // Its button under an answer; a second press, or another answer, stops it.
    attach: function (meta) {
      if (!meta || meta.querySelector("[data-msg-read]")) return;
      var button = window.BatonChat.answerAction("speaker", say("Leer en voz alta", "Read aloud"));
      var show = function (on) {
        var label = on ? say("Parar la lectura", "Stop reading") : say("Leer en voz alta", "Read aloud");
        button.firstElementChild.replaceWith(icon(on ? "stop" : "speaker"));
        button.lastElementChild.textContent = button.title = label;
        button.setAttribute("aria-label", label);
        button.classList.toggle("is-on", on);
      };
      button.setAttribute("data-msg-read", "");
      button.addEventListener("click", function () {
        if (button.classList.contains("is-on")) { stop(); return; }
        read(plain(meta.closest(".msg").querySelector(".msg-body")), function () { show(false); });
        if (reading) show(true);
      });
      meta.appendChild(button);
    },
    stop: stop
  } : null;
  if (!box) return;

  // ------------------------------------------------------------- what he selects
  var bar = document.createElement("div"), chosen = null;
  bar.className = "pick-bar";
  bar.hidden = true;
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", say("Con lo seleccionado", "With the selection"));
  function act(name, label, run) {
    var b = document.createElement("button");
    b.type = "button";
    b.append(icon(name), label);
    b.addEventListener("pointerdown", function (ev) { ev.preventDefault(); });       // a press would drop the selection
    b.addEventListener("click", function () { var one = chosen; hide(); if (one) run(one); });
    bar.append(b);
    return b;
  }
  act("quote", say("Citar", "Quote"), function (one) { one.msg.querySelector("[data-msg-quote]").click(); });
  var asideBtn = root.querySelector("[data-ask-aside]");
  var ask = asideBtn && act("chat", say("Preguntar aparte", "Ask aside"), function (one) { document.dispatchEvent(new CustomEvent("huo:ask-aside", { detail: { text: one.text } })); });
  if (window.HuoRead) act("speaker", say("Leer", "Read"), function (one) { read(one.text); });
  document.body.append(bar);
  function hide() { bar.hidden = true; chosen = null; }
  function look() {
    var sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount || !String(sel).trim()) return hide();
    var range = sel.getRangeAt(0), at = range.commonAncestorContainer, el = at.nodeType === 1 ? at : at.parentElement;
    var msg = el && el.closest(".msg-assistant"), rect = range.getBoundingClientRect(), pane = root.getBoundingClientRect();
    if (!msg || !el.closest(".msg-body") || !msg.querySelector("[data-msg-quote]") || rect.bottom < pane.top || rect.top > pane.bottom) return hide();
    chosen = { msg: msg, text: String(sel).trim() };
    if (ask) ask.hidden = asideBtn.hidden;
    bar.hidden = false;
    var top = rect.top - bar.offsetHeight - 8;
    bar.style.top = (top > pane.top + 48 ? top : Math.min(rect.bottom + 8, innerHeight - bar.offsetHeight - 8)) + "px";
    bar.style.left = Math.max(pane.left + 8, Math.min(rect.left + rect.width / 2 - bar.offsetWidth / 2, pane.right - bar.offsetWidth - 8)) + "px";
  }
  if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
    document.addEventListener("pointerup", function (ev) { if (!bar.contains(ev.target)) setTimeout(look); });
    document.addEventListener("keyup", function (ev) { if (ev.shiftKey || ev.key === "Shift") look(); });
    document.addEventListener("selectionchange", function () { if (!bar.hidden && window.getSelection().isCollapsed) hide(); });
    document.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
  }

  // ------------------------------------------------------------- typing anywhere
  function free(target) {
    return !box.disabled && box.offsetParent && !(target.closest && (target.closest(EDITS) || target.closest(BUSY))) && !document.querySelector("dialog[open]");
  }
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && !bar.hidden) { hide(); return; }
    if (ev.defaultPrevented || ev.ctrlKey || ev.metaKey || ev.altKey || ev.isComposing || ev.key.length !== 1 || ev.key === " " || ev.key === "?" || !free(ev.target)) return;
    box.focus();                             // the letter itself follows the focus
  });
  document.addEventListener("paste", function (ev) {
    var text = ev.clipboardData ? ev.clipboardData.getData("text/plain") : "", files = ev.clipboardData && ev.clipboardData.files;
    if (ev.defaultPrevented || !free(ev.target) || !(text || files && files.length)) return;
    ev.preventDefault();
    box.focus();
    // The box knows what to do with an image, a file or a long text: it gets the same paste.
    var again = new ClipboardEvent("paste", { clipboardData: ev.clipboardData, bubbles: false, cancelable: true });
    if (box.dispatchEvent(again) && text) {
      box.setRangeText(text, box.selectionStart, box.selectionEnd, "end");
      box.dispatchEvent(new Event("input"));
    }
  });

  // ------------------------------------------------------------- what he sent before
  var step = -1, shown = null;
  box.addEventListener("keydown", function (ev) {
    if (ev.defaultPrevented || ev.isComposing || ev.shiftKey || ev.ctrlKey || ev.metaKey || ev.altKey || ev.key !== "ArrowUp" && ev.key !== "ArrowDown") return;
    var ours = shown !== null && box.value === shown;
    if (!ours) { step = -1; shown = null; if (box.value || ev.key === "ArrowDown") return; }
    var said = Array.from(root.querySelectorAll(".msg-user:not(.msg-auto)")).map(function (el) { return el.querySelector(".msg-body").textContent.trim(); }).filter(Boolean).reverse();
    said = said.filter(function (text, n) { return text !== said[n - 1]; });
    var next = step + (ev.key === "ArrowUp" ? 1 : -1);
    if (!said.length || next >= said.length) { if (ours) ev.preventDefault(); return; }
    ev.preventDefault();
    step = next;
    shown = next < 0 ? null : said[next];
    box.value = shown || "";
    box.dispatchEvent(new Event("input"));
    box.setSelectionRange(box.value.length, box.value.length);
  });
})();
