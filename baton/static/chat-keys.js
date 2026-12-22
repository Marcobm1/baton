// HX-37, HX-81: the chat from the keyboard, and the list of its keys (Ctrl+/, or "?" when not writing).
// Each command presses the control he would press, so it does what that control does and
// nothing where there is none. Ctrl+K lists them too, with their keys (workspace-jump.js).
(function () {
  "use strict";
  var root = document.querySelector("[data-chat-root]");
  if (!root) return;
  var T = {};
  try { T = JSON.parse(document.getElementById("keys-strings").textContent) || {}; } catch (e) { /* silent: no labels, the keys still work */ }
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

  function undoable() { return Array.from(document.querySelectorAll(".notify-action")).pop(); }      // the last "Undo" on the screen
  // One of the open conversation's own actions, as its menu in the list has them (chat-common.js).
  function mine(what) {
    return { can: function () { return Boolean(window.HuoRow && window.HuoRow[what]); }, run: function () { window.HuoRow[what](); } };
  }
  // The number of the pull request of the branch he is on, as the Git button finds it.
  function pullNumber() {
    fetch("/api/workbench/git?" + new URLSearchParams({ folder: window.HuoRow.folder }), { cache: "no-store" })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : ""); return j.pull; }); })
      .then(function (pull) { if (pull) window.BatonNotify.copyAndTell("#" + pull.number); else window.BatonNotify.toast(T.no_pull || ""); })
      .catch(function (e) { window.BatonNotify.toast(e.message || T.no_pull || "", { kind: "bad" }); });
  }
  function effort(by) {
    function pick() { return root.querySelector("[data-oc-effort], [data-effort]"); }
    function next() {
      var at = pick(), levels = at && !at.disabled ? Array.from(at.options).filter(function (o) { return !o.disabled && !o.hidden && o.value !== "default"; }) : [];
      if (levels.length < 2) return null;
      // "default" is the middle one: from there it goes up or down like from any other.
      var now = levels.findIndex(function (o) { return o.selected; });
      if (now < 0) now = by > 0 ? Math.ceil(levels.length / 2) - 1 : Math.floor(levels.length / 2);
      return levels[now + by] || null;
    }
    return { can: function () { return Boolean(next()); }, run: function () {
      var at = pick(), to = next();
      at.value = to.value;
      at.dispatchEvent(new Event("change", { bubbles: true }));
      if (window.BatonNotify) window.BatonNotify.toast((T.more_now || "{level}").replace("{level}", to.textContent.trim()), { ms: 1800 });
    } };
  }
  function inPanel(what) {
    return { can: function () { return Boolean(window.HuoPanel && window.HuoPanel.can(what)); }, run: function () { window.HuoPanel.act(what); } };
  }

  // What each one does. Its press is in baton/keys.py, or what he changed it for (HuoKey, keys.js);
  // the ones marked `there` are read by the script of what they open.
  function there(can, run) { return { there: true, can: can, run: run }; }
  var ACTIONS = {
    "new": press("[data-sidebar-new], [data-new]"), up: go(-1), down: go(1),
    find: there(function () { return Boolean(window.HuoFind); }, function () { window.HuoFind.open(); }),
    list: press("[data-sidebar-toggle]"),
    pin: mine("pin"), done: mine("done"), archive: mine("archive"), rename: mine("rename"), link: mine("link"),
    popout: mine("popout"), retitle: mine("retitle"), path: mine("path"), pull_number: { can: function () { return Boolean(window.HuoRow && window.HuoRow.folder); }, run: pullNumber },        // HX-90
    undo: there(function () { return Boolean(undoable()); }, function () { undoable().click(); }),       // chat-common.js
    keep: there(function () { return Boolean(window.HuoMore); }, function () { window.HuoMore.keep(); }),
    model: press('[data-cc-chip="model"]'), more: effort(1), less: effort(-1),
    changes: tab("changes"),
    branch: { can: function () { return Boolean(window.HuoBranches && document.querySelector("[data-branch-chip]:not([hidden])")); },
      run: function () { window.HuoBranches.open(document.querySelector("[data-branch-chip]")); } },
    files: tab("files", function () {
      var box = shown("#workbench .wb-search");
      if (box) { box.focus(); box.select(); }
    }),
    inside: { can: function () { return Boolean(window.HuoPanel); }, run: function () {
      var chosen = String(window.getSelection() || "").trim();
      window.HuoPanel.open("find", { focus: true, q: chosen.length < 80 && chosen.indexOf("\n") < 0 ? chosen : "" });
    } },
    side: Object.assign(press("[data-panel-toggle]"), { there: true }), terminal: Object.assign(press("[data-terminal-toggle]"), { there: true }),
    pull_link: { can: function () { return Boolean(window.HuoPullLink); }, run: function () { window.HuoPullLink(); } },
    full: inPanel("full"), tab_close: inPanel("tab_close"), tab_back: inPanel("tab_back"),
    editor: { can: function () { return Boolean(window.HuoEditor); }, run: function () { window.HuoEditor.open(); } },
    keys: { can: function () { return true; }, run: open }
  };
  var PARTS = { side: "[data-panel-toggle]", terminal: "[data-terminal-toggle]" };
  function usable(c) {
    if (c.group === "term") return Boolean(document.querySelector("[data-terminal-toggle]"));
    if (PARTS[c.name]) return Boolean(shown(PARTS[c.name]));
    if (/^(tab_|full$)/.test(c.name)) return Boolean(window.HuoPanel);
    if (/^(up|down|pin|archive|rename|link|undo|more|less|popout|retitle|path|pull_number)$/.test(c.name)) return true;       // they are there, though maybe not now
    return !ACTIONS[c.name] || ACTIONS[c.name].can();
  }

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.isComposing || event.repeat && event.code !== "ArrowUp" && event.code !== "ArrowDown") return;
    var writing = window.HuoKey.writing(event.target);
    var name = event.key === "?" && !event.ctrlKey && !event.metaKey && !writing ? "keys"
      : Object.keys(ACTIONS).find(function (n) { return !ACTIONS[n].there && window.HuoKey.is(event, n); });
    if (event.target.closest(".wb-term, .wb-term-stage, .wb-web-stage") || document.querySelector("dialog[open]")) return;
    var nth = !name && event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey && /^Digit([1-9])$/.exec(event.code || "");
    if (nth) {
      var row = document.querySelectorAll(".thread-item:not([hidden]) .thread-link")[nth[1] - 1];
      if (row) { event.preventDefault(); row.click(); }
      return;
    }
    if (!name || !ACTIONS[name].can()) return;
    event.preventDefault();
    ACTIONS[name].run();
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
    var change = document.createElement("a");
    change.className = "btn ghost small";
    change.href = "/settings#s-keys";
    change.textContent = T.change || "Change them";
    head.append(title, change, close);
    var groups = document.createElement("div");
    groups.className = "keys-groups";
    ["chats", "all", "term", "write", "panel"].forEach(function (name) {
      if (name === "chats" || name === "write") groups.append(document.createElement("div"));       // two columns
      var some = window.HuoKey.all().filter(function (c) { return c.group === name && c.keys.length && usable(c); });
      if (!some.length) return;
      var box = document.createElement("section"), rows = document.createElement("dl");
      if (T["group_" + name]) { var h = document.createElement("h3"); h.textContent = T["group_" + name]; box.append(h); }
      some.forEach(function (c) {
        var row = document.createElement("div"), what = document.createElement("dt"), keys = document.createElement("dd");
        what.textContent = T[c.name] || c.name;
        c.keys[0].forEach(function (k) { var kbd = document.createElement("kbd"); kbd.textContent = k; keys.append(kbd); });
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
      return window.HuoKey.all().filter(function (c) { return ACTIONS[c.name] && usable(c) && ACTIONS[c.name].can(); }).map(function (c) {
        return { title: T[c.name] || c.name, keys: window.HuoKey.text(c.name), run: ACTIONS[c.name].run };
      });
    }
  };
  var fresh = document.querySelector("[data-sidebar-new]"), press0 = window.HuoKey.text("new");
  if (fresh && press0) fresh.title += " (" + press0 + ")";
})();
