// HX-81: which press is for what, for every script that listens to one: HuoKey.is(event, "jump").
// The list and what he changed of it come with the page (baton/keys.py); here a press gets its name.
(function () {
  "use strict";
  var d = document.getElementById("huo-keys"), map = {};
  try { map = JSON.parse(d.textContent) || {}; } catch (e) { /* silent: the page works without shortcuts */ }
  var mac = /Mac|iPhone|iPad/.test(navigator.platform || "");
  var NAMED = /^(Enter|Tab|Backspace|Delete|Home|End|PageUp|PageDown|ArrowUp|ArrowDown|ArrowLeft|ArrowRight)$/;
  var SHOWN = { ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→", Escape: "Esc", Backquote: (d && d.dataset.left) || "`", PageUp: "Page ↑", PageDown: "Page ↓" };
  // The names a press can have: where its key is, and the sign that comes out ("Ctrl+/" is Ctrl+Shift+7 in Spanish).
  function names(e) {
    var mods = (e.ctrlKey || e.metaKey ? "Ctrl+" : "") + (e.altKey ? "Alt+" : ""), shift = e.shiftKey ? "Shift+" : "", out = [];
    var at = /^(?:Key([A-Z])|Digit(\d)|(F\d{1,2}))$/.exec(e.code || "");
    if (at) out.push(mods + shift + (at[1] || at[2] || at[3]));
    else if (NAMED.test(e.key)) out.push(mods + shift + e.key);
    else if (e.code === "Space" || e.code === "Backquote") out.push(mods + shift + e.code);
    else if (e.code === "Comma") out.push(mods + shift + ",");
    else if (e.code === "Period") out.push(mods + shift + ".");
    if (e.key && e.key.length === 1 && !/[\p{L}\p{N}\s]/u.test(e.key)) out.push(mods + e.key);
    return out;
  }
  function parts(press) {            // "Ctrl+Shift++" is Ctrl, Shift and +
    return press.replace(/\+(?=.)/g, "\n").split("\n").map(function (k) { return mac && k === "Ctrl" ? "⌘" : mac && k === "Alt" ? "⌥" : SHOWN[k] || k; });
  }
  window.HuoKey = {
    is: function (event, name) {
      var one = map[name];
      return !!one && !event.isComposing && names(event).some(function (n) { return one.k.indexOf(n) >= 0; });
    },
    name: function (event) { return names(event)[0] || ""; },
    all: function () { return Object.keys(map).sort(function (a, b) { return map[a].i - map[b].i; }).map(function (name) { return { name: name, group: map[name].g, keys: map[name].k.map(parts), fixed: !!map[name].f }; }); },
    keys: function (name) { return map[name] ? map[name].k.map(parts) : []; },
    text: function (name) { return map[name] && map[name].k.length ? parts(map[name].k[0]).join(mac ? "" : "+") : ""; },
    parts: parts,
    take: function (now) { map = now; }
  };
  // A title that says its press, "Terminal (Ctrl+J)", says the one it has now.
  document.querySelectorAll("[data-key-title]").forEach(function (el) {
    var text = window.HuoKey.text(el.dataset.keyTitle);
    var said = (el.dataset.tip || el.getAttribute("aria-label") || el.title) + (text ? " (" + text + ")" : "");
    if (el.dataset.tip) el.dataset.tip = said; else el.title = said;      // the rail draws its own (HX-126)
  });
  document.querySelectorAll("[data-key-text]").forEach(function (el) { el.textContent = (window.HuoKey.keys(el.dataset.keyText)[0] || []).join(" "); });

  // ---------------------------------------------------------------- on every page
  function writing(at) { return at.closest && at.closest("input, textarea, select, [contenteditable]"); }
  // F6: from one part of the page to the next: the places, the list, the conversation, the message, the panel, the terminal.
  var AREAS = [".rail", ".chat-sidebar", document.querySelector("[data-log]") ? "[data-log]" : "main", ".composer", "[data-workbench]", "[data-terminal-drawer]"], last = new Map();
  function visible(el) {
    return !el.disabled && !el.closest("[inert]") && !el.matches("details:not([open]) .thread-link")
      && el.getClientRects().length > 0 && getComputedStyle(el).visibility === "visible";
  }
  function area(by) {
    var here = AREAS.map(function (what) { return Array.from(document.querySelectorAll(what)).find(visible); })
      .filter(function (el, i, all) { return el && all.indexOf(el) === i; });
    if (!here.length) return false;
    var on = document.activeElement, at = -1;
    here.forEach(function (el, i) { if (el.contains(on)) at = i; });        // the innermost one
    if (at >= 0) last.set(here[at], on);
    var to = here[at < 0 ? (by > 0 ? 0 : here.length - 1) : (at + by + here.length) % here.length], was = last.get(to);
    var first = was && to.contains(was) && visible(was) ? was : null;
    if (!first && to.matches("[data-log], main")) { to.tabIndex = -1; first = to; }        // read it with the arrows
    if (!first) first = Array.from(to.querySelectorAll('[data-text], [aria-current="page"], [aria-selected="true"], .xterm-helper-textarea')).find(visible)
      || Array.from(to.querySelectorAll("a[href], button, input")).find(visible);
    if (first) first.focus();
    return true;
  }
  var GLOBAL = {
    area: function () { return area(1); }, area_before: function () { return area(-1); },
    settings: function () { location.href = "/settings"; return true; },
    usage: function () { location.href = "/quotas"; return true; },
    theme: function () { var t = window.HuoTheme; if (t) t.apply(t.dark() ? "light" : "dark"); return !!t; },
    "new": function () { if (document.querySelector("[data-chat-root]")) return false; location.href = "/chat"; return true; },
    list: function () {
      var one = !document.querySelector("[data-chat-root]") && Array.from(document.querySelectorAll("[data-sidebar-toggle]")).find(function (el) { return el.getClientRects().length > 0; });
      if (one) one.click();
      return !!one;
    }
  };
  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.isComposing || event.repeat || document.querySelector("dialog[open]")) return;
    var inTerminal = event.target.closest && event.target.closest(".wb-term, .wb-term-stage, .wb-web-stage");
    var name = Object.keys(GLOBAL).find(function (n) { return window.HuoKey.is(event, n); });
    if (!name || inTerminal && name.indexOf("area") !== 0) return;
    if (GLOBAL[name]()) event.preventDefault();
  });
  window.HuoKey.writing = writing;
})();
