// HX-37: the chat from the keyboard, and the list of its keys (Ctrl+/, or "?" when not writing).
// Each command presses the control he would press, so it does what that control does and
// nothing where there is none. Ctrl+K lists them too, with their keys (workspace-jump.js).
(function () {
  "use strict";
  var root = document.querySelector("[data-chat-root]");
  if (!root) return;
  var T = {};
  try { T = JSON.parse(document.getElementById("keys-strings").textContent) || {}; } catch (e) { /* silent: no labels, the keys still work */ }
  var mac = /Mac|iPhone|iPad/.test(navigator.platform || "");
  var dialog = null;

  function shown(selector) {
    return Array.from(document.querySelectorAll(selector)).find(function (el) { return !el.disabled && el.getClientRects().length > 0; });
  }
  function press(selector) {
    return { can: function () { return Boolean(shown(selector)); }, run: function () { shown(selector).click(); } };
  }
  function tab(name, then) {
    return { can: function () { return Boolean(window.HuoPanel); },
      run: function () { Promise.resolve(window.HuoPanel.open(name)).then(then || function () {}); } };
  }
  // The next conversation in the list as it is shown, up or down from the open one.
  function neighbour(by) {
    var rows = Array.from(document.querySelectorAll(".thread-item:not([hidden]) .thread-link")), at = rows.findIndex(function (a) { return a.hasAttribute("aria-current"); });
    return at < 0 ? rows[by > 0 ? 0 : rows.length - 1] : rows[at + by];
  }
  function go(by) {
    return { can: function () { return Boolean(neighbour(by)); }, run: function () {
      var row = neighbour(by);
      row.click();
      requestAnimationFrame(function () {
        var now = document.querySelector('.thread-link[aria-current="page"]');
        if (now) now.scrollIntoView({ block: "nearest" });
      });
    } };
  }

  // [group, label, keys as shown, what matches them (none: another script has them), what it does]
  function ctrl(code, shift) {
    return function (e) { return (e.ctrlKey || e.metaKey) && !e.altKey && e.shiftKey === Boolean(shift) && e.code === code; };
  }
  function alt(code) {
    return function (e) { return e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code === code; };
  }
  var COMMANDS = [
    ["chats", "new", ["Ctrl", "Shift", "O"], ctrl("KeyO", true), press("[data-sidebar-new], [data-new]")],
    ["chats", "up", ["Alt", "↑"], alt("ArrowUp"), go(-1)],
    ["chats", "down", ["Alt", "↓"], alt("ArrowDown"), go(1)],
    ["chats", "recent", ["Alt", T.key_left || "`"], null, null],
    ["chats", "find", ["Ctrl", "F"], null, { can: function () { return Boolean(window.HuoFind); }, run: function () { window.HuoFind.open(); } }],
    ["chats", "jump", ["Ctrl", "K"], null, null],
    ["chats", "list", ["Ctrl", "B"], ctrl("KeyB"), press("[data-sidebar-toggle]")],
    ["write", "send", ["Enter"], null, null],
    ["write", "other", ["Ctrl", "Enter"], null, null],
    ["write", "next", ["Alt", "Enter"], null, null],
    ["write", "line", ["Shift", "Enter"], null, null],
    ["write", "keep", ["Ctrl", "S"], null, { can: function () { return Boolean(window.HuoMore); }, run: function () { window.HuoMore.keep(); } }],
    ["write", "before", ["↑"], null, null],
    ["write", "model", ["Ctrl", "Shift", "M"], ctrl("KeyM", true), press('[data-cc-chip="model"]')],
    ["write", "mode", ["Shift", "Tab"], null, null],
    ["write", "stop", ["Esc"], null, null],
    ["panel", "changes", ["Ctrl", "D"], ctrl("KeyD"), tab("changes")],
    ["panel", "branch", ["Ctrl", "Shift", "G"], ctrl("KeyG", true), { can: function () { return Boolean(window.HuoBranches && document.querySelector("[data-branch-chip]:not([hidden])")); },
      run: function () { window.HuoBranches.open(document.querySelector("[data-branch-chip]")); } }],
    ["panel", "files", ["Ctrl", "P"], ctrl("KeyP"), tab("files", function () {
      var box = shown("#workbench .wb-search");
      if (box) { box.focus(); box.select(); }
    })],
    ["panel", "inside", ["Ctrl", "Shift", "F"], ctrl("KeyF", true), { can: function () { return Boolean(window.HuoPanel); }, run: function () {
      var chosen = String(window.getSelection() || "").trim();
      window.HuoPanel.open("find", { focus: true, q: chosen.length < 80 && chosen.indexOf("\n") < 0 ? chosen : "" });
    } }],
    ["panel", "side", ["Ctrl", "Alt", "B"], null, press("[data-panel-toggle]")],
    ["panel", "terminal", ["Ctrl", "J"], null, press("[data-terminal-toggle]")],
    ["panel", "editor", ["Ctrl", "O"], ctrl("KeyO"), { can: function () { return Boolean(window.HuoEditor); }, run: function () { window.HuoEditor.open(); } }],
    // HX-71: inside a terminal, which reads them itself (workbench-screen.js).
    ["term", "term_find", ["Ctrl", "F"], null, null],
    ["term", "term_beside", ["Ctrl", "Shift", "D"], null, null],
    ["term", "term_stack", ["Ctrl", "Shift", "E"], null, null],
    ["term", "term_move", ["Ctrl", "Shift", "← →"], null, null],
    ["term", "term_new", ["Ctrl", "Shift", T.key_left || "`"], null, null],
    ["term", "term_copy", ["Ctrl", "C"], null, null],
    ["term", "term_all", ["Ctrl", "Shift", "A"], null, null],
    ["term", "term_ends", ["Ctrl", "Shift", "Home / End"], null, null],
    ["term", "term_size", ["Ctrl", "+ − 0"], null, null],
    ["all", "keys", ["Ctrl", "/"], function (e) {
      var writing = e.target.closest("input, textarea, select, [contenteditable]");
      return !e.altKey && (e.key === "/" && (e.ctrlKey || e.metaKey) || e.key === "?" && !e.ctrlKey && !e.metaKey && !writing);
    }, { can: function () { return true; }, run: open }]
  ];
  function words(keys) { return keys.map(function (k) { return mac && k === "Ctrl" ? "⌘" : mac && k === "Alt" ? "⌥" : k; }); }
  function usable(c) {
    if (c[0] === "term") return Boolean(document.querySelector("[data-terminal-toggle]"));
    if (c[1] === "terminal" || c[1] === "side") return Boolean(shown(c[1] === "side" ? "[data-panel-toggle]" : "[data-terminal-toggle]"));
    return !c[4] || c[1] === "up" || c[1] === "down" || c[4].can();
  }

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.isComposing || event.repeat && event.code !== "ArrowUp" && event.code !== "ArrowDown") return;
    var command = COMMANDS.find(function (c) { return c[3] && c[3](event); });
    if (!command) return;
    if (event.target.closest(".wb-term, .wb-term-stage, .wb-web-stage") || document.querySelector("dialog[open]")) return;
    if (!command[4].can()) return;
    event.preventDefault();
    command[4].run();
  });

  function open() {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "keys-dialog";
      dialog.setAttribute("aria-labelledby", "keys-title");
      document.body.append(dialog);
      dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });
    }
    var head = document.createElement("div"), title = document.createElement("h2"), close = document.createElement("button");
    head.className = "keys-head";
    title.id = "keys-title";
    title.textContent = T.title || "";
    close.type = "button";
    close.setAttribute("aria-label", T.close || "Close");
    close.append(window.HuoIcon.el("x"));
    close.addEventListener("click", function () { dialog.close(); });
    head.append(title, close);
    var groups = document.createElement("div");
    groups.className = "keys-groups";
    ["chats", "all", "term", "write", "panel"].forEach(function (name) {
      if (name === "chats" || name === "write") groups.append(document.createElement("div"));       // two columns
      var mine = COMMANDS.filter(function (c) { return c[0] === name && usable(c); });
      if (!mine.length) return;
      var box = document.createElement("section"), rows = document.createElement("dl");
      if (T["group_" + name]) { var h = document.createElement("h3"); h.textContent = T["group_" + name]; box.append(h); }
      mine.forEach(function (c) {
        var row = document.createElement("div"), what = document.createElement("dt"), keys = document.createElement("dd");
        what.textContent = T[c[1]] || c[1];
        words(c[2]).forEach(function (k) { var kbd = document.createElement("kbd"); kbd.textContent = k; keys.append(kbd); });
        row.append(what, keys);
        rows.append(row);
      });
      box.append(rows);
      groups.lastChild.append(box);
    });
    dialog.replaceChildren(head, groups);
    dialog.showModal();
  }

  window.HuoKeys = {
    open: open,
    // For Ctrl+K: what can be done now, each with its keys.
    commands: function () {
      return COMMANDS.filter(function (c) { return c[4] && usable(c) && c[4].can(); }).map(function (c) {
        return { title: T[c[1]] || c[1], keys: words(c[2]).join(mac ? "" : "+"), run: c[4].run };
      });
    }
  };
  var fresh = document.querySelector("[data-sidebar-new]");
  if (fresh) fresh.title += " (" + words(["Ctrl", "Shift", "O"]).join("+") + ")";
})();
