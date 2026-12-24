// "Needs you" badge on Tasks, with a seen state (GN-112, docs/needs-you.md).
//
// The server lists what waits on the owner on <div class="shell" data-needs-you="id:pr id:checkpoint">
// (task_card.needs_owner_key, the same test as the rows' "Your turn"). This script
// keeps the keys already seen in localStorage and shows only the others:
//
//   [data-needs-badge]       the count on the Tasks and the Chat links (sidebar and phone tab
//                            bar); HX-12: a key "chat-<id>:..." counts on Chat, the rest on Tasks
//   [data-needs-label]       the link's accessible name, "Tasks, Needs you: 2"
//   [data-needs-bar]         "/tasks: 2 new for you · Mark all seen"
//   [data-needs-key]         a "Your turn" row; its "New" mark shows until it is seen
//   [data-needs-seen]        a task page: opening it counts as seeing it
//
// A key is seen once its task page is opened, its row's link is followed, or
// "Mark all seen" is pressed. HX-127: seen and put off are shared by all his devices, and
// [data-inbox-dot] on the links to the inbox says that something in it is new.
//
// GN-155, "Later" (snooze):
//
//   [data-snooze-key]        an item that can be put off: a "Your turn" or failed row,
//                            a Needs-attention item. The key names the item's state
//                            ("<id>:pr", "<id>:failed", "owner:<hash>"), so a snooze
//                            ends by itself when the state changes.
//   [data-snooze-open]       its "Later" button: opens #snooze-menu, or brings it back
//   [data-snooze-list]       a list whose put-off items fold under "Snoozed (N)"
//   [data-snooze-count]      a count that leaves out what was put off
//   [data-next-for-you]      "Next for you: … →": the first link not put off
//
// A put-off "Your turn" key also leaves the badge and the "new for you" bar.
//
// GN-156, on every page: while the page is visible, GET /api/needs every 30 s keeps the
// keys (so the badge) right, puts the count in the title ("(2) Huo") and shows one toast
// for a key not seen before. The keys on load are the silent baseline.
(function () {
  "use strict";
  var STORE = "baton-needs-seen";
  var SNOOZE = "baton-needs-snooze";
  var HOUR = 36e5, KEEP = 60 * 24 * HOUR;  // "until something changes" is forgotten after 60 days
  var shell = document.querySelector("[data-needs-you]");
  if (!shell) return;

  // Use server time remaining, even when the phone clock is off.
  var countdownTimer;
  function countdown() {
    clearTimeout(countdownTimer);
    if (document.hidden) return;
    var ticking = false;
    document.querySelectorAll(".attn-wait[data-remaining]").forEach(function (el) {
      if (!el.deadline) el.deadline = Date.now() + Number(el.dataset.remaining) * 1000;
      var seconds = Math.max(0, Math.ceil((el.deadline - Date.now()) / 1000));
      var time = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
      el.textContent = seconds ? fmt(el.dataset.left, time) : el.dataset.expired;
      el.classList.toggle("deadline-soon", seconds <= 90);
      if (seconds) ticking = true;
    });
    if (ticking) countdownTimer = setTimeout(countdown, 1000);
  }
  if (document.getElementById("projects-live")) {
    document.addEventListener("baton:live", countdown);
    document.addEventListener("visibilitychange", countdown);
    countdown();
  }

  function keys() { return (shell.dataset.needsYou || "").split(" ").filter(Boolean); }

  // HX-12: which link a key counts on, and the conversation on screen: what it asks is in
  // front of him, so it neither counts nor pops up until he leaves it.
  function scopeOf(key) { return key.indexOf("chat-") === 0 ? "chat" : "tasks"; }
  var viewing = window.HuoViewing || "";
  function inView(key) { return !!viewing && key.indexOf("chat-" + viewing + ":") === 0; }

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

  // ------------------------------------------------------------------ snooze (GN-155)
  // {key: {until: ms since 1970, 0 = until the key changes, at: when it was put off, how}}
  function readSnooze() {
    try {
      var map = JSON.parse(localStorage.getItem(SNOOZE) || "{}");
      return map && typeof map === "object" && !Array.isArray(map) ? map : {};
    } catch (e) { return {}; }  // no storage or a broken value: nothing put off
  }

  function live(entry, now) {
    if (!entry || typeof entry !== "object") return false;
    var until = Number(entry.until) || 0;
    return until > 0 ? now < until : now - (Number(entry.at) || 0) < KEEP;
  }

  // Drops what has woken up, so the store never grows with old items.
  function writeSnooze(map) {
    var now = Date.now(), kept = {};
    Object.keys(map).forEach(function (k) { if (live(map[k], now)) kept[k] = map[k]; });
    try { localStorage.setItem(SNOOZE, JSON.stringify(kept)); } catch (e) { /* not stored: nothing is put off */ }
  }

  function isSnoozed(key, map) { return !!key && live((map || readSnooze())[key], Date.now()); }

  function at(days, hour) {
    var d = new Date();
    d.setDate(d.getDate() + days);
    d.setHours(hour, 0, 0, 0);
    return d.getTime();
  }

  // "Tonight" is 20:00 today: offered only while that is more than an hour away.
  function untilFor(how) {
    if (how === "hour") return Date.now() + HOUR;
    if (how === "tonight") return at(0, 20);
    if (how === "tomorrow") return at(1, 9);
    return 0;  // "change" and "dismiss": until the key changes
  }

  var menu = document.getElementById("snooze-menu");
  var menuFor = null;      // the button that opened the menu
  var menuAt = null;       // where that button was then
  var menuKey = "";        // the key it puts off (the button may be swapped while the menu is open)
  var expandedAttention = false;
  var openLists = {};      // which "Snoozed (N)" folds are open, by list name (survives live swaps)

  function stateText(entry) {
    var m = menu ? menu.dataset : {};
    if (!entry) return "";
    if (!(Number(entry.until) > 0)) return entry.how === "dismiss" ? m.dismissed || "" : m.untilChange || "";
    var d = new Date(Number(entry.until)), now = new Date();
    var opts = d.toDateString() === now.toDateString() ? { hour: "2-digit", minute: "2-digit" }
      : { weekday: "short", hour: "2-digit", minute: "2-digit" };
    return fmt(m.until, d.toLocaleString([], opts));
  }

  function closeMenu(focusBack) {
    if (!menu || menu.hidden) return;
    menu.hidden = true;
    if (menuFor) {
      menuFor.setAttribute("aria-expanded", "false");
      if (focusBack && document.contains(menuFor)) menuFor.focus();
    }
    menuFor = null;
    menuKey = "";
  }

  function openMenu(button) {
    var item = button.closest("[data-snooze-key]");
    if (!menu || !item) return;
    var failed = button.hasAttribute("data-snooze-failed");
    menu.querySelectorAll("[data-snooze-for]").forEach(function (b) {
      var how = b.dataset.snoozeFor;
      b.hidden = (how === "dismiss" && !failed) || (how === "change" && failed) ||
        (how === "tonight" && at(0, 20) - Date.now() <= HOUR);
    });
    menuFor = button;
    menuKey = item.dataset.snoozeKey;
    button.setAttribute("aria-expanded", "true");
    menu.hidden = false;
    // Fixed under the button (above it when there is no room), kept inside the window.
    var r = button.getBoundingClientRect(), w = menu.offsetWidth, h = menu.offsetHeight;
    menuAt = r;
    var top = r.bottom + 4 + h > window.innerHeight - 8 ? r.top - h - 4 : r.bottom + 4;
    menu.style.top = Math.max(8, top) + "px";
    menu.style.left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + "px";
    var first = menu.querySelector("[data-snooze-for]:not([hidden])");
    if (first) first.focus({ preventScroll: true });
  }

  function snooze(key, how) {
    var map = readSnooze();
    map[key] = { until: untilFor(how), at: Date.now(), how: how };
    writeSnooze(map);
    share([{key: key, action: how, until: map[key].until || 0}]);
  }

  function wake(key) {
    var map = readSnooze();
    delete map[key];
    writeSnooze(map);
    share([{key: key, action: "wake"}]);
  }

  // TL-12: Later and Dismiss say what they did, with Undo: the entry from before comes back.
  function snoozeWithUndo(key, how) {
    var before = readSnooze()[key];
    snooze(key, how);
    paint();
    if (!window.BatonNotify) return;
    var m = menu ? menu.dataset : {};
    var entry = readSnooze()[key];
    var text = how === "dismiss" ? m.dismissed : stateText(entry);
    window.BatonNotify.undo(text || m.later || "", function () {
      if (before && live(before, Date.now())) {
        var map = readSnooze();
        map[key] = before;
        writeSnooze(map);
        share([{key: key, action: before.how || "change", until: Number(before.until) || 0}]);
      } else {
        wake(key);
      }
      paint();
    });
  }

  document.addEventListener("click", function (event) {
    var toggle = event.target.closest("[data-attention-expand]");
    if (!toggle) return;
    expandedAttention = !expandedAttention;
    paint();
  });

  function paintSnooze(map) {
    var m = menu ? menu.dataset : {};
    document.querySelectorAll("[data-snooze-key]").forEach(function (item) {
      var key = item.dataset.snoozeKey, off = isSnoozed(key, map);
      item.classList.toggle("is-snoozed", off);
      var button = item.querySelector("[data-snooze-open]");
      if (!button) return;
      button.hidden = !menu;  // no menu on this page: no "Later"
      var text = off ? m.wake : m.later;
      if (text && button.textContent !== text) button.textContent = text;
      button.title = off ? stateText(map[key]) : "";
      button.setAttribute("aria-haspopup", off ? "false" : "menu");
    });
    document.querySelectorAll("[data-snooze-list]").forEach(function (list) {
      var name = list.dataset.snoozeList;
      var n = list.querySelectorAll(":scope > .is-snoozed").length;
      var fold = list.querySelector(":scope > .snooze-fold");
      if (!n) {
        if (fold) fold.remove();
        list.classList.remove("show-snoozed");
        return;
      }
      if (!fold) {
        fold = document.createElement(list.tagName === "UL" ? "li" : "div");
        fold.className = "snooze-fold";
        var b = document.createElement("button");
        b.type = "button";
        b.className = "snooze-fold-btn";
        b.setAttribute("data-snooze-fold", "");
        fold.appendChild(b);
        list.appendChild(fold);
      }
      var open = !!openLists[name];
      var btn = fold.firstChild;
      var label = fmt(m.folded, n);
      if (btn.textContent !== label) btn.textContent = label;
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      list.classList.toggle("show-snoozed", open);
    });
    document.querySelectorAll("[data-snooze-count]").forEach(function (count) {
      var box = count.closest("section");
      var list = box && box.querySelector("[data-snooze-list]");
      if (!list) return;
      var n = list.querySelectorAll(":scope > :not(.snooze-fold):not(.is-snoozed)").length;
      if (count.textContent !== String(n)) count.textContent = String(n);
      var toggle = box.querySelector("[data-attention-expand]");
      if (!toggle) return;
      var visible = 0;
      list.querySelectorAll(".attn-row").forEach(function (row) {
        var deferred = row.classList.contains("is-snoozed");
        if (!deferred) visible++;
        // Time-limited requests have no snooze key and always stay visible.
        row.hidden = !deferred && !expandedAttention && visible > 8 && row.hasAttribute("data-snooze-key");
      });
      var urgent = list.querySelectorAll(".attn-row:not([data-snooze-key])").length;
      toggle.hidden = n <= Math.max(8, urgent);
      toggle.setAttribute("aria-expanded", String(expandedAttention));
      toggle.textContent = expandedAttention ? toggle.dataset.less : toggle.dataset.more;
    });
    document.querySelectorAll("[data-next-for-you]").forEach(function (nav) {
      var shown = false;
      nav.querySelectorAll("[data-next-key]").forEach(function (link) {
        var show = !shown && !isSnoozed(link.dataset.nextKey, map);
        link.hidden = !show;
        if (show) shown = true;
      });
      nav.hidden = !shown;
    });
  }

  function markSeen(more) {
    writeSeen(readSeen().concat(more));
    share(more.map(key => ({key, action:"seen"})));
    paint();
  }
  // TL-12: "Mark all seen" says so, with Undo: the keys it marked count again.
  // From the bar on Tasks only what that page lists; from Ctrl+K everything.
  function markAllSeen(scope) {
    var before = readSeen();
    var all = keys().filter(function (k) { return !scope || scopeOf(k) === scope; });
    var fresh = all.filter(function (k) { return before.indexOf(k) < 0; });
    markSeen(all);
    if (!fresh.length || !window.BatonNotify) return;
    window.BatonNotify.undo(shell.dataset.needsMarked || "", function () {
      writeSeen(readSeen().filter(function (k) { return fresh.indexOf(k) < 0; }));
      share(fresh.map(function (key) { return {key: key, action: "unseen"}; }));
      paint();
    });
  }
  // TL-08: "Mark all seen" in the Ctrl+K palette (static/workspace-jump.js), on any page.
  window.HuoNeeds = {
    unseen: function () {
      var seen = readSeen(), map = readSnooze();
      return keys().filter(function (k) { return seen.indexOf(k) < 0 && !isSnoozed(k, map) && !inView(k); }).length;
    },
    markAll: function () { markAllSeen(); },
    // HX-127: the inbox says what he read, and takes it back. They end when the server knows.
    see: function (more) { markSeen(more); return sending; },
    unsee: function (more) {
      writeSeen(readSeen().filter(function (k) { return more.indexOf(k) < 0; }));
      share(more.map(function (key) { return { key: key, action: "unseen" }; }));
      paint();
      return sending;
    },
    viewing: function (threadId) { if (viewing !== (threadId || "")) { viewing = threadId || ""; paint(); } }
  };

  function paint() {
    var seen = readSeen(), map = readSnooze();
    var unseen = keys().filter(function (k) { return seen.indexOf(k) < 0 && !isSnoozed(k, map) && !inView(k); });
    var n = unseen.length, on = { chat: 0, tasks: 0 };
    unseen.forEach(function (k) { on[scopeOf(k)]++; });
    document.querySelectorAll("[data-needs-badge]").forEach(function (el) {
      var here = on[el.dataset.needsBadge];
      if (el.textContent !== String(here)) el.textContent = String(here);
      el.title = fmt(shell.dataset.needsFmt, here);
      el.hidden = here === 0;
      el.dataset.counted = "";
    });
    document.querySelectorAll("[data-needs-label]").forEach(function (el) {
      var here = on[el.dataset.needsFor];
      el.setAttribute("aria-label", here ? el.dataset.needsLabel + ", " + fmt(shell.dataset.needsFmt, here) : el.dataset.needsLabel);
    });
    document.querySelectorAll("[data-needs-bar]").forEach(function (bar) {
      bar.hidden = on.tasks === 0;
      var text = bar.querySelector("[data-needs-count]");
      if (text) text.textContent = on.tasks === 1 && text.dataset.one ? text.dataset.one : fmt(text.dataset.fmt, on.tasks);
    });
    document.querySelectorAll("[data-needs-key]").forEach(function (row) {
      var fresh = unseen.indexOf(row.dataset.needsKey) >= 0;
      row.classList.toggle("is-new", fresh);
      var mark = row.querySelector(".needs-new");
      if (mark) mark.hidden = !fresh;
    });
    // The title without our count, read each time: a page may change its own title (TL-12).
    var baseTitle = document.title.replace(/^\(\d+\)\s/, "");
    var wanted = n ? "(" + n + ") " + baseTitle : baseTitle;
    if (document.title !== wanted) document.title = wanted;
    if (window.HuoNotices) window.HuoNotices.badge(n);          // HX-59: the same count on the app's icon
    paintSnooze(map);
  }

  // ------------------------------------------------------------------ everywhere (GN-156)
  var known = {};   // keys already met on this page: only a key outside it can toast
  keys().forEach(function (k) { known[k] = true; });
  var polling = false;

  function announce(items) {
    var seen = readSeen(), map = readSnooze(), fresh = [];
    items.forEach(function (x) {
      if (known[x.key]) return;
      known[x.key] = true;
      if (seen.indexOf(x.key) < 0 && !isSnoozed(x.key, map) && !inView(x.key)) fresh.push(x);
    });
    if (!fresh.length || !window.BatonNotify) return;
    var first = fresh[0];
    var text = fmt(shell.dataset.needsToast, first.title || first.key) + (fresh.length > 1 ? " (+" + (fresh.length - 1) + ")" : "");
    if (window.HuoNotices) window.HuoNotices.ring("asks");
    window.BatonNotify.toast(text, { kind: "info", action: {
      label: shell.dataset.needsOpen || "Open", onClick: function () { window.location.href = first.href; } } });
  }

  // HX-127: something new in the inbox. The page comes with it; from then on it is kept here.
  function dot(n) {
    document.querySelectorAll("[data-inbox-dot]").forEach(function (el) {
      el.hidden = !n;
      var link = el.closest("a");
      if (link) link.setAttribute("aria-label", n ? fmt(el.dataset.fmt, n) : el.dataset.label);
    });
    document.dispatchEvent(new CustomEvent("huo:inbox", { detail: n }));
  }

  function poll() {
    if (polling || document.hidden) return;
    polling = true;
    fetch("/api/needs", { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || !Array.isArray(data.keys)) return;
        shell.dataset.needsYou = data.keys.join(" ");
        dot(Number(data.inbox) || 0);
        writeSeen(readSeen());
        announce(Array.isArray(data.items) ? data.items : []);
        paint();
      })
      .catch(function () { /* offline or a slow link: the next poll tries again (GN-151 shows the state) */ })
      .then(function () { polling = false; });
  }
  var streaming = false, lastPoll = 0, soon = 0;
  document.addEventListener("huo:change", function (event) {
    streaming = event.detail !== "down";
    if (["tasks", "approvals", "ready"].indexOf(event.detail) >= 0) {
      lastPoll = Date.now();
      poll();
    } else if (["chats", "marks"].indexOf(event.detail) >= 0 && !soon) {
      soon = setTimeout(function () { soon = 0; lastPoll = Date.now(); poll(); }, 700);      // the dot of the inbox
    }
  });
  setInterval(function () {
    if (!streaming || Date.now() - lastPoll >= 240000) { lastPoll = Date.now(); poll(); }
  }, 30000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });

  // A task page that waits on the owner: seen by opening it.
  var sending = Promise.resolve(), sent = 0;
  // HX-127: what he saw or put off is one state for all his devices (baton/marks.py). What is kept here is what the
  // page paints before the server answers, and what holds when it does not.
  function sayNot(error) { console.warn("Seen and put off on this device only:", error && error.message); }
  // One after the other, and before anything else: he may be on his way to another page.
  function share(changes) {
    if (!changes.length) return;
    sent += 1;
    sending = sending.then(async () => {
      for (let i=0; i<changes.length; i+=100) {
        const r = await fetch("/api/workspace/marks", {method:"POST",
          headers:{"Content-Type":"application/json","X-CSRF-Token":document.querySelector("meta[name=huo-csrf]").content},
          body:JSON.stringify(changes.slice(i,i+100)),keepalive:true});
        if (!r.ok) throw new Error("HTTP " + r.status);
      }
    }).catch(sayNot);
  }
  function pullMarks() {
    if (document.hidden) return;
    const before = sent;
    sending.then(async () => {
      const response = await fetch("/api/workspace/marks",{cache:"no-store"});
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json(), map = readSnooze();
      if (before !== sent) return pullMarks();        // he said something meanwhile: this answer does not know it
      const names = new Set([...keys(), ...Object.keys(map),
        ...Array.from(document.querySelectorAll("[data-snooze-key]"), x => x.dataset.snoozeKey)]);
      let seen = readSeen();
      for (const key of names) {
        const entry = Object.hasOwn(data, key) && data[key];
        if (!entry) continue;
        if (entry.seen === 1) seen.push(key);
        if (entry.seen === 0) seen = seen.filter(k => k !== key);
        if (!entry.how) delete map[key];
        else map[key] = {until:entry.until_ms,at:entry.changed_ms,how:entry.how};
      }
      writeSeen(seen);
      writeSnooze(map);
      paint();
    }).catch(sayNot);
  }
  // What this device kept for itself until now goes too, once.
  (function () {
    try {
      if (localStorage.getItem("huo-marks-sent")) return;
      localStorage.setItem("huo-marks-sent", "1");
    } catch { return; }  // private mode: it has nothing kept
    const local = readSeen().map(key => ({key,action:"seen"}));
    for (const [key,entry] of Object.entries(readSnooze())) {
      if (live(entry,Date.now())) local.push({key,action:entry.how || "change",until:Number(entry.until) || 0});
    }
    share(local);
  })();
  document.addEventListener("visibilitychange",pullMarks);
  document.addEventListener("huo:change",e => { if (["ready","marks"].includes(e.detail)) pullMarks(); });
  document.addEventListener("baton:live",pullMarks);
  setInterval(function () { if (!streaming) pullMarks(); }, 60000);
  pullMarks();
  var opened = Array.prototype.map.call(document.querySelectorAll("[data-needs-seen]"),
    function (el) { return el.dataset.needsSeen; });
  opened = opened.filter(function (k) { return readSeen().indexOf(k) < 0; });
  if (opened.length) markSeen(opened); else if (readSeen().length) writeSeen(readSeen());

  // Delegated on document: the bar and the rows are replaced by live updates (static/live.js).
  document.addEventListener("click", function (event) {
    var target = event.target instanceof Element ? event.target : null;
    if (!target) return;
    // GN-155: the "Later" menu, its choices, "Bring back" and the "Snoozed (N)" folds.
    var choice = target.closest("[data-snooze-for]");
    if (choice && menuKey) {
      var putOff = menuKey;
      closeMenu(false);
      snoozeWithUndo(putOff, choice.dataset.snoozeFor);
      return;
    }
    var later = target.closest("[data-snooze-open]");
    if (later) {
      var item = later.closest("[data-snooze-key]");
      var wasFor = menuFor;
      closeMenu(false);
      if (item && isSnoozed(item.dataset.snoozeKey)) { wake(item.dataset.snoozeKey); paint(); }
      else if (wasFor !== later) openMenu(later);
      return;
    }
    if (menu && !menu.hidden && !target.closest("#snooze-menu")) closeMenu(false);
    var fold = target.closest("[data-snooze-fold]");
    if (fold) {
      var list = fold.closest("[data-snooze-list]");
      if (list) openLists[list.dataset.snoozeList] = !openLists[list.dataset.snoozeList];
      paint();
      return;
    }
    if (target.closest("[data-needs-mark-all]")) { markAllSeen("tasks"); return; }
    var link = target.closest("a[href]");
    var row = link && link.closest("[data-needs-key]");
    if (row) markSeen([row.dataset.needsKey]);
  });
  // The /tasks list was updated in place: its fresh keys replace the page's.
  document.addEventListener("baton:live", function () {
    var fresh = document.querySelector("[data-needs-you-live]");
    if (fresh) {
      shell.dataset.needsYou = fresh.getAttribute("data-needs-you-live") || "";
      keys().forEach(function (k) { known[k] = true; });   // the list showed them: no toast
    }
    paint();
  });
  // Another tab marked something seen or put something off.
  window.addEventListener("storage", function (event) { if (event.key === STORE || event.key === SNOOZE) paint(); });
  // The menu: Escape closes it, arrows move between its choices; it closes when the page scrolls.
  document.addEventListener("keydown", function (event) {
    if (!menu || menu.hidden) return;
    if (event.key === "Escape") { closeMenu(true); return; }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    var items = Array.prototype.filter.call(menu.querySelectorAll("[data-snooze-for]"), function (b) { return !b.hidden; });
    var i = items.indexOf(document.activeElement);
    var next = items[(i + (event.key === "ArrowDown" ? 1 : items.length - 1)) % items.length];
    if (next) { next.focus(); event.preventDefault(); }
  });
  // Only when the button moved under the menu: a scroll from before the tap can arrive after
  // the menu opened and closed it at once (from Codex's #343).
  window.addEventListener("scroll", function () {
    if (!menuFor || !menuAt) return;
    var now = menuFor.getBoundingClientRect();
    if (now.top !== menuAt.top || now.left !== menuAt.left) closeMenu(false);
  }, true);
  window.addEventListener("resize", function () { closeMenu(false); });
  // A snooze that runs out while the page is open: the item comes back within a minute.
  setInterval(paint, 60000);
  paint();
})();
