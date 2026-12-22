// HX-36: find in this conversation (Ctrl+F, or "Find" from a search in the list or Ctrl+K).
// It looks at what was written, his and the agents'; steps and their output are not looked at.
// The browser's own search is one more Ctrl+F away. Nothing of the page is changed: matches
// are painted with the CSS Custom Highlight API.
(function () {
  "use strict";
  var scroller = document.querySelector("[data-chat-scroll]");
  if (!scroller) return;
  var T = {};
  try { T = JSON.parse((document.getElementById("find-strings") || {}).textContent || "{}"); } catch (e) { /* silent: English */ }
  var paint = window.CSS && CSS.highlights && window.Highlight;
  var bar = null, input, count, found = [], at = -1, wanted = "", timer = 0, watcher = null;

  // One letter for one letter, so a place in the folded text is the same place in the page.
  function fold(text) {
    var low = text.toLowerCase(), out = "";
    if (low.length !== text.length) low = text;
    for (var i = 0; i < low.length; i++) out += low.charCodeAt(i) < 128 ? low[i] : low[i].normalize("NFD")[0];
    return out;
  }
  function log() { return document.querySelector("[data-log], [data-saved-log]"); }

  // The matches of `query` in one message, also across bold, links and code.
  function inside(body, query, out) {
    // The code behind a drawing is not in sight (HX-63).
    var walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, function (n) { return n.parentElement.closest(".is-drawn > pre") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT; }), nodes = [], text = "", node, last = null;
    while ((node = walk.nextNode())) {
      var block = node.parentElement.closest("p, li, td, th, pre, h3, h4, h5, h6, blockquote, .msg-body");
      if (last && block !== last) text += "\n";                 // never across two paragraphs
      last = block;
      nodes.push([text.length, node]);
      text += node.data;
    }
    text = fold(text);
    function place(index, end) {
      var n = nodes.length - 1;
      while (n > 0 && (end ? nodes[n][0] >= index : nodes[n][0] > index)) n--;
      return [nodes[n][1], Math.min(index - nodes[n][0], nodes[n][1].length)];
    }
    for (var from = text.indexOf(query); from >= 0; from = text.indexOf(query, from + query.length)) {
      var range = document.createRange(), a = place(from, false), b = place(from + query.length, true);
      range.setStart(a[0], a[1]);
      range.setEnd(b[0], b[1]);
      out.push(range);
    }
  }
  function look(keep) {
    var query = fold(input.value.trim().replace(/\s+/g, " ")), here = found[at], was = here && here.startContainer.isConnected ? here : null;
    found = [];
    if (query) {
      document.dispatchEvent(new Event("huo:draw-all"));        // a long chat draws its older answers late
      log().querySelectorAll(".msg-body").forEach(function (body) { inside(body, query, found); });
    }
    if (!found.length) at = -1;
    else if (keep && was) at = Math.max(0, found.findIndex(function (r) { return r.compareBoundaryPoints(Range.START_TO_START, was) >= 0; }));
    else at = nearest();
    show(!keep);
  }
  // From where he is: the last match that starts above the bottom of what he sees.
  function nearest() {
    var low = scroller.getBoundingClientRect().bottom;
    for (var i = found.length - 1; i > 0; i--) if (found[i].getBoundingClientRect().top < low) return i;
    return 0;
  }
  function show(move) {
    count.textContent = found.length ? (at + 1) + "/" + found.length : input.value.trim() ? T.none || "Nothing" : "";
    bar.classList.toggle("is-none", !found.length && Boolean(input.value.trim()));
    bar.querySelectorAll("[data-step]").forEach(function (b) { b.disabled = found.length < 2; });
    if (paint) {
      var all = new Highlight(), one = new Highlight();
      found.forEach(function (r, i) { (i === at ? one : all).add(r); });
      one.priority = 1;
      CSS.highlights.set("huo-find", all);
      CSS.highlights.set("huo-find-here", one);
    }
    if (move && at >= 0) go();
  }
  function go() {
    var el = found[at].startContainer.parentElement, shut;
    // A match in something folded: open it first.
    while ((shut = el.closest("details:not([open])"))) shut.open = true;
    var folded = el.closest(".is-folded");
    if (folded && folded.nextElementSibling && folded.nextElementSibling.matches("button")) folded.nextElementSibling.click();
    else if (folded && folded.querySelector("[data-code-more]")) folded.querySelector("[data-code-more]").click();
    var box = found[at].getBoundingClientRect(), view = scroller.getBoundingClientRect();
    var top = view.top + bar.offsetHeight + 24;                  // under the bar is not in sight
    if (!box.height || box.top < top || box.bottom > view.bottom - 160) {
      el.scrollIntoView({ block: "center" });
      // A long paragraph: the match itself, not its middle.
      box = found[at].getBoundingClientRect();
      if (box.top < top || box.bottom > view.bottom - 60) scroller.scrollTop += box.top - (view.top + view.height / 3);
    }
  }
  function step(by) {
    if (!found.length) return;
    at = (at + by + found.length) % found.length;
    show(true);
  }

  function close() {
    if (!bar || bar.hidden) return;
    bar.hidden = true;
    found = [];
    at = -1;
    wanted = "";
    if (watcher) watcher.disconnect();
    if (paint) { CSS.highlights.delete("huo-find"); CSS.highlights.delete("huo-find-here"); }
    var box = document.querySelector("[data-text]");
    if (box && !box.disabled && !matchMedia("(pointer: coarse)").matches) box.focus({ preventScroll: true });
  }
  function button(icon, label, run) {
    var b = document.createElement("button");
    b.type = "button";
    b.title = label;
    b.setAttribute("aria-label", label);
    b.append(window.HuoIcon.el(icon));
    b.addEventListener("click", run);
    return b;
  }
  function make() {
    bar = document.createElement("div");
    bar.className = "chat-find";
    bar.setAttribute("role", "search");
    input = document.createElement("input");
    input.type = "text";
    input.maxLength = 200;
    input.placeholder = T.label || "Find in this conversation";
    input.setAttribute("aria-label", input.placeholder);
    count = document.createElement("span");
    count.setAttribute("role", "status");
    var up = button("up", T.previous || "Previous", function () { step(-1); }), down = button("down", T.next || "Next", function () { step(1); });
    up.dataset.step = down.dataset.step = "";
    bar.append(input, count, up, down, button("x", T.close || "Close", close));
    input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(look, 120); });
    bar.addEventListener("keydown", function (event) {
      if (event.isComposing) return;
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); }
      else if (event.key === "Enter" && event.target === input) { event.preventDefault(); step(event.shiftKey ? -1 : 1); }
    });
    var lane = document.createElement("div");       // no height: the conversation does not move
    lane.className = "chat-find-lane";
    lane.append(bar);
    scroller.parentElement.insertBefore(lane, scroller);
    watcher = new MutationObserver(function () {
      clearTimeout(timer);
      timer = setTimeout(function () { if (!bar.hidden) look(!wanted); if (found.length) wanted = ""; }, 250);
    });
  }
  function open(query) {
    if (!log()) return false;
    if (!bar) make();
    bar.hidden = false;
    var chosen = String(window.getSelection() || "").trim();
    if (typeof query === "string") input.value = wanted = query;
    else if (chosen && chosen.length < 80 && chosen.indexOf("\n") < 0) input.value = chosen;
    watcher.disconnect();
    watcher.observe(log(), { childList: true, subtree: true, characterData: true });
    look();
    if (typeof query !== "string" || !matchMedia("(pointer: coarse)").matches) { input.focus(); input.select(); }
    return true;
  }
  document.addEventListener("keydown", function (event) {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey || event.code !== "KeyF") return;
    if (event.target.closest(".chat-find, .wb-term, .wb-term-stage, .wb-web-stage, [role=dialog]") || document.querySelector("dialog[open]")) return;
    if (open()) event.preventDefault();
  });

  var item = document.querySelector("[data-chat-find]");        // the ⋯ menu, where there are no keys
  if (item) item.addEventListener("click", function () { item.closest("details").open = false; open(); });

  // A conversation opened from a search says it was shown ("huo:thread"): at what was found in it.
  window.HuoFind = { open: open, close: close };
  function shown(id) {
    var next = window.HuoFindNext;
    window.HuoFindNext = "";
    if (next) open(next);
    else if (bar && bar.dataset.thread !== id) close();
    if (bar) bar.dataset.thread = id;
  }
  // The page empties before it draws the next one: that is not a conversation shown.
  document.addEventListener("huo:thread", function (event) { if (event.detail.id) shown(event.detail.id); else close(); });
  function arrive() {
    var asked = /^#find=(.+)$/.exec(location.hash);
    if (!asked) return;
    try { window.HuoFindNext = decodeURIComponent(asked[1]).slice(0, 200); } catch (e) { /* silent: not a search of ours */ }
    history.replaceState(history.state, "", location.pathname + location.search);
  }
  arrive();
  // Ctrl+K to the conversation that is open already: only the end of the address changes.
  window.addEventListener("hashchange", function () { arrive(); if (window.HuoFindNext) shown(bar ? bar.dataset.thread || "" : ""); });
  // One that can only be read (chat-saved.js) says nothing when it is drawn.
  window.addEventListener("load", function () { if (window.HuoFindNext) shown(""); });
})();
