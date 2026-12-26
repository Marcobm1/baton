// HX-68: what every page knows of his projects without loading more: the name and the mark he gave each one, where a new
// conversation in it opens, and the door to the dialog that adds and changes them (projects.js, loaded when it opens).
//   data-project-do="sources" on any button opens it; data-project-key="owner/name" says which project.
(function () {
  "use strict";
  var script = document.currentScript, own = {}, known = false, HUES = 6;
  function plain(key) { return String(key || "").replace(/@[0-9a-f]{8}$/, ""); }
  function of(key) { return own[plain(key)] || {}; }
  function is(key) { return /[/:]/.test(key || ""); }          // not the folder for tests, nor the local AI's
  function letters(node, name, icon) {
    node.textContent = icon.text || Array.from(name).slice(0, 2).join("").toUpperCase();
    return node;
  }
  // Whose chat it is, at a glance: his icon for it, or two letters on a colour of their own.
  function mark(label, key, preview) {
    var name = String(label || "").split("/").pop(), icon = preview || of(key).icon || {}, node = document.createElement("span");
    node.className = "thread-mono";
    node.setAttribute("aria-hidden", "true");
    node.dataset.hue = icon.hue !== undefined ? icon.hue : Array.from(name).reduce(function (sum, c) { return (sum * 31 + c.charCodeAt(0)) % 9973; }, 7) % HUES;
    if (icon.kind === "drawn" && window.HuoIcon) node.appendChild(window.HuoIcon.el(icon.name));
    else if (icon.kind === "file") {
      var picture = document.createElement("img");
      picture.alt = "";
      picture.addEventListener("error", function () { node.classList.remove("is-picture"); letters(node, name, {}); });      // its file is gone
      picture.src = "/api/chat-projects/icon?" + new URLSearchParams({ key: plain(key), path: icon.path });
      node.classList.add("is-picture");
      node.appendChild(picture);
    } else letters(node, name, icon);
    return node;
  }
  // A new conversation there. The server opens it with the agent the project starts with; a page that knows of none
  // says the last one he used, and saves a second load.
  function chat(key) {
    var last = "";
    try { last = localStorage.getItem("baton-chat-agent") || ""; } catch (e) { /* silent: no storage, then the server says */ }
    return "/chat?" + (known && !(of(key).start || {}).agent && last && last !== "local" ? "agent=" + encodeURIComponent(last) + "&" : "") + "folder=" + encodeURIComponent(key);
  }
  function run(act) {
    return import(script.src.replace("projects-loader.js", "projects.js")).then(act).catch(function (error) {
      console.warn("The projects failed to load:", error && error.name);
      window.BatonNotify.toast(script.dataset.failed, { kind: "bad" });
    });
  }
  function open(view, options) { return run(function (m) { return m.open(view, options || {}); }); }
  // Projects and the chat share the same marks. A live refresh replaces the cards, while most list
  // refreshes leave the marks alone. Keep the existing images in that case.
  var cards = document.getElementById("projects-live"), painted = new WeakMap();
  function dressCards() {
    if (!cards) return;
    var labels = new Map(Object.keys(own).map(function (key) { return [key.toLowerCase(), key]; }));
    cards.querySelectorAll(".project-avatar").forEach(function (slot) {
      var row = slot.closest("[data-repository]"), repo = row.dataset.repository;
      var key = labels.get(repo.toLowerCase()) || repo, name = row.querySelector(".c-name").textContent;
      var stamp = JSON.stringify([key, name, of(key).icon]);
      if (painted.get(slot) === stamp) return;
      slot.replaceChildren(mark(name, key));
      painted.set(slot, stamp);
    });
  }
  // Filter the selected status in place. The query stays on this page and survives live refreshes.
  var find = document.querySelector("[data-project-find]");
  if (cards && find) {
    var count = document.querySelector("[data-project-count]"), none = document.querySelector("[data-project-none]");
    var plainText = function (value) { return value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase(); };
    var filter = function () {
      var words = plainText(find.value).split(/\s+/).filter(Boolean), matches = 0, total = 0;
      cards.querySelectorAll(".project-list").forEach(function (list) {
        var any = false, group = list.previousElementSibling;
        list.querySelectorAll(".project-card").forEach(function (row) {
          var text = words.length ? plainText(row.dataset.repository + " " + row.querySelector(".project-copy").textContent) : "";
          row.hidden = !words.every(function (word) { return text.includes(word); });
          if (!row.hidden) { matches++; any = true; }
          total++;
        });
        list.hidden = !any;
        if (group?.matches(".group")) group.hidden = !any;
      });
      var result = words.length ? matches + " / " + total : "";
      if (count.textContent !== result) count.textContent = result;
      none.hidden = !words.length || matches > 0 || !total;
    };
    var clear = function () { find.value = ""; filter(); find.focus(); };
    find.parentElement.hidden = false;
    find.addEventListener("input", filter);
    find.addEventListener("keydown", function (event) {
      if (event.isComposing) return;
      if (event.key === "Escape" && find.value) { event.preventDefault(); event.stopPropagation(); clear(); }
      if (event.key === "Enter" && find.value.trim()) {
        var results = cards.querySelectorAll(".project-card:not([hidden]) .c-name");
        if (results.length === 1) { event.preventDefault(); results[0].click(); }
      }
    });
    document.querySelector("[data-project-clear]").addEventListener("click", clear);
    if (find.value) filter();
  }
  if (cards) document.addEventListener("baton:live", function (event) {
    if (event.detail.region !== cards) return;
    dressCards();
    if (find && find.value) filter();
  });
  document.addEventListener("click", function (event) {
    var press = event.target.closest && event.target.closest("[data-project-do]");
    if (press) open(press.dataset.projectDo, { key: press.dataset.projectKey || "", from: press });
  });
  window.HuoProjects = { of: of, is: is, mark: mark, chat: chat, open: open,
    mount: function (node) { return run(function (m) { return m.mount(node); }); },
    take: function (all) { own = all || {}; known = true; if (all) dressCards(); },
    put: function (key, one) { if (one) own[key] = one; else delete own[key]; dressCards(); } };
})();
