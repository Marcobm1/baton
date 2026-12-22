// HX-45: small things of reading and writing in the chat.
// - What he selects in an answer brings up what can be done with it: quote it, ask about it aside,
//   hear it. (With a mouse: on a phone the system has its own menu, and "Quote" is under the answer.)
// - Typing or pasting anywhere goes to the message box.
// - ↑ in an empty box brings back what he sent before, ↓ the way back.
(function () {
  "use strict";
  var root = document.querySelector("[data-chat-root]"), box = root && root.querySelector("[data-text]");
  if (!root) return;
  var es = document.documentElement.lang === "es";
  function say(a, b) { return es ? a : b; }
  function icon(name) { return window.HuoIcon.el(name); }
  var EDITS = "input, textarea, select, [contenteditable]:not([contenteditable=false])";
  var BUSY = "dialog, [role=menu], [role=listbox], [popover], .wb-term, .wb-term-stage, .wb-web-stage";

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
  if (window.HuoCite) act("edit", say("Comentar", "Comment"), function (one) { window.HuoCite(one.msg, one.text); });       // HX-88
  var asideBtn = root.querySelector("[data-ask-aside]");
  var ask = asideBtn && act("chat", say("Preguntar aparte", "Ask aside"), function (one) { document.dispatchEvent(new CustomEvent("huo:ask-aside", { detail: { text: one.text } })); });
  if (window.HuoRead) act("speaker", say("Leer", "Read"), function (one) { window.HuoRead.part(one.msg, one.range); });
  document.body.append(bar);
  function hide() { bar.hidden = true; chosen = null; }
  function look() {
    var sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount || !String(sel).trim()) return hide();
    var range = sel.getRangeAt(0), at = range.commonAncestorContainer, el = at.nodeType === 1 ? at : at.parentElement;
    var msg = el && el.closest(".msg-assistant"), rect = range.getBoundingClientRect(), pane = root.getBoundingClientRect();
    if (!msg || !el.closest(".msg-body") || !msg.querySelector("[data-msg-quote]") || rect.bottom < pane.top || rect.top > pane.bottom) return hide();
    chosen = { msg: msg, text: String(sel).trim(), range: range.cloneRange() };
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
