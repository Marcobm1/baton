/*! Project grouping adapted from T3 Code (pingdotgg/t3code, b379a187).
MIT License

Copyright (c) 2026 T3 Tools Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
// The list of conversations, on the chat and on every other page (HX-126). It was part of chat-common.js.
//   HuoThreads.start(opts) -> {refresh, setActive, setState, closeDrawer}
//   HuoThreads.{remove, rename, undoBar, askWorkers, nameAgain, soonItems, repeatOf}: what the header of a chat shares with it
(function () {
  // The words: those of the chat, or on another page only those of the list.
  var STR = null;
  function words() {
    if (STR === null) {
      try { STR = JSON.parse((document.getElementById("list-strings") || document.getElementById("chat-strings")).textContent) || {}; } catch (e) { STR = {}; } // silent: English words
    }
    return STR;
  }
  function str(key, fallback) { return words()[key] || fallback; }
  function token() { var meta = document.querySelector('meta[name="huo-csrf"]'); return meta ? meta.content : ""; }
  function icon(name) { return window.HuoIcon ? window.HuoIcon.el(name) : document.createTextNode(""); }

  // ---- Delete with Undo and rename in place (GN-115) ------------------------------------------
  // Deleting hides the conversation and waits five seconds before the DELETE is sent, so a slip
  // costs one tap on "Undo" instead of a confirm() box on every delete. Leaving the page
  // sends it at once (keepalive), so the wait never turns a delete into a "maybe".
  var UNDO_MS = 5000;
  var hiddenThreads = {};     // id -> true while its delete waits; the sidebar leaves it out
  var pendingDelete = null;
  function threadsChanged() { document.dispatchEvent(new CustomEvent("baton-threads-changed")); }
  function sendDelete(id, csrf, leaving, workers) {
    return fetch("/api/chat-threads/" + encodeURIComponent(id) + (workers ? "?workers=1" : ""), {
      method: "DELETE", headers: { "X-Baton-CSRF": csrf }, keepalive: !!leaving
    });
  }

  // Some browsers drop what a closing page sends (Safari and Firefox with a service worker), and
  // the chat he deleted came back. So a delete in its five seconds is also noted on this device,
  // and the next chat page finishes it. A tab that still offers Undo is waited for.
  var LEFT_KEY = "huo-chat-delete";
  function noteDelete(id, workers) {
    try {
      if (id) localStorage.setItem(LEFT_KEY, JSON.stringify({ id: id, workers: !!workers, at: Date.now() }));
      else localStorage.removeItem(LEFT_KEY);
    } catch (e) { /* silent: private mode; the delete goes out as the page closes, as before */ }
  }
  function notedDelete() {
    try { return JSON.parse(localStorage.getItem(LEFT_KEY) || "null"); } catch (e) { return null; }
  }
  function finishNotedDelete(csrf) {
    var left = notedDelete();
    if (!left || !left.id) return;
    hiddenThreads[left.id] = true;
    setTimeout(function () {
      var now = notedDelete();
      if (!now || now.id !== left.id) { delete hiddenThreads[left.id]; threadsChanged(); return; }   // undone or done there
      sendDelete(left.id, csrf, false, left.workers).catch(function () { return null; }).then(function () {
        noteDelete("");
        delete hiddenThreads[left.id];
        threadsChanged();
      });
    }, Math.max(0, Math.min(UNDO_MS, left.at + UNDO_MS - Date.now())) + 1000);
  }

  // AO-08: before Stop or Delete, a conversation with unfinished workers offers
  // "Also cancel N workers" (off by default: a worker's work goes on unless he ticks it).
  // Resolves {go, workers}; with no unfinished worker it resolves at once, asking nothing.
  function openWorkers(threadId) {
    if (!threadId) return Promise.resolve(0);
    return fetch("/api/chat-threads/" + encodeURIComponent(threadId) + "/workers", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : { workers: [] }; })
      .then(function (j) { return (j.workers || []).filter(function (w) { return !w.finished; }).length; })
      .catch(function () { return 0; });
  }
  function askCancelWorkers(threadId, title, okLabel, opener) {
    return openWorkers(threadId).then(function (n) {
      if (!n) return { go: true, workers: false };
      return new Promise(function (resolve) {
        var dialog = document.createElement("dialog");
        dialog.className = "worker-dialog wreq-cancel";
        var box = document.createElement("form");
        box.method = "dialog";
        var h = document.createElement("h3");
        h.textContent = title;
        var label = document.createElement("label");
        label.className = "worker-check";
        var check = document.createElement("input");
        check.type = "checkbox";
        label.appendChild(check);
        label.appendChild(document.createTextNode(" " + (n === 1 ? str("wreq_also_cancel_one", "Also cancel 1 worker")
          : str("wreq_also_cancel", "Also cancel %s workers").replace("%s", n))));
        var row = document.createElement("div");
        row.className = "worker-dialog-actions";
        var no = document.createElement("button");
        no.type = "button";
        no.className = "btn ghost";
        no.textContent = str("wreq_cancel", "Cancel");
        var ok = document.createElement("button");
        ok.type = "submit";
        ok.className = "btn";
        ok.textContent = okLabel;
        row.appendChild(no);
        row.appendChild(ok);
        box.appendChild(h);
        box.appendChild(label);
        box.appendChild(row);
        dialog.appendChild(box);
        var answer = { go: false, workers: false };
        no.addEventListener("click", function () { dialog.close(); });
        box.addEventListener("submit", function () { answer = { go: true, workers: check.checked }; });
        dialog.addEventListener("close", function () {
          dialog.remove();
          if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus();
          resolve(answer);
        });
        document.body.appendChild(dialog);
        dialog.showModal();
        ok.focus();
      });
    });
  }
  // The one toast (static/notify.js, GN-146): an error is red with role=alert.
  // HX-58: Ctrl+Z takes back the last thing put away, while its Undo is there and he is not writing.
  var lastUndo = null;
  document.addEventListener("keydown", function (ev) {
    if (!lastUndo || !window.HuoKey.is(ev, "undo")) return;
    var box = ev.target.closest && ev.target.closest("input, textarea, [contenteditable]");
    if ((box && box.value !== "") || Date.now() > lastUndo.until) return;
    ev.preventDefault();
    var one = lastUndo;
    lastUndo = null;
    if (one.ui && one.ui.close) one.ui.close();
    one.run();
  });
  function showUndoBar(message, undoLabel, isError, onUndo) {
    var ui = undoBar(message, undoLabel, isError, onUndo);
    lastUndo = undoLabel && onUndo ? { run: onUndo, ui: ui, until: Date.now() + UNDO_MS + 500 } : lastUndo;
    return ui;
  }
  function undoBar(message, undoLabel, isError, onUndo) {
    return window.BatonNotify.toast(message, {
      kind: isError ? "bad" : "info",
      ms: isError ? 0 : UNDO_MS + 500,
      action: undoLabel ? { label: undoLabel, onClick: onUndo } : null
    });
  }
  // o: { id, csrf, labels, onHide(), onUndo(), onDeleted() }
  // AO-08: a conversation with unfinished workers asks first whether they go too.
  function deleteWithUndo(o) {
    askCancelWorkers(o.id, str("wreq_delete_title", "Delete this conversation?"), str("wreq_delete", "Delete"),
                     document.activeElement).then(function (a) {
      if (a.go) deleteNow(o, a.workers);
    });
  }
  function deleteNow(o, workers) {
    if (pendingDelete) pendingDelete.commit(false);   // one at a time: the earlier one is final now
    var labels = o.labels || {};
    var done = false, timer = null;
    var entry = null;
    var ui = showUndoBar(labels.deleted || "Conversation deleted.", labels.undo || "Undo", false, function () {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (pendingDelete === entry) pendingDelete = null;
      noteDelete("");
      delete hiddenThreads[o.id];
      if (o.onUndo) o.onUndo();
      threadsChanged();
    });
    entry = {
      commit: function (leaving) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (pendingDelete === entry) pendingDelete = null;
        if (!leaving) ui.close();
        sendDelete(o.id, o.csrf, leaving, workers).then(function (r) {
          noteDelete("");
          if (!r.ok) throw new Error("status " + r.status);
          delete hiddenThreads[o.id];
          if (o.onDeleted) o.onDeleted();
          threadsChanged();
        }).catch(function () {
          delete hiddenThreads[o.id];
          threadsChanged();
          if (!leaving) showUndoBar(labels.deleteFailed || "Could not delete the conversation.", "", true);
        });
      }
    };
    pendingDelete = entry;
    noteDelete(o.id, workers);
    hiddenThreads[o.id] = true;
    timer = setTimeout(function () { entry.commit(false); }, UNDO_MS);
    if (o.onHide) o.onHide();
    threadsChanged();
  }
  window.addEventListener("pagehide", function () { if (pendingDelete) pendingDelete.commit(true); });

  // The name becomes a text field where it stands. Enter or leaving the field saves, Esc cancels.
  // o: { label, onSave(name), onClose() }
  function renameInPlace(host, current, o) {
    var input = document.createElement("input");
    input.type = "text";
    input.className = "rename-input";
    input.value = current || "";
    input.maxLength = 120;
    input.setAttribute("aria-label", o.label || "Rename");
    input.setAttribute("enterkeyhint", "done");
    var finished = false;
    function finish(save) {
      if (finished) return;
      finished = true;
      var next = input.value.trim();
      input.remove();
      host.hidden = false;
      if (save && next && next !== String(current || "").trim()) o.onSave(next);
      if (o.onClose) o.onClose();
    }
    input.addEventListener("keydown", function (ev) {
      if (ev.isComposing) return;
      if (ev.key === "Enter") { ev.preventDefault(); finish(true); }
      else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); finish(false); }
    });
    input.addEventListener("blur", function () { finish(true); });
    input.addEventListener("click", function (ev) { ev.stopPropagation(); });
    host.hidden = true;
    host.parentNode.insertBefore(input, host);
    input.focus();
    input.select();
    return input;
  }

  // The words of the list, for whoever starts it.
  function listLabels(T) {
    return {
      empty: T.history_empty,
      emptyHint: T.history_empty_hint,
      searchEmpty: T.search_empty,
      clearSearch: T.clear_search,
      untitled: T.untitled,
      rename: T.rename,
      del: T.del,
      deleted: T.deleted,
      undo: T.undo,
      deleteFailed: T.delete_failed,
      renameFailed: T.rename_failed,
      renameLabel: T.rename_label,
      groupToday: T.group_today, groupYesterday: T.group_yesterday, groupEarlier: T.group_earlier,
      stateRunning: T.state_running, stateApproval: T.state_approval, stateFailed: T.state_failed, stateQuestion: T.state_question, stateLimit: T.state_limit, stateUnread: T.state_unread, stateWaiting: T.state_waiting, wordBack: T.word_back, markUnread: T.mark_unread,
      timeNow: T.time_now, timeMin: T.time_min, timeHour: T.time_hour, timeDay: T.time_day
    };
  }

  // Sidebar thread history controller shared by local and agents chat.
  function start(opts) {
    var shell = document.querySelector(".shell"), page = document.documentElement;
    var listEl = document.querySelector("[data-thread-list]");
    var searchEl = document.querySelector("[data-thread-search]");
    var backdrop = document.querySelector("[data-sidebar-backdrop]");
    var sidebarEl = document.querySelector(".chat-sidebar");
    var toggleBtns = Array.from(document.querySelectorAll("[data-sidebar-toggle]"));
    var newBtn = document.querySelector("[data-sidebar-new]");
    if (!shell || !listEl) return { refresh: function () {}, setActive: function () {}, closeDrawer: function () {} };

    var csrf = opts.csrf || "";
    finishNotedDelete(csrf);
    var currentAgent = opts.agent || "local";
    var labels = opts.labels || {}, T = opts.T || {};
    var activeId = opts.activeId || "";
    // HX-12: what this conversation asks is on screen, so "Needs you" leaves it out.
    // needs-you.js loads later: it reads the variable the first time.
    function tellViewing() {
      window.HuoViewing = activeId;
      if (window.HuoNeeds) window.HuoNeeds.viewing(activeId);
    }
    tellViewing();
    var timer = null;
    var first = opts.initial || {};
    if (opts.T) STR = opts.T;
    window.HuoProjects.take(first.projects);              // HX-68: before the first row is drawn
    var lastThreads = [], away = first.snoozed || [], pinnedProjects = first.pinned_projects || [];
    var opener = null;

    // Where there is room the list is a column, there or folded on every page (HX-126: base.html says so before the
    // first paint). On a phone it is a drawer over the page, and only that owns a Back entry.
    var wide = window.matchMedia("(min-width: 960px)");
    function syncHistory() {
      var visible = wide.matches ? page.dataset.list !== "folded" : shell.classList.contains("sidebar-open");
      if (sidebarEl) sidebarEl.inert = !visible;    // The drawer remains visible during its closing animation.
      toggleBtns.forEach(function (b) { b.setAttribute("aria-expanded", String(visible)); });
    }

    // GN-152: Android Back closes the drawer (static/back.js).
    var backSync = window.BatonBack ? window.BatonBack.follow(function () { setOpen(false, true); }) : function () {};
    wide.addEventListener("change", function () { setOpen(false, false); });
    syncHistory();
    function setOpen(on, restoreFocus) {
      var open = !!on;
      shell.classList.toggle("sidebar-open", open);
      backSync(open);
      syncHistory();
      if (open) {
        if (sidebarEl) void sidebarEl.offsetWidth;
        var first = newBtn || searchEl || (sidebarEl && sidebarEl.querySelector("a[href], button:not(:disabled), input"));
        if (first && typeof first.focus === "function") first.focus();
      } else if (restoreFocus) {
        var back = opener && opener.isConnected ? opener : toggleBtns[0];
        opener = null;
        if (back && typeof back.focus === "function") back.focus();
      } else {
        opener = null;
      }
    }
    toggleBtns.forEach(function (b) {
      b.addEventListener("click", function () {
        if (wide.matches) {
          if (page.dataset.list === "folded") delete page.dataset.list; else page.dataset.list = "folded";
          try { localStorage.setItem("huo-list", page.dataset.list || ""); } catch (e) { /* silent: this page only */ }
          syncHistory();
          return;
        }
        var opening = !shell.classList.contains("sidebar-open");
        if (opening) opener = b;
        setOpen(opening, !opening);
      });
    });
    if (backdrop) backdrop.addEventListener("click", function () { setOpen(false, false); });
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape" || ev.defaultPrevented || !shell.classList.contains("sidebar-open")) return;
      if (document.querySelector("#space-picker:popover-open, #up-card:popover-open")) return;      // Escape closes that one first
      if (document.querySelector("[data-cc-popover]:not([hidden]), [data-chat-menu][open], dialog[open]")) return;
      ev.preventDefault();
      setOpen(false, true);
    });
    if (newBtn && opts.onNew) {
      newBtn.addEventListener("click", function () {
        setOpen(false);
        if (activeId) L.step();
        L.stay();
        opts.onNew();
      });
    }

    // HX-39: a copy of a repository (`owner/repo@id`) belongs to its project.
    function projectKey(th) { return String(th.folder_key || "").replace(/@[0-9a-f]{8}$/, ""); }

    function folderOption(key) {
      var folder = document.querySelector("[data-oc-folder]");
      return folder && Array.from(folder.options).find(function (o) { return o.value === key; });
    }
    function projectName(th) {
      var full = th.folder_label || shortAgent(th.agent), own = window.HuoProjects.of(th.folder_key).name;
      return own || (projectKey(th) !== (th.folder_key || "") ? projectKey(th) : full).split("/").pop();
    }

    // Date and compact share nodes. Let the title use the whole row in the date view.
    function dressRow(th, link, top, title, meta, inProject, option) {
      var where = document.createElement("span"), project = document.createElement("span");
      var full = th.folder_label || shortAgent(th.agent), copy = projectKey(th) !== (th.folder_key || "");
      var name = projectName(th);
      where.className = "thread-where";
      project.className = "thread-project";
      project.textContent = name;
      project.title = full;
      where.append(window.HuoProjects.mark(name, th.folder_key), project);
      Array.from(top.children).forEach(function (el) { if (el !== title) where.appendChild(el); });
      var left = document.createElement("span");
      left.className = "thread-branch";
      var tag = th.archived && !showArchived() ? (T.archived_tag || "Archived") : "";
      if (option && option.dataset.branch && !tag) left.append(icon(copy ? "foldergit" : "branch"), option.dataset.branch);
      else left.textContent = tag;
      var logo = agentLogo(th.agent);
      logo.title = shortAgent(th.agent) + (th.model ? " · " + th.model : "");
      logo.setAttribute("role", "img");
      logo.setAttribute("aria-label", logo.title);
      var pull = pullMark(th);
      if (inProject) {                  // under its project's name: one line, as the project is said above
        var row = document.createElement("span"), at = where.querySelector(".thread-time");
        row.className = "thread-line";
        title.title = title.textContent;
        row.append.apply(row, Array.from(where.querySelectorAll(".thread-dot, .thread-pin")).concat([title, pull, at, logo].filter(Boolean)));
        if (left.textContent && copy) { left.replaceChildren(icon("foldergit")); left.title = option.dataset.branch; row.insertBefore(left, at); }
        link.append(row);
      } else {
        var line = document.createElement("span");
        line.className = "thread-line";
        link.classList.add("thread-rich");
        // The folder picker can supply a real branch. On other pages use the model already on the row.
        if (!left.textContent) {
          left.append(icon("bot"), th.model || shortAgent(th.agent));
        } else if (tag) {
          left.prepend(icon("archive"));
        }
        left.title = left.textContent;
        meta.append(left);
        line.append.apply(line, [title, meta, pull, logo].filter(Boolean));
        for (const pin of where.querySelectorAll(".thread-pin")) where.insertBefore(pin, project);
        link.append(line, where);
      }
    }
    function agentLogo(agent) {
      var logo = document.createElement("span");
      logo.className = "agent-logo";
      logo.dataset.agent = agent;
      return logo;
    }
    // HX-95: its pull request, in the colour of how it stands. The row opens the conversation; the panel, the request.
    function pullMark(th) {
      if (!th.pull) return null;
      var mark = document.createElement("span"), kind = th.pull.state, words = { open: T.pull_open, draft: T.pull_draft, merged: T.pull_merged, closed: T.pull_closed };
      mark.className = "thread-pull";
      mark.dataset.how = kind;
      mark.title = th.pull.repo + "#" + th.pull.number + (words[kind] ? " · " + words[kind] : "");
      mark.setAttribute("role", "img");
      mark.setAttribute("aria-label", mark.title);
      mark.append(icon(kind === "open" ? "pr" : "pr-" + kind), String(th.pull.number));
      return mark;
    }

    function shortAgent(ag) {
      return { local: "Local", opencode: "OC", gemini: "Gemini", "claude-code": "Claude", codex: "Codex" }[ag] || ag;
    }

    // ---- Time and state in the list (GN-114) ----
    // "now", "5m", "3h", "2d" from the thread's last activity (seconds since the epoch).
    function relTime(ts) {
      var secs = Math.max(0, Date.now() / 1000 - Number(ts || 0));
      if (secs < 60) return labels.timeNow || "now";
      var key = "timeDay", n = Math.floor(secs / 86400);
      if (secs < 3600) { key = "timeMin"; n = Math.floor(secs / 60); }
      else if (secs < 86400) { key = "timeHour"; n = Math.floor(secs / 3600); }
      return (labels[key] || "{n}").replace("{n}", String(n));
    }
    // HX-95: how long it has been working, counted here second by second: "43s", "4m", "1h 5m".
    function spent(since) {
      var secs = Math.max(0, Math.floor(Date.now() / 1000 - since));
      return secs < 60 ? secs + "s" : secs < 3600 ? Math.floor(secs / 60) + "m" : Math.floor(secs / 3600) + "h " + Math.floor(secs % 3600 / 60) + "m";
    }
    var clocks = [], clockTimer = 0;
    function tick() {
      // The phone drawer should already show the current second when it opens.
      if (!document.hidden) clocks.forEach(function (el) {
        var text = spent(Number(el.dataset.since));
        if (el.textContent !== text) el.textContent = text;
      });
    }
    // A passing minute changes the clock, not the row, its focus or the open preview.
    var relativeTimes = [];
    function updateTimes() {
      relativeTimes.forEach(function (one) {
        var text = relTime(one.at);
        if (one.el.textContent !== text) one.el.textContent = text;
      });
    }
    // Local midnights can be 23 or 25 hours apart.
    function dayGroup(ts) {
      var at = Number(ts || 0) * 1000, start = new Date();
      if (at >= start.setHours(0, 0, 0, 0)) return "today";
      if (at >= start.setDate(start.getDate() - 1)) return "yesterday";
      return "earlier";
    }
    var GROUP_LABEL = { today: ["groupToday", "Today"], yesterday: ["groupYesterday", "Yesterday"], earlier: ["groupEarlier", "Earlier"] };
    // HX-14: a state is read, not guessed from a dot. It takes the place of the time.
    var WORD = { running: "word_running", waiting: "word_waiting", approval: "word_approval", failed: "word_failed", question: "word_question", limit: "word_limit", unread: "word_done", back: "word_back", draft: "word_draft" };
    var STATE_LABEL = { running: ["stateRunning", "Running"], approval: ["stateApproval", "Waiting for your approval"],
                        question: ["stateQuestion", "It asks you something"], limit: ["stateLimit", "Stopped at the usage limit"],
                        failed: ["stateFailed", "Failed"], unread: ["stateUnread", "New reply"],
                        waiting: ["stateWaiting", "Waiting for something it started"], back: ["wordBack", "Back"] };
    // HX-104: each state has its drawing, so it is told apart without reading or by who does not see its colour.
    var STATE_ICON = { running: "circle-dashed", waiting: "circle-dot-dashed", approval: "shield-alert", question: "circle-help", limit: "circle-alert", failed: "circle-alert", unread: "circle-check", back: "clock" };
    function stateMark(state, waits) {
      var mark = document.createElement("span");
      mark.className = "thread-dot";
      mark.dataset.state = state;
      mark.setAttribute("role", "img");
      mark.title = state === "waiting" && waits && T["waits_" + waits] || labels[STATE_LABEL[state][0]] || STATE_LABEL[state][1];
      mark.setAttribute("aria-label", mark.title);
      mark.append(icon(STATE_ICON[state]));
      return mark;
    }
    // "New reply" (GN-157). When he last saw each one is one state for all his devices (HX-127, baton/marks.py): the list
    // brings it as `seen`, in seconds, or -1 when he marked it unread by hand. `mine`: what this page has just said and
    // an answer that was on its way may not know yet.
    var mine = {};
    // What this device knew by itself until then: said once, of what has not changed since.
    function sayOld() {
      var old = null;
      try { old = JSON.parse(localStorage.getItem("baton-chat-seen")); localStorage.removeItem("baton-chat-seen"); localStorage.removeItem("baton-chat-seen-base"); } catch (e) { /* silent: they are only old */ }
      if (old) sayWasSeen(all().filter(function (th) { return old[th.id] >= Math.max(Number(th.answered_at) || 0, Number(th.updated_at) || 0) && (isUnread(th) || th.failed || th.limited); }).map(function (th) { return th.id; }).slice(0, 100), true);
    }
    function seenAt(th) { return th.id in mine ? mine[th.id] : Number(th.seen) || 0; }
    function isUnread(th) { var at = seenAt(th); return at === -1 || Number(th.answered_at || 0) > at; }
    function sayWasSeen(ids, seen) {
      if (!ids.length) return;
      ids.forEach(function (id) {
        var th = all().find(function (one) { return one.id === id; }) || {};
        mine[id] = seen ? Math.max(Date.now() / 1000, Number(th.answered_at) || 0, Number(th.updated_at) || 0) : -1;       // whatever the clock of a phone says
      });
      fetch("/api/workspace/marks", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(ids.map(function (id) { return { key: "chat:" + id, action: seen ? "seen" : "unseen" }; })) })
        .then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          setTimeout(function () {
            ids.forEach(function (id) { all().forEach(function (th) { if (th.id === id && id in mine) th.seen = mine[id]; }); delete mine[id]; });
          }, 1500);
        })
        .catch(function (error) { console.warn("Seen on this page only:", error && error.message); });
    }
    // A window left open on a conversation has not read what comes to it: he has, if he was at it a moment ago.
    var AWAY = 3 * 60000, lastHere = Date.now();
    function here() { return !document.hidden && Date.now() - lastHere < AWAY; }
    ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"].forEach(function (name) {
      window.addEventListener(name, function () {
        var back = Date.now() - lastHere >= AWAY;
        lastHere = Date.now();
        if (back && !still()) render(lastThreads);
      }, { passive: true, capture: true });
    });
    function markSeen(th, force) {
      if (!force && (seenAt(th) === -1 || !here())) return;
      var failed = (th.state === "failed" || th.state === "limit") && th.updated_at > seenAt(th);
      if (isUnread(th) || failed) sayWasSeen([th.id], true);
    }
    var localState = {};      // id -> state the page itself knows (a local model's turn runs in the page)
    // A failure he has opened since is no longer news (HX-14); the chat itself still shows it.
    function stateOf(th) {
      var state = localState[th.id] || th.state || "";
      if ((state === "failed" || state === "limit") && seenAt(th) >= th.updated_at) state = "";
      return state || (th.waits ? "waiting" : "");
    }
    // HX-58: what he left written in it, in this browser.
    function hasDraft(th) {
      if (th.id === activeId || !window.BatonDrafts || !window.BatonDrafts.has) return false;
      return window.BatonDrafts.has("chat:" + th.agent + ":" + th.id);
    }

    var grouping = document.querySelector("[data-history-view]");
    var viewKey = "huo-history-view";
    var folded = new Set(), expanded = new Set(), earlierFolded = true;
    try { earlierFolded = localStorage.getItem("huo-earlier-folded") !== "0"; } catch (e) { /* silent: folded */ }
    if (grouping) {
      try {
        var savedView = localStorage.getItem(viewKey);
        if (savedView === "project" || savedView === "compact") grouping.value = savedView;
      } catch (e) { /* silent: no storage, use the chronological view */ }
      var label = document.querySelector("[data-history-label]");
      function viewLabel() {
        listEl.classList.toggle("is-compact", grouping.value === "compact");
        if (!label) return;
        label.textContent = grouping.selectedOptions[0].text;
        grouping.parentElement.title = grouping.getAttribute("aria-label") + " · " + label.textContent;
      }
      viewLabel();
      var previousLayout = layout();
      grouping.addEventListener("change", function () {
        viewLabel();
        // The archived ones are a place to visit, not a view to come back to (HX-10).
        if (!showArchived()) {
          try { localStorage.setItem(viewKey, grouping.value); }
          catch (e) { /* silent: keep this choice for the current page */ }
        }
        // The date and compact views share rows and data. A CSS change is sufficient.
        if (previousLayout === layout()) return;
        previousLayout = layout();
        shown = PAGE;
        refresh();
      });
    }
    function layout() { return grouping && grouping.value === "compact" ? "date" : grouping && grouping.value; }
    function showArchived() { return !!grouping && grouping.value === "archived"; }
    var awayOpen = false;                       // HX-58: the ones he put off
    var PAGE = 60, shown = PAGE, total = Number(first.total) || 0;

    // Pin or archive; the row moves at once when the server has saved it.
    function place(th, change, quiet) {
      return fetch("/api/chat-threads/" + encodeURIComponent(th.id), {
        method: "PATCH", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
        body: JSON.stringify(change)
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "");
          return quiet ? null : refresh();
        });
      }).then(function () { return true; }, function (e) {
        showUndoBar((e && e.message) || T.place_failed || "Could not save the change.", "", true);
        return false;
      });
    }
    function archive(th) {
      place(th, { archived: true }).then(function (ok) {
        if (ok) showUndoBar(T.archived_done || "Conversation archived.", labels.undo || "Undo", false, function () {
          place(th, { archived: false, pinned: !!th.pinned });
        });
      });
    }

    // ---- Put off (HX-58): it leaves the list and comes back by itself, on every device ----
    function when(at) {
      return new Date(at * 1000).toLocaleString(T.lang || undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    }
    function snooze(list, at) {
      var until = at ? Math.round(at.getTime() / 1000) : 32503680000;          // null: until he brings it back (HX-91)
      Promise.all(list.map(function (th) { return place(th, { snoozed_until: until }, true); })).then(function (done) {
        refresh();
        if (done.every(Boolean)) showUndoBar(at ? (T.sn_done || "Put off until {when}").replace("{when}", when(until)) : T.ls.forever_done, labels.undo || "Undo", false, function () {
          Promise.all(list.map(function (th) { return place(th, { snoozed_until: 0 }, true); })).then(function () { refresh(); });
        });
      });
    }
    function snoozeItems(list) {
      return soonItems(T, { title: T.sn_title || "Put off until…", ok: T.sn_ok || "Put off", cancel: T.sn_cancel || "Cancel", forever: T.ls.forever }, function (at) { snooze(list, at); });
    }

    // ---- Several at once (HX-58): Shift+click, or "Select" in a row's menu ----
    var picked = new Set(), pickedFrom = "", bulk = null;
    function rowsShown() { return Array.from(listEl.querySelectorAll(".thread-item:not([hidden])")); }
    function pick(id, range) {
      if (range && pickedFrom) {
        var ids = rowsShown().map(function (el) { return el.dataset.threadId; }), a = ids.indexOf(pickedFrom), b = ids.indexOf(id);
        if (a >= 0 && b >= 0) ids.slice(Math.min(a, b), Math.max(a, b) + 1).forEach(function (one) { picked.add(one); });
      } else if (picked.has(id)) picked.delete(id); else picked.add(id);
      pickedFrom = id;
      drawPicked();
    }
    function unpick() { picked.clear(); pickedFrom = ""; drawPicked(); }
    function drawPicked() {
      listEl.classList.toggle("is-picking", picked.size > 0);
      listEl.querySelectorAll(".thread-item").forEach(function (el) {
        var on = picked.has(el.dataset.threadId);
        el.classList.toggle("is-picked", on);
        var link = el.querySelector(".thread-link");
        if (picked.size) link.setAttribute("aria-pressed", String(on)); else link.removeAttribute("aria-pressed");
      });
      if (!picked.size) { if (bulk) bulk.remove(); bulk = null; return; }
      if (!bulk) {
        bulk = document.createElement("div");
        bulk.className = "thread-bulk";
        bulk.setAttribute("role", "toolbar");
        bulk.setAttribute("aria-label", T.bulk || "The selected ones");
        listEl.after(bulk);
      }
      var chosen = function () { return all().filter(function (th) { return picked.has(th.id); }); };
      var button = function (name, label, run) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "lk-icon";
        b.title = label;
        b.setAttribute("aria-label", label);
        b.appendChild(icon(name));
        b.addEventListener("click", function () { run(b); });
        return b;
      };
      var count = document.createElement("span"), drop = button("trash", T.bulk_delete || "Delete", function (b) {
        // Many at once have no Undo, so it is pressed twice.
        if (!b.dataset.sure) {
          b.dataset.sure = "1";
          b.replaceChildren((T.bulk_sure || "Delete {n}?").replace("{n}", picked.size));
          setTimeout(function () { if (b.isConnected) drawPicked(); }, 5000);
          return;
        }
        var list = chosen();
        unpick();
        Promise.all(list.map(function (th) {
          return fetch("/api/chat-threads/" + encodeURIComponent(th.id), { method: "DELETE", headers: { "X-Baton-CSRF": csrf } });
        })).then(function (rs) {
          if (rs.some(function (r) { return !r.ok; })) showUndoBar(labels.deleteFailed || "Could not delete the conversation.", "", true);
          if (list.some(function (th) { return th.id === activeId; }) && opts.onDeletedActive) { activeId = ""; opts.onDeletedActive(); }
          refresh();
        });
      });
      count.className = "thread-bulk-n";
      count.setAttribute("role", "status");
      count.textContent = (T.bulk_n || "{n} selected").replace("{n}", picked.size);
      bulk.replaceChildren(count,
        ...L.bulk(button, chosen, unpick),
        button("archive", T.archive || "Archive", function () {
          var list = chosen().filter(function (th) { return !th.archived; });
          unpick();
          Promise.all(list.map(function (th) { return place(th, { archived: true }, true); })).then(function (done) {
            refresh();
            if (done.some(Boolean)) showUndoBar((T.bulk_archived || "{n} archived").replace("{n}", done.filter(Boolean).length), labels.undo || "Undo", false, function () {
              Promise.all(list.map(function (th) { return place(th, { archived: false, pinned: !!th.pinned }, true); })).then(function () { refresh(); });
            });
          });
        }),
        button("clock", T.sn_title || "Put off until…", function (b) { var list = chosen(); window.HuoMenu.open(b, T.sn_title || "Put off until…", snoozeItems(list).map(function (it) {
          return it && Object.assign({}, it, { run: function () { unpick(); it.run(); } });
        })); }),
        button("unread", labels.markUnread || "Mark unread", function () { sayWasSeen(Array.from(picked), false); unpick(); render(lastThreads); }),
        drop, button("x", T.bulk_stop || "Stop selecting", unpick));
    }
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && picked.size && !ev.defaultPrevented) { ev.preventDefault(); unpick(); }
    });

    // ---- A glance (HX-58): the pointer rests on a row ----
    var glance = document.createElement("div"), glanceTimer = 0, glanceOn = null;
    glance.className = "thread-glance";
    glance.setAttribute("popover", "manual");
    glance.setAttribute("aria-hidden", "true");          // the row says the same with its own words
    document.body.appendChild(glance);
    function hideGlance() {
      clearTimeout(glanceTimer);
      if (glanceOn) glanceOn.abort();
      glanceOn = null;
      if (glance.matches(":popover-open")) glance.hidePopover();
      glance.replaceChildren();
    }
    function fact(mark, text, cls) {
      var row = document.createElement("p"), label = document.createElement("span");
      row.className = "tg-fact" + (cls ? " " + cls : "");
      label.textContent = text;
      row.append(mark, label);
      return row;
    }
    function card(th, item, data) {
      var option = folderOption(th.folder_key), title = document.createElement("p");
      title.className = "tg-title";
      title.textContent = th.title || labels.untitled || "Untitled";
      var name = projectName(th);
      var facts = [title, fact(window.HuoProjects.mark(name, th.folder_key), name)];
      if (th.folder_label && name !== th.folder_label) facts.push(fact(icon("folder"), th.folder_label));
      if (option && option.dataset.branch) facts.push(fact(icon("branch"), option.dataset.branch));
      facts.push(fact(agentLogo(th.agent), [shortAgent(th.agent), th.model, th.effort].filter(Boolean).join(" · ")));
      if (th.by && T.by_start) facts.push(fact(icon("bot"), T.by_start.replace("{who}", th.by)));
      facts.push(fact(icon("clock"), when(th.updated_at) + " · " + (T.gl_messages || "{n} messages").replace("{n}", th.msg_count)));
      // Existing activity API only. Treat titles and URLs as data, never as links or markup.
      for (const pull of data.pulls || []) {
        var number = /\/pull\/(\d+)(?:[/?#]|$)/.exec(pull.url || "");
        var label = (number ? "#" + number[1] + "  " : "") + pull.title;
        var state = pull.merged ? "pr-merged" : "pr";
        var entry = fact(icon(state), label + (pull.merged ? " · " + (T.gl_merged || "merged") : ""), "tg-pull");
        if (pull.merged) entry.dataset.how = "merged";
        facts.push(entry);
      }
      if (!data.pulls?.length && th.pull) {
        var mark = pullMark(th);
        var current = fact(mark.firstChild, mark.title, "tg-pull");
        current.dataset.how = mark.dataset.how;
        facts.push(current);
      }
      if (data.said) {
        var said = document.createElement("p");
        said.className = "tg-said";
        said.textContent = (data.said.role === "user" ? (T.gl_you || "You: ") : "") + data.said.text;
        facts.push(said);
      }
      glance.replaceChildren(...facts);
      if (!glance.matches(":popover-open")) glance.showPopover();
      var rect = item.getBoundingClientRect();
      glance.style.left = rect.right + 4 + "px";
      glance.style.top = Math.max(8, Math.min(rect.top, window.innerHeight - glance.offsetHeight - 8)) + "px";
    }
    async function showGlance(th, item) {
      if (!item.isConnected || window.HuoMenu?.isOpen()) return;
      var controller = glanceOn = new AbortController();
      // Give immediate feedback even when the extra details arrive over a slow connection.
      card(th, item, {});
      try {
        var response = await fetch("/api/chat-threads/" + encodeURIComponent(th.id) + "/card",
                                   { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error("HTTP " + response.status);
        var data = await response.json();
        if (controller === glanceOn && item.isConnected && !window.HuoMenu?.isOpen()) card(th, item, data);
      } catch (error) {
        if (!controller.signal.aborted) console.warn("Could not load conversation preview", error.name);
      }
    }
    listEl.addEventListener("scroll", hideGlance, { passive: true });
    window.addEventListener("resize", hideGlance);
    document.addEventListener("keydown", function (event) { if (event.key === "Escape") hideGlance(); });
    window.addEventListener("blur", hideGlance);

    // ---- The last ones he had open, for the switcher (chat-recent.js) ----
    var RECENT_KEY = "huo-recent-chats";
    function remember() {
      if (!activeId) return;
      var th = all().find(function (t) { return t.id === activeId; });
      if (!th) return;
      try {
        var old = localStorage.getItem(RECENT_KEY) || "[]";
        var list = JSON.parse(old).filter(function (t) { return t && t.id !== th.id; });
        list.unshift({ id: th.id, agent: th.agent, title: th.title || "", where: projectName(th) });
        var next = JSON.stringify(list.slice(0, 12));
        if (next !== old) localStorage.setItem(RECENT_KEY, next);
      } catch (e) { /* silent: no storage, no switcher */ }
    }
    function all() { return lastThreads.concat(away, L.done()); }

    // HX-91: groups, order by hand, done, projects, moves, searches (chat-list.js), with what it needs of here.
    var L = window.HuoList.start({
      T: T, csrf: csrf, undo: labels.undo || "Undo", list: listEl, search: searchEl, place: place, refresh: function () { return refresh(); }, bar: showUndoBar, all: all,
      active: function () { return activeId; }, newIn: newIn, nameOf: projectName,
      busy: function (th) { return ["running", "approval", "question"].indexOf(localState[th.id] || th.state) >= 0 || th.waits === "helpers"; },
      redraw: function () { drawnAs = ""; render(held || lastThreads); },
      show: function (th) { if (th.agent !== currentAgent) { location.reload(); return; } setActive(th.id); opts.onSelect(th); },
      blank: function () { if (opts.onNew) opts.onNew(); },
      reopen: function (th) { if (opts.onSelect) opts.onSelect(th); }
    });

    // Adapted from T3 Code, apps/web/src/components/Sidebar.logic.ts,
    // groupSidebarThreadsByProject. Huo has one folder key per thread.
    function groupSidebarThreadsByProject(threads) {
      var folderByProject = new Map();
      for (var thread of threads) {
        var key = projectKey(thread);
        if (!folderByProject.has(key)) {
          folderByProject.set(key, { key: key, threads: [],
            label: key ? window.HuoProjects.of(key).name || (key === thread.folder_key && thread.folder_label || key) : grouping.dataset.unassigned });
        }
        folderByProject.get(key).threads.push(thread);
      }
      return Array.from(folderByProject.values());
    }

    // HX-58: a new conversation where another one is: its project, or the same copy.
    function newIn(key) { return window.HuoProjects.chat(key); }
    function pinProject(key, on) {
      fetch("/api/chat-projects", { method: "POST", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf }, body: JSON.stringify({ key: key, pinned: on }) })
        .then(function (r) { if (!r.ok) throw new Error(""); return refresh(); })
        .catch(function () { showUndoBar(T.place_failed || "Could not save the change.", "", true); });
    }

    // A folder of the list, open or folded: a project, or a group of his (HX-91). `rows` give it its count and, closed, the
    // most pressing of their states; `add` is where "+" leads, `tools` opens its menu.
    function folderBox(f) {
      var searching = !!(searchEl && searchEl.value.trim()), section = document.createElement("details");
      section.className = "thread-folder";
      section.open = searching || !folded.has(f.key);
      section.addEventListener("toggle", function () {
        if (searching || !section.isConnected) return;
        if (section.open) folded.delete(f.key); else folded.add(f.key);
      });
      var header = section.appendChild(document.createElement("summary"));
      header.draggable = wide.matches;
      if (f.icon) header.appendChild(icon(f.icon));
      var name = header.appendChild(document.createElement("span"));
      name.textContent = f.label;
      name.title = f.title || f.label;
      if (f.pinned) { var mark = icon("pin"); mark.classList.add("thread-pin"); header.appendChild(mark); }
      header.appendChild(document.createElement("small")).textContent = f.rows.length;
      var order = ["approval", "question", "limit", "failed", "running", "waiting", "unread"], inside = f.rows.map(function (th) {
        return stateOf(th) || (isUnread(th) && th.id !== activeId ? "unread" : "");
      }).filter(Boolean).sort(function (a, b) { return order.indexOf(a) - order.indexOf(b); })[0];
      if (inside) header.appendChild(stateMark(inside));
      if (f.tools) {
        var tools = document.createElement("span"), dots = document.createElement("button");
        tools.className = "thread-folder-tools";
        if (f.add) {
          var add = document.createElement("a");
          add.href = f.add;
          add.className = "thread-act";
          add.title = (T.new_in || "New conversation in {name}").replace("{name}", f.label);
          add.setAttribute("aria-label", add.title);
          add.appendChild(icon("plus"));
          tools.append(add);
        }
        dots.type = "button";
        dots.className = "thread-act";
        dots.title = (T.row_menu || "Actions") + ": " + f.label;
        dots.setAttribute("aria-label", dots.title);
        dots.setAttribute("aria-haspopup", "menu");
        dots.setAttribute("aria-expanded", "false");
        dots.appendChild(icon("more"));
        dots.addEventListener("click", function (ev) { ev.preventDefault(); f.tools(dots); });
        tools.append(dots);
        header.appendChild(tools);
      }
      listEl.appendChild(section);
      return section;
    }

    function renderProjects(threads, appendThread) {
      var searching = !!(searchEl && searchEl.value.trim());
      var folders = L.byHand(groupSidebarThreadsByProject(threads));
      var first = function (folder) { return pinnedProjects.indexOf(folder.key) >= 0 ? 0 : 1; };
      folders = folders.map(function (f, i) { return [f, i]; }).sort(function (a, b) { return first(a[0]) - first(b[0]) || a[1] - b[1]; }).map(function (x) { return x[0]; });
      var names = new Set(), duplicates = new Set();
      folders.forEach(function (folder) {
        if (names.has(folder.label)) duplicates.add(folder.label);
        names.add(folder.label);
      });
      folders.forEach(function (folder) {
        var key = folder.key;
        var section = folderBox({ key: key, label: duplicates.has(folder.label) && key ? key : folder.label, title: key || folder.label, rows: folder.threads,
          pinned: first(folder) === 0, add: key && newIn(key), tools: key && function (dots) {
            var on = pinnedProjects.indexOf(key) >= 0, keys = folders.map(function (f) { return f.key; }).filter(Boolean);
            window.HuoMenu.open(dots, dots.title, [
              { text: on ? T.unpin || "Unpin" : T.pin_project || "Keep this project first", icon: "pin", run: function () { pinProject(key, !on); } },
              ...L.moves("projects", keys, keys.indexOf(key)),
              window.HuoProjects.is(key) ? { text: T.project_settings || "Settings of the project", icon: "sliders", run: function () { window.HuoProjects.open("settings", { key: key, from: dots }); } } : null,
              /^[^_/][^/]*\/[^/]+$/.test(key) ? { text: T.open_project || "Open the project", icon: "projects", run: function () { location.href = "/p/" + key.split("/").map(encodeURIComponent).join("/"); } } : null,
              { text: T.only_this || "Show only this project", icon: "filter", run: function () { L.filter([key]); } }
            ].filter(Boolean));
          } });
        if (key) section.dataset.project = key;
        var extra = [];
        folder.threads.forEach(function (th, index) {
          var row = appendThread(th, section);
          if (!searching && index >= 3 && !row.dataset.state && th.id !== activeId) extra.push(row);
        });
        if (extra.length) {
          var more = section.appendChild(document.createElement("button"));
          more.type = "button";
          more.className = "thread-more";
          function updatePreview() {
            var show = expanded.has(key);
            more.setAttribute("aria-expanded", String(show));
            more.textContent = show ? grouping.dataset.less : grouping.dataset.more.replace("{n}", extra.length);
            extra.forEach(function (row) { row.hidden = !show; });
          }
          more.addEventListener("click", function () {
            if (expanded.has(key)) expanded.delete(key); else expanded.add(key);
            updatePreview();
          });
          updatePreview();
        }
      });
    }

    // HX-16: the list asks the server often and nearly always gets the same answer. Then the
    // rows stay as they are, with the focus and the menu that he had open on them.
    var drawnAs = "", drawnFrame = "", dressedAs = JSON.stringify(first.projects || {});
    var rowKey = "";
    function announceRow() {
      var active = window.HuoRow, pull = active?.pull;
      var key = active ? JSON.stringify([active.id, pull?.repo, pull?.number, pull?.state]) : "";
      if (rowKey === key) return;
      rowKey = key;
      document.dispatchEvent(new Event("huo:row"));
    }
    // HX-68: he changed one, in the dialog of this page.
    document.addEventListener("huo:projects", function () { refresh(); });
    wide.addEventListener("change", function () { drawnAs = ""; if (!still()) render(lastThreads); });      // what can be dragged
    function render(threads) {
      var scroll = listEl.scrollTop;
      var frame = JSON.stringify([activeId, total, layout(), searchEl && searchEl.value.trim(),
        localState, mine, here(), Object.keys(hiddenThreads), away, awayOpen, pinnedProjects, dressedAs, L.looks(), (threads || []).map(hasDraft), Array.from(folded), Array.from(expanded),
        new Date().toDateString()]);
      var now = JSON.stringify(threads), sameFrame = drawnAs && frame === drawnFrame && !listEl.querySelector(".rename-input, .thread-more:disabled");
      if (sameFrame && now === drawnAs) {
        lastThreads = threads || [];
        updateTimes();
        return;
      }
      // Not under his finger: the list waits for the menu of one of its rows to close, or for the row he
      // moves aside to be back in its place (HX-82).
      held = window.HuoMenu && window.HuoMenu.of(listEl) || listEl.querySelector(".is-swiping") || L.dragging() ? threads || [] : null;
      if (held) return;
      // The row he is on with the keyboard is made again too: without this his next key would go to the page.
      var on = document.activeElement, row = listEl.contains(on) && on.closest(".thread-item");
      draw(threads, sameFrame);
      drawnFrame = frame;
      if (clocks.length && !clockTimer) clockTimer = setInterval(tick, 1000);
      if (!clocks.length && clockTimer) { clearInterval(clockTimer); clockTimer = 0; }
      var same = row && on.classList[0] && listEl.querySelector('.thread-item[data-thread-id="' + CSS.escape(row.dataset.threadId) + '"][data-zone="' + CSS.escape(row.dataset.zone) + '"] .' + CSS.escape(on.classList[0]));
      if (same) same.focus({ preventScroll: true });
      drawnAs = now;
      announceRow();
      listEl.scrollTop = scroll;
      markToggle();
    }
    var held = null;
    ["huo:menu-closed", "huo:row-still"].forEach(function (name) {
      document.addEventListener(name, function () {
        if (held && !listEl.querySelector(".rename-input")) render(held);
      });
    });
    // A title, pull or model update in a stable list should not replace every other row.
    // Rebuild normally for changes to ordering, group membership, active row or day.
    function patchRows(threads, append) {
      if (layout() !== "date" || picked.size || !threads || threads.length !== lastThreads.length) return false;
      var changes = [];
      for (var i = 0; i < threads.length; i++) {
        var before = lastThreads[i], after = threads[i];
        if (after.id !== before.id) return false;
        // Jinja sorts keys in the initial JSON, the list endpoint preserves SQL column order.
        var keys = new Set([...Object.keys(before), ...Object.keys(after)]);
        var changed = false;
        for (var key of keys) {
          if (before[key] === after[key]) continue;
          // Each response decodes a fresh object for the same pull request.
          if (key === "pull" && before.pull && after.pull &&
              ["repo", "number", "state"].every(field => before.pull[field] === after.pull[field])) continue;
          if (!["title", "title_by", "pull", "model"].includes(key)) return false;
          changed = true;
        }
        if (!changed) continue;
        var row = listEl.querySelector('.thread-item[data-zone="days"][data-thread-id="' + CSS.escape(after.id) + '"]');
        if (!row || dayGroup(after.updated_at) === "earlier") return false;
        changes.push({old: row, data: after});
      }
      if (changes.length) hideGlance();
      changes.forEach(function (change) {
        var tmp = document.createDocumentFragment();
        append(change.data, tmp);
        change.old.replaceWith(tmp);
      });
      relativeTimes = relativeTimes.filter(item => item.el.isConnected);
      clocks = clocks.filter(el => el.isConnected);
      lastThreads = threads;
      updateTimes();
      return true;
    }
    function draw(threads, sameFrame) {
      var byProject = grouping && grouping.value === "project";
      // One pass over the folder choices for the entire list. Menus still read the live selection.
      var folder = document.querySelector("[data-oc-folder]"), options = new Map();
      if (folder) Array.from(folder.options).forEach(function (option) { options.set(option.value, option); });
      if (sameFrame && patchRows(threads, appendThread)) return;
      listEl.innerHTML = "";
      relativeTimes = []; clocks = [];
      window.HuoRow = null;
      lastThreads = threads || [];
      threads = lastThreads.filter(function (th) { return !hiddenThreads[th.id] && L.has(th); });
      hideGlance();
      L.chip();                                      // HX-58: only some projects, until he takes it off
      if (!threads.length) {
        var box = document.createElement("div");
        box.className = "thread-empty";
        var q = searchEl ? searchEl.value.trim() : "";
        var msg = document.createElement("p");
        msg.className = "muted small";
        msg.textContent = q ? (labels.searchEmpty || "No matching conversations.")
          : showArchived() ? (T.archived_empty || "Nothing archived.") : (labels.empty || "No conversations yet.");
        box.appendChild(msg);
        if (q) {
          var clearBtn = document.createElement("button");
          clearBtn.type = "button";
          clearBtn.className = "btn ghost small";
          clearBtn.textContent = labels.clearSearch || "Clear search";
          clearBtn.addEventListener("click", function () {
            searchEl.value = "";
            refresh();
            searchEl.focus();
          });
          box.appendChild(clearBtn);
        } else if (labels.emptyHint && !showArchived()) {
          var hint = document.createElement("p");
          hint.className = "muted small thread-empty-hint";
          hint.textContent = labels.emptyHint;
          box.appendChild(hint);
        }
        listEl.appendChild(box);
        if (q || showArchived() || !away.length && !L.looks()[3]) return;
        if (!L.filtered() && away.length) box.remove();                     // all of them put off: their group below says so
      }
      function appendThread(th, target, lifted) {
        if (th.id === activeId) markSeen(th, false);
        var state = stateOf(th);
        if (!state && th.id !== activeId) state = th.back ? "back" : "";
        if (!state && isUnread(th)) state = "unread";
        var draft = !state && hasDraft(th);
        var item = document.createElement("div");
        item.className = "thread-item" + (th.id === activeId ? " is-active" : "");
        item.dataset.threadId = th.id;
        item.dataset.zone = lifted || "days";                // where a drag begins and ends (HX-91)
        if (state) item.dataset.state = state;

        var link = document.createElement("a");
        link.className = "thread-link";
        link.href = "/chat?agent=" + encodeURIComponent(th.agent) + "&thread=" + encodeURIComponent(th.id);
        if (th.id === activeId) link.setAttribute("aria-current", "page");
        var top = document.createElement("span");
        top.className = "thread-top";
        if (state && STATE_LABEL[state]) top.appendChild(stateMark(state, th.waits));
        var title = document.createElement("span");
        title.className = "thread-title";
        title.textContent = th.title || labels.untitled || "Untitled";
        top.appendChild(title);
        var when = document.createElement("time");
        when.className = "thread-time small muted";
        when.textContent = WORD[state] ? T[WORD[state]] || STATE_LABEL[state][1] : draft ? T.word_draft || "Draft" : relTime(th.updated_at);
        if (WORD[state]) when.dataset.state = state;
        else if (draft) when.dataset.state = "draft";
        else if (lifted !== "away") relativeTimes.push({ el: when, at: th.updated_at });
        if (th.goal && state === "running") when.textContent += " " + th.goal;
        else if (th.since && (state === "running" || state === "waiting")) {
          var clock = document.createElement("span");
          clock.dataset.since = th.since;
          clock.textContent = spent(th.since);
          clocks.push(clock);
          var progress = document.createElement("span");
          progress.className = "thread-progress";
          progress.textContent = when.textContent + " ";
          when.replaceChildren(progress, clock);
        }
        if (th.updated_at) when.dateTime = new Date(th.updated_at * 1000).toISOString();
        top.appendChild(when);
        var meta = document.createElement("span");
        meta.className = "thread-meta small muted";
        if (th.pinned) {
          var pin = icon("pin");
          pin.classList.add("thread-pin");
          top.insertBefore(pin, when);
        }
        if (th.by) {                                        // HX-78: another agent asked for it
          var by = document.createElement("span");
          by.className = "thread-pin";
          by.setAttribute("role", "img");
          by.title = (T.by_start || "").replace("{who}", th.by);
          by.setAttribute("aria-label", by.title);
          by.append(icon("bot"));
          top.insertBefore(by, when);
        }
        dressRow(th, link, top, title, meta, (byProject && !lifted || lifted === "aide") && !th.found, options.get(th.folder_key));
        if (th.found) {                                     // HX-36: what was said in it, not its title
          var said = document.createElement("span"), hit = document.createElement("mark"), text = th.found.text || "";
          said.className = "thread-found";
          hit.textContent = text.slice(th.found.at, th.found.at + th.found.len);
          said.append(text.slice(0, th.found.at), hit, text.slice(th.found.at + th.found.len));
          link.append(said);
          link.href += "#find=" + encodeURIComponent(hit.textContent);
        }
        if (window.matchMedia("(hover: hover) and (min-width: 960px)").matches) {
          item.addEventListener("pointerenter", function (event) {
            if (event.pointerType === "touch") return;
            hideGlance();
            glanceTimer = setTimeout(function () { showGlance(th, item); }, 460);
          });
          item.addEventListener("pointerleave", hideGlance);
          item.addEventListener("pointerdown", hideGlance);
        }
        link.addEventListener("click", function (ev) {
          if (ev.shiftKey || picked.size) {
            ev.preventDefault();
            if (!picked.size && activeId && activeId !== th.id) { pickedFrom = activeId; picked.add(activeId); }
            pick(th.id, ev.shiftKey);
            return;
          }
          L.noteSearch();
          if (th.agent === currentAgent && opts.onSelect) {
            ev.preventDefault();
            if (th.id !== activeId) L.step();
            L.stay();
            window.HuoFindNext = th.found ? th.found.text.slice(th.found.at, th.found.at + th.found.len) : "";
            activeId = th.id;
            markSeen(th, true);
            render(lastThreads);
            setOpen(false);
            opts.onSelect(th);
          }
        });

        function rename() {
          renameInPlace(link, th.title || "", {
            label: labels.renameLabel || labels.rename || "Rename",
            onSave: function (cleanTitle) {
              fetch("/api/chat-threads/" + encodeURIComponent(th.id), {
                method: "PATCH",
                headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
                body: JSON.stringify({ title: cleanTitle })
              }).then(function (r) {
                if (!r.ok) throw new Error("status " + r.status);
                if (th.id === activeId && opts.onRenamedActive) opts.onRenamedActive(cleanTitle);
                refresh();
              }).catch(function () {
                showUndoBar(labels.renameFailed || "Could not rename the conversation.", "", true);
              });
            }
          });
        }
        function remove() {
          var wasActive = th.id === activeId;
          deleteWithUndo({
            id: th.id, csrf: csrf, labels: labels,
            onHide: function () {
              if (wasActive) {
                activeId = "";
                if (opts.onDeletedActive) opts.onDeletedActive();
              }
              render(lastThreads);
            },
            onUndo: function () {
              // The open conversation was already cleared from the page: open it again.
              if (wasActive) location.href = link.href;
            }
          });
        }
        function markUnread() {
          sayWasSeen([th.id], false);
          render(lastThreads);
        }
        var more = document.createElement("button");
        more.type = "button";
        more.className = "thread-act";
        more.title = (T.row_menu || "Actions") + ": " + title.textContent;
        more.setAttribute("aria-label", more.title);
        more.setAttribute("aria-haspopup", "menu");
        more.setAttribute("aria-expanded", "false");
        more.appendChild(icon("more"));
        function popout() { window.open(link.href, "_blank", "popup,width=780,height=900"); }
        function copyPath() {
          fetch("/api/workbench/path?" + new URLSearchParams({ folder: th.folder_key }), { cache: "no-store" }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || ""); return j.path; }); })
            .then(function (path) { window.BatonNotify.copyAndTell(path); }, function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
        }
        function openMenu() {
          var option = folderOption(th.folder_key), branch = option && option.dataset.branch;
          var say = function (text) { return function () { window.BatonNotify.copyAndTell(text); }; };
          window.HuoMenu.open(more, more.title, [
            th.archived ? { text: T.unarchive || "Back to history", icon: "undo", run: function () { place(th, { archived: false }); } }
              : { text: th.pinned ? T.unpin || "Unpin" : T.pin || "Pin", icon: "pin", run: function () { place(th, { pinned: !th.pinned }); } },
            ...L.rowItems(th, more),
            th.archived ? null : { text: T.archive || "Archive", icon: "archive", run: function () { archive(th); } },
            th.archived || th.done ? null : th.snoozed_until && !th.back ? { text: T.sn_wake || "Bring back now", icon: "undo", run: function () { place(th, { snoozed_until: 0 }); } }
              : { text: T.sn_menu || "Put off", icon: "clock", items: snoozeItems([th]) },
            { text: labels.markUnread || "Mark unread", icon: "unread", run: markUnread },
            { text: T.bulk_select || "Select", icon: "select", run: function () { pick(th.id); } },
            false,
            { text: labels.rename || "Rename", icon: "edit", run: rename },
            th.msg_count || th.title ? { text: T.name_again || "Another name", icon: "spark", run: function () { nameAgain(th.id, link); } } : null,
            false,
            th.folder_key ? { text: T.new_here || "New conversation here", icon: "compose", run: function () { location.href = newIn(th.folder_key); } } : null,
            th.agent !== "local" && th.msg_count ? { text: T.repeat_menu || "Repeat a message…", icon: "recurring", run: function () { location.href = repeatOf(th.id); } } : null,        // HX-79
            window.HuoProjects.is(th.folder_key) ? { text: T.project_settings || "Settings of the project", icon: "sliders", run: function () { window.HuoProjects.open("settings", { key: projectKey(th), from: more }); } } : null,
            { text: T.new_window || "Open in its own window", icon: "window", run: popout },
            { text: T.copy_menu || "Copy", icon: "copy", items: [
              { text: T.copy_link || "Its link", icon: "link", run: say(new URL(link.getAttribute("href"), location.href).href) },
              branch ? { text: (T.copy_branch || "Its branch") + ": " + branch, icon: "branch", run: say(branch) } : null,
              th.folder_key ? { text: T.ans.copy_path, icon: "folder", run: copyPath } : null,           // HX-88
              { text: T.copy_all || "What was said, in Markdown", icon: "file", run: function () {
                fetch("/api/chat-threads/" + encodeURIComponent(th.id) + "/document", { cache: "no-store" }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || ""); return j.text; }); })
                  .then(function (text) { window.BatonNotify.copyAndTell(text); }, function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
              } },
              { text: T.copy_id || "Its identifier", icon: "copy", run: say(th.id) }].filter(Boolean) },
            false,
            { text: labels.del || "Delete", icon: "trash", danger: true, run: remove }
          ].filter(function (it) { return it !== null; }).map(function (it) { return it || null; }));
        }
        more.addEventListener("click", function (ev) { ev.stopPropagation(); openMenu(); });
        item.huoSwipe = {                                       // HX-82: with a finger (chat-swipe.js)
          left: th.archived ? null : { text: T.archive || "Archive", icon: "archive", run: function () { archive(th); } },
          right: th.archived ? { text: T.unarchive || "Back to history", icon: "undo", run: function () { place(th, { archived: false }); } }
            : { text: th.pinned ? T.unpin || "Unpin" : T.pin || "Pin", icon: "pin", run: function () { place(th, { pinned: !th.pinned }); } }
        };
        // HX-81: the same from the keyboard, for the open one (chat-keys.js).
        if (th.id === activeId) window.HuoRow = {
          id: th.id, pull: th.pull || null,
          done: th.archived ? null : function () { if (th.done) place(th, { done: false }); else L.finish([th]); },
          pin: th.archived ? null : function () { place(th, { pinned: !th.pinned }); }, archive: th.archived ? null : function () { archive(th); }, rename: rename,
          link: function () { window.BatonNotify.copyAndTell(new URL(link.getAttribute("href"), location.href).href); },
          popout: popout, path: th.folder_key ? copyPath : null, folder: th.folder_key || "",                                              // HX-90
          retitle: th.msg_count || th.title ? function () { var button = document.querySelector("[data-thread-name]"); if (button) button.click(); else nameAgain(th.id, link); } : null
        };
        item.addEventListener("contextmenu", function (ev) {
          hideGlance();
          if (ev.shiftKey || ev.target.closest("input")) return;    // Shift + right button: the browser's own menu
          ev.preventDefault();
          openMenu();
        });
        link.draggable = wide.matches && !th.archived;
        item.appendChild(link);
        var quick = L.quick(th);
        if (quick) item.appendChild(quick);
        item.appendChild(more);
        target.appendChild(item);
        return item;
      }
      function heading(group, text) {
        var head = document.createElement("div");
        head.className = "thread-group";
        head.dataset.group = group;
        head.textContent = text;
        listEl.appendChild(head);
        return head;
      }
      function foldHead(head, text, count, open, press) {
        var fold = document.createElement("button"), n = document.createElement("span");
        n.className = "thread-group-n";
        n.textContent = count;
        fold.type = "button";
        fold.setAttribute("aria-expanded", String(open));
        fold.append(text, n, icon("right"));
        fold.addEventListener("click", press);
        head.appendChild(fold);
      }
      // The chats of other days wait behind their count, once there are enough to be in the way.
      function foldEarlier(rows) {
        if (searching || rows.length < 6) return;
        var head = listEl.querySelector('.thread-group[data-group="earlier"]'), btn = document.createElement("button");
        var n = document.createElement("span");
        n.className = "thread-group-n";
        n.textContent = rows.length + (total > lastThreads.length ? total - lastThreads.length : 0);
        btn.type = "button";
        btn.append(head.textContent, n, icon("right"));
        head.replaceChildren(btn);
        function apply() {
          btn.setAttribute("aria-expanded", String(!earlierFolded));
          rows.forEach(function (row) { row.hidden = earlierFolded && !row.classList.contains("is-active") && !row.dataset.state; });
          var older = listEl.querySelector(".thread-more");
          if (older) older.hidden = earlierFolded;
        }
        btn.addEventListener("click", function () {
          earlierFolded = !earlierFolded;
          try { localStorage.setItem("huo-earlier-folded", earlierFolded ? "1" : "0"); } catch (e) { /* silent: this page only */ }
          apply();
        });
        apply();
      }
      // What waits for him first, then what he pinned (HX-14, HX-10). A chat is in one place only.
      var rest = threads, searching = !!(searchEl && searchEl.value.trim());
      function lift(group, text, test) {
        var picked = rest.filter(test);
        if (!picked.length) return;
        rest = rest.filter(function (th) { return picked.indexOf(th) < 0; });
        heading(group, text);
        picked.forEach(function (th) { appendThread(th, listEl, group); });
      }
      if (!searching && !showArchived()) {
        lift("needs", T.group_needs || "Needs you", function (th) {
          var state = stateOf(th);
          return state === "approval" || state === "question" || ((state === "failed" || state === "limit" || (th.back && !state)) && th.id !== activeId);
        });
        lift("pinned", T.group_pinned || "Pinned", function (th) { return th.pinned; });
        rest = L.drawGroups(rest, appendThread, folderBox);
        rest = L.drawAides(rest, appendThread, folderBox, heading);
        if (byProject && rest.length && listEl.querySelector('[data-group="aides"]')) heading("projects", T.projects || "Projects");
        if (!byProject) lift("working", T.ls.working, function (th) { return ["running", "waiting"].indexOf(stateOf(th)) >= 0; });
      }
      if (byProject) renderProjects(rest, appendThread);
      else {
        var lastGroup = "", earlier = [];
        rest.forEach(function (th) {
          var group = dayGroup(th.updated_at);
          if (group !== lastGroup) {
            lastGroup = group;
            heading(group, labels[GROUP_LABEL[group][0]] || GROUP_LABEL[group][1]);
          }
          var row = appendThread(th, listEl);
          if (group === "earlier") earlier.push(row);
        });
      }
      var left = searching ? 0 : total - lastThreads.length;
      if (left > 0) {
        var older = document.createElement("button");
        older.type = "button";
        older.className = "thread-more";
        older.textContent = (T.older || "Show older ({n})").replace("{n}", left);
        older.addEventListener("click", function () { older.disabled = true; shown += PAGE; refresh(); });
        listEl.appendChild(older);
      }
      if (!byProject) foldEarlier(earlier);
      // HX-58: the ones he put off, behind their count, the next to come back first.
      if (away.length && !searching && !showArchived()) {
        foldHead(heading("away", ""), T.group_away || "Put off", away.length, awayOpen, function () { awayOpen = !awayOpen; drawnAs = ""; render(lastThreads); });
        if (awayOpen) away.filter(function (th) { return !hiddenThreads[th.id]; }).forEach(function (th) {
          var row = appendThread(th, listEl, "away"), at = row.querySelector(".thread-time");
          at.textContent = th.snoozed_until > Date.now() / 1000 + 5 * 366 * 86400 ? T.ls.forever_short : when(th.snoozed_until);
          at.removeAttribute("data-state");
        });
      }
      if (!searching && !showArchived()) L.drawDone(appendThread, heading, foldHead);      // HX-91: and at the foot, those that are done
      if (picked.size) drawPicked();
    }
    // HX-14: with the list closed, its button says that a chat waits, failed or answered.
    function markToggle() {
      var news = lastThreads.some(function (th) {
        if (th.id === activeId || th.archived) return false;
        var state = stateOf(th);
        return ["approval", "question", "failed", "limit"].indexOf(state) >= 0 || (!state && isUnread(th));
      });
      toggleBtns.forEach(function (b) { b.classList.toggle("has-news", news); });
    }

    function markActive() {
      if (window.HuoRow?.id !== activeId) { window.HuoRow = null; announceRow(); }
      drawnAs = "";                          // not what `render` left any more
      listEl.querySelectorAll(".thread-item").forEach(function (el) {
        var on = el.dataset.threadId === activeId;
        el.classList.toggle("is-active", on);
        var a = el.querySelector(".thread-link");
        if (a) {
          if (on) a.setAttribute("aria-current", "page");
          else a.removeAttribute("aria-current");
        }
      });
    }

    var asked = 0, drawn = 0, drawnUrl = "", focusFirst = false;
    function listUrl() {
      var q = searchEl ? searchEl.value.trim() : "";
      return "/api/chat-threads?limit=" + shown + (q ? "&q=" + encodeURIComponent(q) : showArchived() ? "&archived=true" : "") + L.asks();
    }
    function refresh(nextActiveId) {
      if (typeof nextActiveId === "string") { activeId = nextActiveId; tellViewing(); L.born(activeId); }
      var url = listUrl(), mine = ++asked;
      return fetch(url, { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
        .then(function (d) {
          // Ignore an earlier search even during the pause before the next request.
          if (!d || !Array.isArray(d.threads) || mine < drawn || url !== listUrl()) return;
          drawn = mine;
          total = Number(d.total) || 0;
          away = d.snoozed || [];
          pinnedProjects = d.pinned_projects || [];
          window.HuoProjects.take(d.projects);
          L.take(d);
          dressedAs = JSON.stringify(d.projects || {});
          render(d.threads);
          if (!drawnUrl) sayOld();
          drawnUrl = url;
          if (focusFirst && document.activeElement === searchEl) moveFocus(searchEl, 1);
          focusFirst = false;
          remember();
          seenBack();
          if (activeId && opts.onActiveMeta) {
            var match = d.threads.find(function (t) { return t.id === activeId; });
            if (match) opts.onActiveMeta(match);
          }
        })
        .catch(function (error) {
          if (mine === asked) focusFirst = false;
          console.warn("The list of conversations was not drawn:", error && error.message);
        });
    }

    // Keep these as ordinary links. Enter, opening another tab and selecting several still go through their own actions.
    function moveFocus(from, step) {
      var links = Array.from(listEl.querySelectorAll(".thread-link:not(details:not([open]) .thread-link)"));
      for (var i = links.indexOf(from) + step; i >= 0 && i < links.length; i += step) {
        if (links[i].getClientRects().length) { links[i].focus(); return; }   // skip folded groups and hidden older rows
      }
      if (step < 0) searchEl.focus();
    }
    if (searchEl) {
      searchEl.addEventListener("input", function () {
        focusFirst = false;
        clearTimeout(timer);
        timer = setTimeout(function () { refresh(); }, 200);
      });
      searchEl.addEventListener("blur", function () { focusFirst = false; });
      function navigate(ev) {
        if (ev.defaultPrevented || ev.isComposing || ev.altKey || ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
        var field = ev.target === searchEl;
        if (!field && !ev.target.matches(".thread-link")) return;
        if (ev.key === "Escape") {
          if (field && !searchEl.value) return;
          ev.preventDefault();
          if (!field) searchEl.focus();
          else { searchEl.value = ""; searchEl.dispatchEvent(new Event("input")); }
        } else if (ev.key === "ArrowDown" || (!field && ev.key === "ArrowUp")) {
          ev.preventDefault();
          if (field && drawnUrl !== listUrl()) focusFirst = true;
          else moveFocus(ev.target, ev.key === "ArrowDown" ? 1 : -1);
        }
      }
      searchEl.addEventListener("keydown", navigate);
      listEl.addEventListener("keydown", navigate);
    }

    // Wire prompt suggestion chips if present.
    document.querySelectorAll("[data-suggest]").forEach(function (chip) {
      chip.addEventListener("click", function () {
        var box = document.querySelector("[data-text]");
        if (!box || box.disabled) return;
        var ideas = chip.closest("details");
        if (ideas) ideas.open = false;
        box.value = chip.dataset.suggest || chip.textContent || "";
        box.dispatchEvent(new Event("input"));
        box.focus();
      });
    });

    L.take(first);
    if (Array.isArray(first.threads)) render(first.threads);
    if (!first.threads || L.asks() || searchEl && searchEl.value.trim()) refresh(); // another page or a saved filter
    else { drawnUrl = listUrl(); sayOld(); remember(); seenBack(); }
    // A delete started, was undone or went through (here or from the header menu).
    document.addEventListener("baton-threads-changed", function () { refresh(); });

    // The one he left may keep a draft now (HX-58).
    document.addEventListener("huo:thread", function () {
      setTimeout(function () { seenBack(); if (!still()) render(lastThreads); }, 60);
    });
    // One that is back is seen when he opens it.
    function seenBack() {
      var open = lastThreads.find(function (t) { return t.id === activeId; });
      if (!open || !open.back || document.hidden) return;
      open.back = false;
      place(open, { snoozed_until: 0 }, true);
    }

    // While some conversation is busy, keep the dots and times fresh. Never redraw the list
    // under a name being typed or an open menu, in a hidden tab, or while a delete waits for its Undo.
    function still() {
      return document.hidden || pendingDelete || listEl.querySelector(".rename-input") || (window.HuoMenu && window.HuoMenu.isOpen()) || picked.size > 0;
    }
    // HX-57: a conversation changed, here or on another device: the list follows at once.
    var soon = 0;
    document.addEventListener("huo:change", function (ev) {
      if (["chats", "marks", "ready"].indexOf(ev.detail) < 0 || soon) return;
      soon = setTimeout(function () { soon = 0; if (!still()) refresh(); }, 250);
    });
    var POLL_MS = 5000;
    setInterval(function () {
      if (still()) return;
      if (lastThreads.some(function (th) { return ["running", "approval", "question"].indexOf(th.state) >= 0 || th.waits === "helpers"; })) refresh();
    }, POLL_MS);
    // Once a minute, and when he comes back to the page: another device may have started or finished something (HX-14).
    // While the server says each change by itself, only the times are written again.
    var told = false;
    document.addEventListener("huo:change", function (ev) { told = ev.detail !== "down"; });
    setInterval(function () { if (!still()) { if (told) render(lastThreads); else refresh(); } }, 60000);
    document.addEventListener("visibilitychange", function () { if (!still()) refresh(); });

    // HX-126: what the next page shows until its own list is drawn (_threads.html): the same rows, none of them open.
    window.addEventListener("pagehide", function () {
      if (!wide.matches || page.dataset.list === "folded" || !drawnAs || searchEl && searchEl.value || showArchived()) {
        try { sessionStorage.removeItem("huo-list-was"); } catch (e) { /* silent: no preview in private mode */ }
        return;
      }
      var rows = listEl.cloneNode(true), build = document.querySelector('meta[name="huo-build"]');
      rows.querySelectorAll(".is-active, [aria-current], .rename-input").forEach(function (el) { el.classList.remove("is-active"); el.removeAttribute("aria-current"); });
      rows.querySelectorAll("button").forEach(function (el) { el.disabled = true; });       // a picture of them: nothing would answer the press
      try { sessionStorage.setItem("huo-list-was", JSON.stringify({ build: build ? build.content : "", lang: page.lang, html: rows.innerHTML, top: listEl.scrollTop })); }
      catch (e) { /* silent: the next page draws it from nothing */ }
    });

    function setActive(id) {
      activeId = id || "";
      if (activeId) L.stay();
      tellViewing();
      // Opening a chat reads it, even one marked unread by hand.
      var th = all().find(function (t) { return t.id === activeId; });
      if (th) { markSeen(th, true); render(lastThreads); } else markActive();
      remember();
    }
    return {
      refresh: refresh,
      setAgent: function (id) { currentAgent = id; },
      // The page knows its own state for a local model's turn (it runs in the browser).
      setState: function (id, state) {
        if (!id) return;
        if (state) localState[id] = state; else delete localState[id];
        if (!listEl.querySelector(".rename-input")) render(lastThreads);
      },
      setActive: setActive,
      closeDrawer: function () { setOpen(false); }
    };
  }

  // HX-57: a model writes the conversation's name again; it shows on the name itself while it does.
  function nameAgain(id, node) {
    var T = words();
    if (node) node.classList.add("is-naming");
    return fetch("/api/chat-threads/" + encodeURIComponent(id) + "/name", { method: "POST", headers: { "X-Baton-CSRF": token() } })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.detail || ""); return j.title; }); })
      .then(function (title) { document.dispatchEvent(new Event("baton-threads-changed")); return title; })
      .catch(function (e) { window.BatonNotify.toast(e.message || T.name_none || "No model answered.", { kind: "bad" }); return ""; })
      .then(function (title) { if (node) node.classList.remove("is-naming"); return title; });
  }

  function repeatOf(id) { return "/tasks/recurring?thread=" + encodeURIComponent(id) + "#recurring-form"; }

  // ---- A moment to come: put a conversation off (HX-58), send a message later (HX-79) ----
  function atHour(days, hour, minute) { var d = new Date(); d.setDate(d.getDate() + days); d.setHours(hour, minute || 0, 0, 0); return d; }
  // The items of a menu, each with its hour, and one that asks for any other date. `run` gets a Date.
  function soonItems(T, words, run) {
    // HX-91: the moments he chose in Settings, as `snooze.py` writes them; one that is past, or said by another, is left out.
    var now = new Date(), taken = [], clock = function (at) { return at.toLocaleTimeString(T.lang || undefined, { hour: "2-digit", minute: "2-digit" }); };
    var times = (T.moments || ["in 60", "day 0 20:00", "day 1 09:00", "week 1 09:00"]).map(function (line) {
      var part = line.split(" "), hour = (part[2] || "").split(":").map(Number), n = Number(part[1]);
      if (part[0] === "in") return { text: spanText(n, T), at: new Date(now.getTime() + n * 60000) };
      var ahead = part[0] === "day" ? n : (n - now.getDay() + 7) % 7 || 7;
      var at = atHour(ahead, hour[0], hour[1]), name = at.toLocaleDateString(T.lang || undefined, { weekday: "long" });
      return { text: ahead === 0 ? hour[0] >= 19 ? T.sn_tonight : T.group_today : ahead === 1 ? T.sn_tomorrow : (T.sn_day || "{day}").replace("{day}", name), at: at };
    }).filter(function (one) {
      if (one.at.getTime() < now.getTime() + 60000 || taken.indexOf(one.at.getTime()) >= 0) return false;
      taken.push(one.at.getTime());
      return true;
    });
    return times.map(function (one) {
      return { text: one.text, icon: "clock", hint: clock(one.at), run: function () { run(one.at); } };
    }).concat(words.forever ? [{ text: words.forever, icon: "pause", run: function () { run(null); } }] : [], [null, { text: T.sn_pick || "Choose…", icon: "clock", run: function () { pickTime(words, run); } }]);
  }
  function spanText(minutes, T) {
    var n = minutes % 1440 === 0 ? [minutes / 1440, "day"] : minutes % 60 === 0 ? [minutes / 60, "hour"] : [minutes, "minute"];
    if (minutes === 60 && T.sn_hour) return T.sn_hour;
    return new Intl.RelativeTimeFormat(T.lang || undefined, { numeric: "always" }).format(n[0], n[1]);
  }
  function pickTime(words, run) {
    var dialog = document.createElement("dialog"), form = document.createElement("form"), field = document.createElement("input");
    var head = document.createElement("h3"), foot = document.createElement("div"), stop = document.createElement("button"), ok = document.createElement("button");
    var local = function (d) { return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
    dialog.className = "worker-dialog sn-dialog";
    head.textContent = words.title;
    head.id = "sn-title";
    dialog.setAttribute("aria-labelledby", head.id);
    field.type = "datetime-local";
    field.required = true;
    field.min = local(new Date(Date.now() + 60000));
    field.value = local(atHour(1, 9));
    field.setAttribute("aria-label", head.textContent);
    foot.className = "worker-dialog-actions";
    stop.type = "button"; stop.className = "btn ghost"; stop.textContent = words.cancel;
    ok.type = "submit"; ok.className = "btn"; ok.textContent = words.ok;
    stop.addEventListener("click", function () { dialog.close(); });
    form.addEventListener("submit", function (ev) { ev.preventDefault(); var at = new Date(field.value); dialog.close(); run(at); });
    dialog.addEventListener("close", function () { dialog.remove(); });
    foot.append(stop, ok);
    form.append(head, field, foot);
    dialog.appendChild(form);
    document.body.appendChild(dialog);
    dialog.showModal();
  }

  window.HuoThreads = {
    start: start, listLabels: listLabels, remove: deleteWithUndo, rename: renameInPlace, undoBar: showUndoBar, askWorkers: askCancelWorkers,
    nameAgain: nameAgain, soonItems: soonItems, repeatOf: repeatOf
  };
  // On the chat its own script starts the list, with what is open. Everywhere else nothing is, and its rows are plain links.
  if (!document.querySelector("[data-chat-root]")) {
    start({ csrf: token(), T: words(), labels: listLabels(words()), onNew: function () { location.href = "/chat"; } });
  }
})();
