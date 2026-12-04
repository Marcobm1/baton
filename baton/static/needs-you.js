// "Needs you" badge on Tasks, with a seen state (GN-112, docs/needs-you.md).
//
// The server lists what waits on the owner on <div class="shell" data-needs-you="id:pr id:checkpoint">
// (task_card.needs_owner_key, the same test as the rows' "Your turn"). This script
// keeps the keys already seen in localStorage and shows only the others:
//
//   [data-needs-badge]       the count on the Tasks link (sidebar and phone tab bar)
//   [data-needs-label]       the link's accessible name, "Tasks, Needs you: 2"
//   [data-needs-bar]         "/tasks: 2 new for you · Mark all seen"
//   [data-needs-key]         a "Your turn" row; its "New" mark shows until it is seen
//   [data-needs-seen]        a task page: opening it counts as seeing it
//
// A key is seen once its task page is opened, its row's link is followed, or
// "Mark all seen" is pressed. Seen is per browser: the phone and the PC keep their own.
(function () {
  "use strict";
  var STORE = "baton-needs-seen";
  var shell = document.querySelector("[data-needs-you]");
  if (!shell) return;

  function keys() { return (shell.dataset.needsYou || "").split(" ").filter(Boolean); }

  function readSeen() {
    try {
      var list = JSON.parse(localStorage.getItem(STORE) || "[]");
      return Array.isArray(list) ? list : [];
    } catch (e) { return []; }  // no storage (private mode) or a broken value: nothing seen
  }

  // Keeps only keys that still wait on the owner, so the list never outgrows the badge.
  function writeSeen(list) {
    var now = keys();
    var kept = list.filter(function (k, i) { return now.indexOf(k) >= 0 && list.indexOf(k) === i; });
    try { localStorage.setItem(STORE, JSON.stringify(kept)); } catch (e) { /* not stored; the badge still updates */ }
    return kept;
  }

  function fmt(text, n) { return (text || "%s").replace("%s", String(n)); }

  function markSeen(more) {
    writeSeen(readSeen().concat(more));
    paint();
  }

  function paint() {
    var seen = readSeen();
    var unseen = keys().filter(function (k) { return seen.indexOf(k) < 0; });
    var n = unseen.length;
    var label = fmt(shell.dataset.needsFmt, n);
    document.querySelectorAll("[data-needs-badge]").forEach(function (el) {
      if (el.textContent !== String(n)) el.textContent = String(n);
      el.title = label;
      el.hidden = n === 0;
      el.dataset.counted = "";
    });
    document.querySelectorAll("[data-needs-label]").forEach(function (el) {
      el.setAttribute("aria-label", n ? el.dataset.needsLabel + ", " + label : el.dataset.needsLabel);
    });
    document.querySelectorAll("[data-needs-bar]").forEach(function (bar) {
      bar.hidden = n === 0;
      var text = bar.querySelector("[data-needs-count]");
      if (text) text.textContent = fmt(text.dataset.fmt, n);
    });
    document.querySelectorAll("[data-needs-key]").forEach(function (row) {
      var fresh = unseen.indexOf(row.dataset.needsKey) >= 0;
      row.classList.toggle("is-new", fresh);
      var mark = row.querySelector(".needs-new");
      if (mark) mark.hidden = !fresh;
    });
  }

  // A task page that waits on the owner: seen by opening it.
  var opened = Array.prototype.map.call(document.querySelectorAll("[data-needs-seen]"),
    function (el) { return el.dataset.needsSeen; });
  if (opened.length) writeSeen(readSeen().concat(opened)); else if (readSeen().length) writeSeen(readSeen());

  // Delegated on document: the bar and the rows are replaced by live updates (static/live.js).
  document.addEventListener("click", function (event) {
    var target = event.target instanceof Element ? event.target : null;
    if (!target) return;
    if (target.closest("[data-needs-mark-all]")) { markSeen(keys()); return; }
    var link = target.closest("a[href]");
    var row = link && link.closest("[data-needs-key]");
    if (row) markSeen([row.dataset.needsKey]);
  });
  // The /tasks list was updated in place: its fresh keys replace the page's.
  document.addEventListener("baton:live", function () {
    var fresh = document.querySelector("[data-needs-you-live]");
    if (fresh) shell.dataset.needsYou = fresh.getAttribute("data-needs-you-live") || "";
    paint();
  });
  // Another tab marked something seen.
  window.addEventListener("storage", function (event) { if (event.key === STORE) paint(); });
  paint();
})();
