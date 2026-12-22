// Local model chat: talks to a local llama-server model through Baton (/api/chat/<model>),
// persists threads in SQLite (/api/chat-threads) so desktop & phone stay in sync,
// and supports copy, regenerate, edit & resend, and sticky auto-scroll.
(function () {
  var root = document.querySelector("[data-chat]");
  if (!root || !root.querySelector("[data-form]")) return;
  var T = JSON.parse(document.getElementById("chat-strings").textContent);
  var bootEl = document.getElementById("chat-bootstrap");
  var boot = bootEl ? JSON.parse(bootEl.textContent) : {};
  var csrf = root.dataset.csrf;
  var log = root.querySelector("[data-log]"), empty = root.querySelector("[data-empty]");
  var form = root.querySelector("[data-form]"), text = root.querySelector("[data-text]");
  var send = root.querySelector("[data-send]"), modelSel = root.querySelector("[data-model]");
  var effortSel = root.querySelector("[data-effort]"), off = root.querySelector("[data-off]");
  var offText = root.querySelector("[data-off-text]"), startForm = root.querySelector("[data-start-form]");
  var scrollBtn = root.querySelector("[data-scroll-bottom]");
  var scrollEl = root.querySelector("[data-chat-scroll]");
  var presetSel = root.querySelector("[data-preset]");
  var customSys = root.querySelector("[data-custom-system]");
  var ctxMeter = root.querySelector("[data-ctx-meter]");
  var ctxText = root.querySelector("[data-ctx-text]");
  var ctxFill = root.querySelector("[data-ctx-fill]");
  var harnessRadios = root.querySelectorAll("[data-harness-mode]");
  var harnessFolderWrap = root.querySelector("[data-harness-folder-wrap]");
  var harnessFolderSel = root.querySelector("[data-harness-folder]");
  // The local AI's own folder: its commands may get internet, per conversation (off by default).
  var harnessWebSel = root.querySelector("[data-harness-web]");
  var harnessWarn = root.querySelector("[data-harness-warn]");
  var messages = [], threadId = "", busy = null, activeRunId = "", lastUsedTokens = 0;

  var BC = window.BatonChat;
  var mkEl = BC.el, selectedLabel = BC.selectedLabel, shortFolder = BC.shortFolder;
  var attachCopyButton = BC.attachCopyButton, createAssistantBubble = BC.createAssistantBubble;
  var scroller = BC.createScroller(scrollBtn, scrollEl);
  document.addEventListener("huo:grew", function () { scroller.follow(false); });      // HX-63: a visual got its height
  // What is typed here survives a reload and follows the conversation (GN-107).
  var drafts = window.BatonDrafts ? window.BatonDrafts.field(text, { before: form }) : { switchTo: function () {}, rekey: function () {}, drop: function () {} };
  function draftKey(id) { return "chat:local:" + (id || "new"); }
  var attachments = BC.createAttachments(root, text, {
    csrf: csrf, T: T,
    // A local model's context is known, so a document's chip can say how much of it it takes.
    contextLimit: function () { var o = option(); return o ? parseInt(o.dataset.ctx || "0", 10) : 0; }
  });
  window.HuoAttach = attachments;      // HX-53: the "@" menu adds conversations
  var sentDocs = [];   // put back in the composer if the message could not be sent

  // ------------------------------------------------------------ queue
  // Messages written while the model works (CH-13). This chat keeps its
  // conversation in the page, so the queue lives here too (a reload loses it,
  // as it loses the reply in progress). "Send now" hands a message to the
  // running tool loop, which reads it before its next round; without tools
  // there is no loop to join, so the reply stops and this message is sent.
  var queue = [], steering = [], queueHeld = false, sendNext = null, queueSeq = 0;
  var lastOutcome = "ok";          // how the last reply ended: ok | stopped | failed
  var QUEUE_MAX = 10;
  var queueBox = root.querySelector("[data-queue]");
  function hasDraft() { return !!(attachments.words(text.value.trim()) || attachments.list().length || attachments.docs().length); }
  function syncSend() {
    BC.setSendState(send, !busy ? "send" : hasDraft() ? "queue" : "stop", T);
  }
  function clearQueue() {
    queue = []; steering = []; sendNext = null; queueHeld = false;
    renderQueue();
  }
  function renderQueue() {
    if (!queueBox) return;
    queueBox.replaceChildren();
    var all = steering.concat(queue);
    queueBox.hidden = !all.length;
    if (!all.length) return;
    queueBox.classList.toggle("is-held", queueHeld && !busy);
    queueBox.appendChild(mkEl("div", "cc-queue-head", queueHeld && !busy ? T.queue_held : T.queue_title));
    all.forEach(function (item) {
      var row = mkEl("div", "cc-queue-item" + (steering.indexOf(item) >= 0 ? " is-steering" : ""));
      var bodyEl = mkEl("div", "cc-queue-text", item.text || "");
      var extra = item.images.length + item.docs.length;
      if (extra) bodyEl.appendChild(mkEl("span", "cc-queue-more", " " + T.queue_images.replace("%s", extra)));
      row.appendChild(bodyEl);
      var actions = mkEl("div", "cc-queue-actions");
      if (steering.indexOf(item) >= 0) {
        actions.appendChild(mkEl("span", "cc-queue-note", T.queue_steering));
      } else {
        var now = mkEl("button", "btn ghost small cc-queue-now", T.queue_now);
        now.type = "button";
        now.title = T.queue_now_help || "";
        now.addEventListener("click", function () { sendNow(item); });
        actions.appendChild(now);
        // Images cannot go back into the composer, so a message with them is not edited.
        if (!item.images.length) {
          var edit = mkEl("button", "btn ghost small", T.queue_edit);
          edit.type = "button";
          edit.addEventListener("click", function () {
            take(item);
            text.value = item.text + (text.value.trim() ? "\n" + text.value : "");
            if (item.docs.length) attachments.setDocs(item.docs);
            autosize(); syncSend(); text.focus();
          });
          actions.appendChild(edit);
        }
        var remove = mkEl("button", "btn ghost small", T.queue_remove);
        remove.type = "button";
        remove.addEventListener("click", function () { take(item); });
        actions.appendChild(remove);
      }
      row.appendChild(actions);
      queueBox.appendChild(row);
    });
  }
  function take(item) {
    queue = queue.filter(function (x) { return x !== item; });
    if (!queue.length && !steering.length) queueHeld = false;
    renderQueue();
  }
  // The message as ask() would send it: the documents' text goes inside it.
  function draftItem() {
    var content = attachments.words(text.value.trim()), imgs = attachments.list(), docs = attachments.docs();
    if ((!content && !imgs.length && !docs.length) || attachments.busy()) return null;
    var full = [content].concat(docs.map(BC.documentBlock)).filter(Boolean).join("\n\n");
    if (full.length > 190000) { setStatus(T.doc_too_much); return null; }
    return { id: "q" + (++queueSeq), text: content, full: full, images: imgs, docs: docs };
  }
  function enqueue() {
    if (window.HuoMore && window.HuoMore.holds()) return;
    if (queue.length + steering.length >= QUEUE_MAX) { setStatus(T.queue_full); return; }
    var item = draftItem();
    if (!item) return;
    queue.push(item);
    text.value = "";
    attachments.clear();
    autosize(); syncSend(); renderQueue();
  }
  function deliver(item) {
    queueHeld = false;
    sentDocs = item.docs;
    messages.push({ role: "user", content: item.full, images: item.images });
    renderQueue();
    renderAll();
    streamReply(item.text);
  }
  function sendNow(item) {
    take(item);
    if (!busy) { deliver(item); return; }
    // Text only: the loop reads it at its next round, and the turn goes on.
    if (activeRunId && !item.images.length && !item.docs.length) {
      var rid = activeRunId;
      steering.push(item);
      renderQueue();
      api("/api/chat-harness/" + encodeURIComponent(rid) + "/steer", "POST", { id: item.id, text: item.full })
        .catch(function () {
          // The turn ended in between: send it as the next message instead.
          if (steering.indexOf(item) < 0) return;
          steering = steering.filter(function (x) { return x !== item; });
          if (busy) { sendNext = item; abortActive(); }
          else deliver(item);
        });
      return;
    }
    sendNext = item;
    abortActive();
  }
  // A reply ended. Steered messages the loop never read go back to the front;
  // then the next message is sent, unless the reply was stopped or failed.
  function afterTurn() {
    if (steering.length) { queue = steering.concat(queue); steering = []; }
    if (sendNext) { var next = sendNext; sendNext = null; deliver(next); return; }
    if (queue.length && lastOutcome === "ok" && !queueHeld) { deliver(queue.shift()); return; }
    if (queue.length) queueHeld = true;
    renderQueue();
  }
  // The owner's notes start a local conversation as part of its system message (CH-09).
  var notes = BC.createNotes({ csrf: csrf, T: T, onChange: function () { if (composer) composer.sync(); updateContextMeter(); } });
  function notesFolder() { return harnessOn() && harnessFolderSel ? harnessFolderSel.value : ""; }
  var notesFor = null;
  function syncNotes() {
    var key = notesFolder();
    if (key !== notesFor) { notesFor = key; notes.refresh(key); }
  }
  // The owner can clear a plan that no longer applies; the model is told the plan at each turn.
  // If the save fails (it used to fail silently after a restart), the plan comes back and the page says so.
  var planView = BC.createPlanView(root.querySelector("[data-plan]"), T, {
    onClear: function () {
      if (busy) { setStatus(T.plan_clear_busy); return; }
      var before = planView.get();
      planView.set([]);
      persistThread(true).catch(function () {
        planView.set(before);
        setStatus(T.plan_clear_failed);
      });
    }
  });
  function localAiOn() {
    var opt = harnessOn() && harnessFolderSel && harnessFolderSel.options[harnessFolderSel.selectedIndex];
    return !!(opt && opt.value && opt.hasAttribute("data-local-ai"));
  }
  function webOn() { return localAiOn() && !!(harnessWebSel && harnessWebSel.value === "on"); }

  var header = BC.initHeader({
    root: root,
    csrf: csrf,
    labels: {
      newChat: T.new_chat,
      untitled: T.untitled,
      rename: T.rename,
      deleted: T.deleted,
      undo: T.undo,
      deleteFailed: T.delete_failed,
      renameFailed: T.rename_failed,
      renameLabel: T.rename_label
    },
    onAfterRename: function () { sidebar.refresh(threadId); },
    onAfterDelete: function () { drafts.drop(); startNew(); sidebar.refresh(""); }
  });

  try { var eff = localStorage.getItem("baton-chat-effort"); if (eff && effortSel.querySelector('option[value="' + CSS.escape(eff) + '"]')) effortSel.value = eff; } catch (e) {}
  if (harnessFolderSel) {
    try {
      var savedFolder = localStorage.getItem("baton-chat-harness-folder");
      if (savedFolder && !harnessFolderSel.value && harnessFolderSel.querySelector('option[value="' + CSS.escape(savedFolder) + '"]')) {
        harnessFolderSel.value = savedFolder;
      }
    } catch (e) {}
  }
  if (presetSel) {
    try {
      var savedPreset = localStorage.getItem("baton-chat-preset") || "";
      if (presetSel.querySelector('option[value="' + CSS.escape(savedPreset) + '"]')) presetSel.value = savedPreset;
      if (customSys) customSys.value = localStorage.getItem("baton-chat-custom-sys") || "";
    } catch (e) {}
  }
  // See the loop (CH-12): with tools on, each round is described as it happens.
  // Only shown while it streams; it is not saved with the conversation.
  var loopOn = false;
  try { loopOn = localStorage.getItem("baton-chat-loop") === "1"; } catch (e) {}
  function setLoop(on) {
    loopOn = !!on;
    try { localStorage.setItem("baton-chat-loop", loopOn ? "1" : "0"); } catch (e) {}
  }
  function harnessOn() {
    var onRadio = root.querySelector('[data-harness-mode][value="on"]');
    return !!(onRadio && onRadio.checked);
  }
  function syncHeaderContext() {
    if (!harnessOn() || !harnessFolderSel || !harnessFolderSel.value) {
      header.setContext("", "");
      return;
    }
    var opt = harnessFolderSel.options[harnessFolderSel.selectedIndex];
    var label = (opt && (opt.dataset.label || opt.textContent)) || harnessFolderSel.value;
    var branch = (opt && opt.dataset.branch) || "";
    header.setContext(label, branch);
  }
  function syncHarnessUi() {
    var on = harnessOn();
    syncNotes();
    if (harnessFolderWrap) harnessFolderWrap.hidden = !on;
    syncHeaderContext();
    if (!harnessWarn) return;
    if (!on) {
      harnessWarn.hidden = true;
      harnessWarn.classList.remove("is-abliterated");
      return;
    }
    var folderOpt = harnessFolderSel && harnessFolderSel.options[harnessFolderSel.selectedIndex];
    var hasFolder = !!(harnessFolderSel && harnessFolderSel.value);
    var folderText = folderOpt ? folderOpt.textContent : (harnessFolderSel ? harnessFolderSel.value : "");
    var msg = !hasFolder ? (T.lh_warn || "")
      : (localAiOn() && T.lh_warn_local_ai ? T.lh_warn_local_ai : (T.lh_warn_folder || "")).replace("{folder}", folderText);
    var o = option();
    var ablit = !!(o && o.dataset.abliterated === "1");
    if (ablit && T.lh_warn_abliterated) msg += " " + T.lh_warn_abliterated;
    harnessWarn.textContent = msg;
    harnessWarn.classList.toggle("is-abliterated", ablit);
    harnessWarn.hidden = !msg;
  }
  function syncPresetUi() {
    if (customSys && presetSel) customSys.hidden = presetSel.value !== "custom";
  }
  function currentSystemPrompt() {
    if (!presetSel || !presetSel.value) return "";
    if (presetSel.value === "custom") return customSys ? customSys.value.trim() : "";
    return (T.presets && T.presets[presetSel.value]) || "";
  }
  syncPresetUi();
  syncHarnessUi();

  var formatTok = BC.formatTokens;
  function updateContextMeter() {
    if (!ctxMeter || !ctxText || !ctxFill) return;
    var o = option();
    var limit = o ? parseInt(o.dataset.ctx || "0", 10) : 0;
    if (!limit || (!messages.length && !lastUsedTokens)) {
      ctxMeter.hidden = true;
      return;
    }
    var approx = Math.round(
      (currentSystemPrompt().length + notes.block().length + sinceFresh().reduce(function (acc, m) {
        return acc + (m.content || "").length + (m.reasoning || "").length;
      }, 0)) / 4
    );
    var used = lastUsedTokens > 0 ? Math.max(lastUsedTokens, approx) : approx;
    var pct = Math.min(100, Math.round((used / limit) * 100));
    ctxMeter.hidden = false;
    ctxMeter.classList.toggle("is-warn", pct >= 75 && pct < 90);
    ctxMeter.classList.toggle("is-bad", pct >= 90);
    ctxText.textContent = (T.ctx_label || "Context") + ": " + formatTok(used) + " / " + formatTok(limit) + " · " + pct + "%";
    ctxFill.style.width = pct + "%";
  }

  function api(path, method, body) {
    return fetch(path, {
      method: method || "POST",
      headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
      body: body != null ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var e = new Error(j.detail || "HTTP " + r.status); e.status = r.status; throw e; }
        return j;
      });
    });
  }

  // `strict`: the caller handles a failed save (the plan's Clear button); otherwise it is ignored.
  function persistThread(strict) {
    if (!messages.length) return Promise.resolve();
    var payload = {
      replace: messages.map(function (m) {
        return { role: m.role, content: m.content || "", reasoning: m.reasoning || "", meta: m.meta || "", tools: m.tools || [] };
      }),
      model: modelSel.value,
      effort: effortSel.value,
      plan: planView.get()
    };
    if (threadId) {
      var saved = api("/api/chat-threads/" + encodeURIComponent(threadId) + "/messages", "POST", payload)
        .then(function (updated) {
          header.setThread(threadId, updated && updated.title ? updated.title : undefined);
          sidebar.refresh(threadId);
        });
      return strict ? saved : saved.catch(function () {});
    }
    return api("/api/chat-threads", "POST", {
      agent: "local", model: modelSel.value, effort: effortSel.value
    }).then(function (th) {
      threadId = th.id;
      drafts.rekey(draftKey(threadId));
      header.setThread(threadId, th.title || "");
      history.replaceState(null, "", "/chat?agent=local&thread=" + encodeURIComponent(threadId));
      return api("/api/chat-threads/" + encodeURIComponent(threadId) + "/messages", "POST", payload);
    }).then(function (updated) {
      if (updated && updated.title) header.setTitle(updated.title);
      sidebar.refresh(threadId);
    }).catch(function () {});
  }

  function abortActive() {
    if (activeRunId) {
      var rid = activeRunId;
      activeRunId = "";
      api("/api/chat-harness/" + encodeURIComponent(rid) + "/cancel", "POST", {}).catch(function () {});
    }
    if (busy) busy.abort();
  }

  function loadThread(id) {
    if (!id) return;
    clearQueue();
    abortActive();
    fetch("/api/chat-threads/" + encodeURIComponent(id), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (th) {
        if (!th) return;
        applyThread(th);
      }).catch(function () {});
  }

  function applyThread(th) {
    threadId = th.id || "";
    drafts.switchTo(draftKey(threadId));
    lastUsedTokens = 0;
    header.setThread(threadId, th.title || "");
    if (th.model && modelSel.querySelector('option[value="' + CSS.escape(th.model) + '"]')) {
      modelSel.value = th.model;
    }
    if (th.effort && effortSel.querySelector('option[value="' + CSS.escape(th.effort) + '"]')) {
      effortSel.value = th.effort;
    }
    messages = (th.messages || []).map(function (m) {
      return { role: m.role, content: m.content || "", reasoning: m.reasoning || "", meta: m.meta || "", tools: m.tools || [] };
    });
    sidebar.setActive(threadId);
    planView.set(th.plan);
    if (harnessWebSel) harnessWebSel.value = "";   // internet in commands is turned on per conversation
    renderAll();
    showState();
    syncHarnessUi();
    updateContextMeter();
    if (composer) composer.sync();
    history.replaceState(null, "", "/chat?agent=local&thread=" + encodeURIComponent(threadId));
    scroller.follow(true);
    document.dispatchEvent(new CustomEvent("huo:thread", { detail: { id: threadId } }));      // chat-find.js
    if (window.HuoOutbox) window.HuoOutbox.here(draftKey(threadId), ask);
  }

  function startNew() {
    if (window.HuoOutbox) window.HuoOutbox.leave();
    clearQueue();
    abortActive();
    threadId = "";
    document.dispatchEvent(new CustomEvent("huo:thread", { detail: { id: "" } }));
    drafts.switchTo(draftKey(""));
    lastUsedTokens = 0;
    attachments.clear();
    header.setThread("", "");
    messages = [];
    planView.set([]);
    if (harnessWebSel) harnessWebSel.value = "";   // a new conversation's commands start offline
    sidebar.setActive("");
    renderAll();
    updateContextMeter();
    if (composer) composer.sync();
    history.replaceState(null, "", "/chat?model=" + encodeURIComponent(modelSel.value));
    text.focus();
  }

  var sidebar = window.BatonChat.initSidebar({
    csrf: csrf,
    agent: "local",
    activeId: (boot.active_thread && boot.active_thread.id) || "",
    initialThreads: boot.threads || [],
    T: T,
    labels: {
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
      stateRunning: T.state_running, stateApproval: T.state_approval, stateFailed: T.state_failed, stateQuestion: T.state_question, stateLimit: T.state_limit, stateUnread: T.state_unread, markUnread: T.mark_unread,
      timeNow: T.time_now, timeMin: T.time_min, timeHour: T.time_hour, timeDay: T.time_day
    },
    onNew: startNew,
    onSelect: function (th) { loadThread(th.id); },
    onRenamedActive: function (title) { header.setTitle(title); },
    onActiveMeta: function (th) { if (th && th.title) header.setTitle(th.title); },
    onDeletedActive: function () { drafts.drop(); startNew(); }
  });

  // ----------------------------------------------------------- messages & tools
  var statusTextEl = root.querySelector("[data-status-text]");
  function setStatus(liveMsg) {
    if (statusTextEl) {
      statusTextEl.textContent = liveMsg || T.kbd_hint || "";
      // The keys hint only shows while typing on a keyboard (CSS); live status always shows.
      statusTextEl.classList.toggle("is-hint", !liveMsg);
    }
  }

  function lastOwnBubble() {
    var own = log.querySelectorAll(".msg-user");
    return own.length ? own[own.length - 1] : null;
  }
  function bubble(role, idx) {
    var el;
    if (role === "assistant") {
      var b = createAssistantBubble(T);
      el = b.el;
      el._bubble = b;
    } else {
      el = mkEl("article", "msg msg-user");
      el.innerHTML = '<div class="msg-body"></div><p class="msg-meta muted small msg-user-meta"></p>';
      if (typeof idx === "number") attachUserActions(el, idx);
    }
    log.appendChild(el);
    empty.hidden = true;
    return el;
  }

  function attachUserActions(el, idx) {
    var meta = el.querySelector(".msg-user-meta");
    if (!meta) return;
    meta.innerHTML = "";
    var edit = document.createElement("button");
    edit.type = "button";
    edit.textContent = T.edit;
    edit.addEventListener("click", function () {
      if (busy) return;
      var msg = messages[idx];
      if (!msg) return;
      // Back to the composer as it was written: the text, and its documents as chips.
      var written = BC.splitDocuments(msg.content);
      text.value = written.text;
      attachments.setDocs(written.docs);
      messages = messages.slice(0, idx);
      lastUsedTokens = 0;
      renderAll();
      updateContextMeter();
      persistThread();
      autosize();
      text.focus();
    });
    meta.appendChild(edit);
  }

  function fill(el, m, isLastAssistant) {
    var b = el._bubble;
    if (m.reasoning) {
      b.think.hidden = false;
      if (m.thinkSec) {
        b.thinkSummary.textContent = (T.thought_for || "Thought for {s}s").replace("{s}", String(m.thinkSec));
      }
      b.thinkText.textContent = m.reasoning;
    }
    // A line the model wrote as a proposed note becomes a card, not text.
    if (m.trace) BC.renderLoop(b, m.trace, T);
    var parts = notes.split(m.content || "");
    var streaming = m.meta === T.thinking || m.meta === T.writing || m.meta === T.lh_running_tools || m.meta === T.lh_waiting_perm;
    BC.drawMd(b.body, parts.text, streaming);
    notes.renderProposals(b.body, parts.proposals);
    b.metaText.textContent = m.meta || "";
    b.meta.querySelectorAll("button").forEach(function (btn) { btn.remove(); });
    if (!streaming && m.content) {
      attachCopyButton(b.meta, function () { return m.content; }, T);
      BC.attachQuoteButton(b.meta, function () { return m.content; }, T);
    }
    if (!streaming && isLastAssistant && !busy && ready()) {
      var regen = document.createElement("button");
      regen.type = "button";
      regen.textContent = T.regenerate;
      regen.addEventListener("click", function () {
        if (busy || !messages.length) return;
        if (messages[messages.length - 1].role === "assistant") messages.pop();
        if (!messages.length || messages[messages.length - 1].role !== "user") return;
        renderAll();
        streamReply();
      });
      b.meta.appendChild(regen);
    }
  }

  function renderAll() {
    log.querySelectorAll(".msg, .fresh-line").forEach(function (el) { el.remove(); });
    messages.forEach(function (m, idx) {
      if (m.role === "system") { if (m.meta === "fresh" && window.HuoFresh) window.HuoFresh.mark(); return; }
      var el = bubble(m.role, idx);
      if (m.role === "assistant") {
        if ((m.tools && m.tools.length) || (m.notices && m.notices.length)) {
          var view = BC.createToolsView(el._bubble.tools, { T: T });
          (m.tools || []).forEach(function (ev) { view.onTool(ev); });
          (m.notices || []).forEach(function (nt) { view.onNotice(nt); });
        }
        fill(el, m, idx === messages.length - 1);
      } else {
        if (m.images && m.images.length) attachments.renderThumbs(el.querySelector(".msg-body"), m.images);
        // A document is shown as a chip, not as pages of its text.
        var shown = BC.splitDocuments(m.content);
        attachments.renderDocs(el.querySelector(".msg-body"), shown.docs);
        if (shown.text) {
          var p = document.createElement("span");
          p.textContent = shown.text;
          BC.foldNotes(p, shown.text);
          el.querySelector(".msg-body").appendChild(p);
          BC.foldLong(el.querySelector(".msg-body"), shown.text, T);
        }
      }
    });
    empty.hidden = messages.length > 0;
  }

  function number(x, digits) {
    return Number(x).toLocaleString(T.lang, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  // ---------------------------------------------------------- the model
  function option() { return modelSel.options[modelSel.selectedIndex]; }
  function ready() { var s = option().dataset.status; return s === "running" || s === "external"; }
  function showState() {
    var o = option(), s = o.dataset.status, name = o.dataset.name;
    var waiting = s === "loading";
    off.hidden = ready();
    offText.textContent = (waiting ? T.loading : s === "port_busy" ? T.busy : T.off).replace("{name}", name);
    startForm.hidden = waiting || s === "port_busy";
    startForm.action = "/models/" + encodeURIComponent(o.value) + "/start";
    send.disabled = !ready() && !busy;
    text.disabled = !ready();
    updateContextMeter();
  }
  var modelCheck = false;
  var lastModels = "", idleChecks = 0;
  function refresh() {
    if (busy || document.hidden || modelCheck) return;
    modelCheck = true;
    var controller = new AbortController();
    var timeout = setTimeout(function () { controller.abort(); }, 12000);
    fetch("/api/models", { cache: "no-store", signal: controller.signal })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (view) {
        if (!view) return;
        var signature = JSON.stringify(view.models.map(function (m) {
          return [m.id, m.status, m.ctx, m.abliterated, m.uses_gpu];
        }));
        idleChecks = signature === lastModels ? idleChecks + 1 : 0;
        lastModels = signature;
        view.models.forEach(function (m) {
          var o = modelSel.querySelector('option[value="' + CSS.escape(m.id) + '"]');
          if (o) {
            o.dataset.status = m.status;
            o.dataset.ctx = m.ctx || 0;
            o.dataset.abliterated = m.abliterated ? "1" : "0";
            o.textContent = (m.uses_gpu ? "● " : "") + (o.dataset.name || m.name);
          }
        });
        showState();
        syncHarnessUi();
      })
      .catch(function () { idleChecks = 0; })
      .finally(function () {
        clearTimeout(timeout);
        modelCheck = false;
        scheduleModels();
      });
  }
  function setBusy(on) {
    document.dispatchEvent(new CustomEvent("huo:busy", { detail: !!on }));         // HX-82
    syncSend();
    modelSel.disabled = on;
    harnessRadios.forEach(function (r) { r.disabled = on; });
    if (harnessFolderSel) harnessFolderSel.disabled = on;
    if (harnessWebSel) harnessWebSel.disabled = on;
    showState();
  }

  // HX-83: what the model gets of the conversation: what was said since he started over in it.
  function sinceFresh() {
    for (var i = messages.length - 1; i >= 0; i--) if (messages[i].meta === "fresh" && messages[i].role === "system") return messages.slice(i + 1);
    return messages;
  }
  function buildPayloadMessages() {
    var out = [];
    var sys = [currentSystemPrompt(), notes.block()].filter(Boolean).join("\n\n");
    if (sys) out.push({ role: "system", content: sys });
    sinceFresh().forEach(function (x) {
      if (x.role === "user" && x.images && x.images.length) {
        var parts = [];
        if (x.content) parts.push({ type: "text", text: x.content });
        x.images.forEach(function (url) { parts.push({ type: "image_url", image_url: { url: url } }); });
        out.push({ role: "user", content: parts });
      } else {
        out.push({ role: x.role, content: x.content || "" });
      }
    });
    return out;
  }

  // --------------------------------------------------------------- send
  async function streamHarnessReply(restoreOnFail) {
    var m = { role: "assistant", content: "", reasoning: "", meta: T.thinking, tools: [], notices: [],
              trace: loopOn ? [] : null };
    var el = bubble("assistant");
    var thinkTimer = el._bubble.thinkTimer;
    var toolsView = BC.createToolsView(el._bubble.tools, { T: T });
    fill(el, m, false);
    scroller.sent(lastOwnBubble(), lastOwnBubble);      // TL-11: the answer read from its top
    busy = new AbortController();
    activeRunId = "";
    setBusy(true);
    setStatus(T.thinking);
    var timings = null, rounds = 1, gone = false, failed = false, queued = false, done = false;

    function splitForUser(said) {
      var sec = thinkTimer.stop();
      if (sec) m.thinkSec = sec;
      toolsView.clear();
      m.meta = "";
      if (m.content || m.reasoning || m.tools.length || m.notices.length) messages.push(m);
      messages.push({ role: "user", content: said });
      renderAll();
      m = { role: "assistant", content: "", reasoning: "", meta: T.thinking, tools: [], notices: [],
            trace: m.trace ? [] : null };
      el = bubble("assistant");
      thinkTimer = el._bubble.thinkTimer;
      toolsView = BC.createToolsView(el._bubble.tools, { T: T });
      fill(el, m, false);
      setStatus(T.thinking);
      scroller.sent(lastOwnBubble(), lastOwnBubble);
    }

    function schedulePaint() {
      if (queued || done) return;
      queued = true;
      requestAnimationFrame(function () {
        queued = false;
        if (done) return;
        fill(el, m, false);
        scroller.follow(false);
      });
    }

    try {
      var r = await fetch("/api/chat/" + encodeURIComponent(modelSel.value) + "/harness", {
        method: "POST", signal: busy.signal,
        headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
        body: JSON.stringify({
          messages: buildPayloadMessages(),
          reasoning_effort: effortSel.value,
          folder: harnessFolderSel ? harnessFolderSel.value : "",
          plan: planView.get(),     // a turn starts without it on the server: the model keeps it true
          open_web: webOn(),        // only counts in the local AI's own folder (checked by the server)
          trace: !!m.trace
        })
      });
      if (!r.ok) {
        var detail = "";
        try { detail = (await r.json()).detail; } catch (e) {}
        throw new Error(detail || "HTTP " + r.status);
      }
      var reader = r.body.getReader(), dec = new TextDecoder(), buf = "", problem = "";
      for (;;) {
        var part = await reader.read();
        if (part.done) break;
        buf += dec.decode(part.value, { stream: true });
        var events = buf.split("\n\n");
        buf = events.pop();
        events.forEach(function (ev) {
          ev.split("\n").forEach(function (line) {
            if (line.indexOf("data:") !== 0) return;
            var data = line.slice(5).trim(), j;
            if (!data || data === "[DONE]") return;
            try { j = JSON.parse(data); } catch (e) { return; }
            if (j.type === "run" && j.run_id) {
              activeRunId = j.run_id;
            } else if (j.type === "user") {
              // A "Send now" message joined the loop (CH-13): what the model said so far
              // stays as its own answer, then his message, then the rest of the turn.
              steering = steering.filter(function (x) { return x.id !== j.id; });
              splitForUser(j.text || "");
              renderQueue();
            } else if (j.type === "thought") {
              thinkTimer.start();
              m.reasoning += j.text || "";
              m.meta = T.thinking;
              setStatus(T.thinking);
              schedulePaint();
            } else if (j.type === "text") {
              var sec = thinkTimer.stop();
              if (sec) m.thinkSec = sec;
              m.content += j.text || "";
              m.meta = T.writing;
              setStatus(T.writing);
              schedulePaint();
            } else if (j.type === "tool") {
              var sec2 = thinkTimer.stop();
              if (sec2) m.thinkSec = sec2;
              toolsView.onTool(j, m.tools);
              m.meta = j.status === "in_progress" ? (T.lh_running_tools || T.thinking) : T.thinking;
              setStatus(m.meta);
              schedulePaint();
            } else if (j.type === "trace" && m.trace) {
              m.trace.push(j);
              schedulePaint();
            } else if (j.type === "plan") {
              planView.set(j.entries);
            } else if (j.type === "permission") {
              var sec3 = thinkTimer.stop();
              if (sec3) m.thinkSec = sec3;
              var runId = j.run_id || activeRunId;
              toolsView.onPermission(j, function (allow) {
                return api("/api/chat-harness/" + encodeURIComponent(runId) + "/permission", "POST", { id: j.id, allow: allow });
              });
              m.meta = T.lh_waiting_perm || T.thinking;
              setStatus((T.lh_waiting_perm || T.perm_title) + (matchMedia("(pointer: coarse)").matches ? "" : " · " + (T.perm_keys || "1 / 2")));
              fill(el, m, false);
              scroller.follow(true);
            } else if (j.type === "step") {
              // A step for the owner (CH-06): the harness waits for Done or Skip; nothing runs.
              var sec4 = thinkTimer.stop();
              if (sec4) m.thinkSec = sec4;
              var stepRun = j.run_id || activeRunId;
              toolsView.onStep(j, function (outcome) {
                return api("/api/chat-harness/" + encodeURIComponent(stepRun) + "/step", "POST", { id: j.id, outcome: outcome });
              });
              m.meta = T.step_waiting;
              setStatus(T.step_waiting);
              fill(el, m, false);
              scroller.follow(true);
            } else if (j.type === "step_done") {
              toolsView.settleStep(j.id, j.outcome);
              m.meta = T.thinking;
              setStatus(m.meta);
              schedulePaint();
            } else if (j.type === "permission_done") {
              toolsView.settlePerm(j.id, j.outcome);
              m.meta = T.lh_running_tools || T.thinking;
              setStatus(m.meta);
              schedulePaint();
            } else if (j.type === "timings" && j.timings) {
              timings = j.timings;
              var liveUsed = (j.timings.prompt_n || 0) + (j.timings.predicted_n || 0);
              if (liveUsed > 0) { lastUsedTokens = liveUsed; updateContextMeter(); }
            } else if (j.type === "notice" && j.text) {
              toolsView.onNotice(j.text, m.notices);
              scroller.follow(false);
            } else if (j.type === "done") {
              if (j.timings) timings = j.timings;
              if (j.rounds) rounds = j.rounds;
            } else if (j.type === "error") {
              problem = j.message || "Harness error";
            }
          });
        });
        if (problem) throw new Error(problem);
      }
      if (timings) {
        var usedN = (timings.prompt_n || 0) + (timings.predicted_n || 0);
        if (usedN > 0) lastUsedTokens = usedN;
      }
      var metaParts = [];
      if (rounds > 1 && T.lh_rounds) metaParts.push(T.lh_rounds.replace("{n}", String(rounds)));
      if (timings) metaParts.push(number(timings.predicted_n, 0) + " tokens · " + number(timings.predicted_per_second, 1) + " tok/s");
      m.meta = metaParts.join(" · ");
      lastOutcome = "ok";
    } catch (e) {
      if (e.name === "AbortError") { m.meta = T.stopped; lastOutcome = "stopped"; }
      else { failed = true; m.meta = T.error + " " + e.message; lastOutcome = "failed"; gone = !!window.HuoOutbox && window.HuoOutbox.lost(e); }
      // A tool cut off by Stop or an error never finishes: do not save it as still running.
      (m.tools || []).forEach(function (t) {
        if (t && (t.status === "in_progress" || t.status === "pending")) {
          t.status = "failed";
          t.output = (t.output ? t.output + "\n" : "") + (lastOutcome === "stopped" ? T.stopped : T.error);
        }
      });
    } finally {
      done = true;
      toolsView.clear();
      var finalS = thinkTimer.stop();
      if (finalS) m.thinkSec = finalS;
      busy = null;
      activeRunId = "";
      if (m.content || m.reasoning || (m.tools && m.tools.length) || (m.notices && m.notices.length)) {
        messages.push(m);
      } else if (failed && restoreOnFail != null) {
        messages.pop();
        text.value = restoreOnFail;
        attachments.setDocs(sentDocs);
        autosize();
        if (gone) setTimeout(function () { window.HuoOutbox.hold(draftKey(threadId), ask, attachments.docs().length); });          // HX-82
      }
      setBusy(false);
      if (window.HuoNotices) window.HuoNotices.away("done");       // HX-59
      setStatus("");
      renderAll();
      updateContextMeter();
      persistThread().then(function () { if (!failed && window.HuoMore) window.HuoMore.ended(threadId); });       // HX-60
      scroller.follow(false);
      text.focus();
    }
  }

  async function streamReply(restoreOnFail) {
    await (harnessOn() ? streamHarnessReply(restoreOnFail) : streamPlainReply(restoreOnFail));
    afterTurn();
  }

  async function streamPlainReply(restoreOnFail) {
    var m = { role: "assistant", content: "", reasoning: "", meta: T.thinking };
    var el = bubble("assistant");
    var thinkTimer = el._bubble.thinkTimer;
    fill(el, m, false);
    scroller.sent(lastOwnBubble(), lastOwnBubble);      // TL-11: the answer read from its top
    busy = new AbortController();
    setBusy(true);
    setStatus(T.thinking);
    var timings = null, failed = false, queued = false, done = false, gone = false;
    try {
      var r = await fetch("/api/chat/" + encodeURIComponent(modelSel.value), {
        method: "POST", signal: busy.signal,
        headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
        body: JSON.stringify({
          messages: buildPayloadMessages(),
          reasoning_effort: effortSel.value
        })
      });
      if (!r.ok) {
        var detail = "";
        try { detail = (await r.json()).detail; } catch (e) {}
        throw new Error(detail || "HTTP " + r.status);
      }
      var reader = r.body.getReader(), dec = new TextDecoder(), buf = "", problem = "";
      for (;;) {
        var part = await reader.read();
        if (part.done) break;
        buf += dec.decode(part.value, { stream: true });
        var events = buf.split("\n\n");
        buf = events.pop();
        events.forEach(function (ev) {
          ev.split("\n").forEach(function (line) {
            if (line.indexOf("data:") !== 0) return;
            var data = line.slice(5).trim(), j;
            if (!data || data === "[DONE]") return;
            try { j = JSON.parse(data); } catch (e) { return; }
            if (j.error) { problem = j.error.message || JSON.stringify(j.error); return; }
            var d = (j.choices && j.choices[0] && j.choices[0].delta) || {};
            if (d.reasoning_content) { thinkTimer.start(); m.reasoning += d.reasoning_content; }
            if (d.content) {
              var sec = thinkTimer.stop();
              if (sec) m.thinkSec = sec;
              m.content += d.content;
            }
            if (j.timings) timings = j.timings;
          });
        });
        if (problem) throw new Error(problem);
        if (!queued) {
          queued = true;
          requestAnimationFrame(function () {
            queued = false;
            if (done) return;
            m.meta = m.content ? T.writing : T.thinking;
            setStatus(m.meta);
            fill(el, m, false);
            scroller.follow(false);
          });
        }
      }
      if (timings) {
        var usedN = (timings.prompt_n || 0) + (timings.predicted_n || 0);
        if (usedN > 0) lastUsedTokens = usedN;
      }
      m.meta = timings ? number(timings.predicted_n, 0) + " tokens · " + number(timings.predicted_per_second, 1) + " tok/s" : "";
      lastOutcome = "ok";
    } catch (e) {
      if (e.name === "AbortError") { m.meta = T.stopped; lastOutcome = "stopped"; }
      else { failed = true; m.meta = T.error + " " + e.message; lastOutcome = "failed"; gone = !!window.HuoOutbox && window.HuoOutbox.lost(e); }
    } finally {
      done = true;
      var finalS = thinkTimer.stop();
      if (finalS) m.thinkSec = finalS;
      busy = null;
      if (m.content || m.reasoning) {
        messages.push(m);
      } else if (failed && restoreOnFail != null) {
        messages.pop();
        text.value = restoreOnFail;
        attachments.setDocs(sentDocs);
        autosize();
        if (gone) setTimeout(function () { window.HuoOutbox.hold(draftKey(threadId), ask, attachments.docs().length); });          // HX-82
      }
      setBusy(false);
      if (window.HuoNotices) window.HuoNotices.away("done");       // HX-59
      setStatus("");
      renderAll();
      updateContextMeter();
      persistThread().then(function () { if (!failed && window.HuoMore) window.HuoMore.ended(threadId); });       // HX-60
      scroller.follow(false);
      text.focus();
    }
  }

  async function ask() {
    if (window.HuoMore && window.HuoMore.holds()) return;
    var content = attachments.words(text.value.trim());
    var imgs = attachments.list();
    var docs = attachments.docs();
    if ((!content && !imgs.length && !docs.length) || busy || !ready() || attachments.busy()) return;
    sentDocs = docs;
    // The model receives the documents' text inside the message itself.
    var full = [content].concat(docs.map(BC.documentBlock)).filter(Boolean).join("\n\n");
    // One saved message holds 200,000 characters; past that the documents would be cut silently.
    if (full.length > 190000) { setStatus(T.doc_too_much); return; }
    if (window.HuoFresh && window.HuoFresh.armed()) {
      messages.push({ role: "system", content: "fresh", meta: "fresh" });
      window.HuoFresh.done();
      planView.set([]);
      lastUsedTokens = 0;
    }
    messages.push({ role: "user", content: full, images: imgs });
    if (window.HuoOutbox) window.HuoOutbox.sent(draftKey(threadId));
    text.value = "";
    attachments.clear();
    autosize();
    renderAll();
    await streamReply(content);
  }

  // ------------------------------------------------------------- events
  var agentSel = root.querySelector("[data-agent-switch]");
  var composer = BC.initComposerControls({
    root: root,
    labels: { locked: T.locked, filterModels: T.filter_models },
    chips: [
      { id: "agent", title: T.lbl_agent, select: agentSel, label: function () { return selectedLabel(agentSel); }, isLocked: function () { return !!busy; } },
      { id: "model", title: T.lbl_model, select: modelSel, label: function () { return selectedLabel(modelSel); }, isLocked: function () { return !!busy; },
        also: { title: T.lbl_effort, select: effortSel, label: function () { return selectedLabel(effortSel); }, isHidden: function () { return false; } } },
      {
        id: "mode", title: T.lbl_mode, shortcut: "Shift+Tab",
        label: function () { return harnessOn() ? T.lh_on : T.lh_off; },
        tone: function () { return harnessOn() ? "warn" : ""; },
        isLocked: function () { return !!busy; },
        renderPopover: function (body, close) {
          var offR = root.querySelector('[data-harness-mode][value="off"]');
          var onR = root.querySelector('[data-harness-mode][value="on"]');
          var items = [
            { radio: offR, title: T.lh_off, desc: "", warn: false },
            { radio: onR, title: T.lh_on, desc: [T.lh_help_tools, T.lh_help_safety].filter(Boolean).join(" "), warn: true }
          ];
          items.forEach(function (item) {
            if (!item.radio) return;
            var active = item.radio.checked;
            var row = mkEl("button", "cc-pop-mode" + (active ? " is-active" : "") + (item.warn ? " is-warn" : ""));
            row.type = "button";
            row.disabled = !!item.radio.disabled;
            if (active) row.setAttribute("aria-current", "true");
            var top = mkEl("span", "cc-pop-mode-head");
            top.appendChild(mkEl("span", "cc-pop-mode-title", item.title));
            if (active && window.HuoIcon) top.appendChild(mkEl("span", "cc-pop-check")).appendChild(window.HuoIcon.el("check"));
            row.appendChild(top);
            if (item.desc) row.appendChild(mkEl("span", "cc-pop-mode-desc", item.desc));
            row.addEventListener("click", function () {
              item.radio.checked = true;
              syncHarnessUi();
              composer.sync();
              close(false);
              if (!text.disabled) text.focus();
            });
            body.appendChild(row);
          });
        }
      },
      {
        id: "loop", title: T.loop,
        label: function () { return loopOn ? T.loop_chip_on : T.loop_chip_off; },
        tone: function () { return loopOn ? "accent" : ""; },
        isHidden: function () { return !harnessOn(); },
        isLocked: function () { return !!busy; },
        renderPopover: function (body, close) {
          [[false, T.loop_off, ""], [true, T.loop_on, T.loop_help]].forEach(function (item) {
            var active = loopOn === item[0];
            var row = mkEl("button", "cc-pop-mode" + (active ? " is-active" : ""));
            row.type = "button";
            if (active) row.setAttribute("aria-current", "true");
            var top = mkEl("span", "cc-pop-mode-head");
            top.appendChild(mkEl("span", "cc-pop-mode-title", item[1]));
            if (active && window.HuoIcon) top.appendChild(mkEl("span", "cc-pop-check")).appendChild(window.HuoIcon.el("check"));
            row.appendChild(top);
            if (item[2]) row.appendChild(mkEl("span", "cc-pop-mode-desc", item[2]));
            row.addEventListener("click", function () {
              setLoop(item[0]);
              composer.sync();
              close(false);
              if (!text.disabled) text.focus();
            });
            body.appendChild(row);
          });
        }
      },
      { id: "folder", title: T.lbl_folder, select: harnessFolderSel, label: function () { return shortFolder(harnessFolderSel); }, isHidden: function () { return !harnessOn() || !harnessFolderSel; }, isLocked: function () { return !!busy; } },
      { id: "web", title: T.lh_web, select: harnessWebSel, label: function () { return selectedLabel(harnessWebSel); }, tone: function () { return webOn() ? "warn" : ""; }, isHidden: function () { return !harnessWebSel || !localAiOn(); }, isLocked: function () { return !!busy; } },
      {
        id: "notes", title: T.notes, label: function () { return notes.label(); }, tone: function () { return notes.tone(); },
        renderPopover: function (body, close) { notes.renderPopover(body, close); }
      },
      { id: "preset", title: T.lbl_preset, select: presetSel, label: function () { return selectedLabel(presetSel); }, tone: function () { return presetSel && presetSel.value ? "accent" : ""; }, isHidden: function () { return !presetSel; }, isLocked: function () { return !!busy; } }
    ],
    isBusy: function () { return !!busy; },
    onCancel: function () { abortActive(); },
    onCycleMode: function () {
      if (busy) return;
      var offR = root.querySelector('[data-harness-mode][value="off"]');
      var onR = root.querySelector('[data-harness-mode][value="on"]');
      if (!offR || !onR) return;
      if (onR.checked) offR.checked = true;
      else onR.checked = true;
      syncHarnessUi();
      composer.sync();
    }
  });
  var origSetBusy = setBusy;
  // A local model's turn runs in this page, so the server cannot tell the list it is running (GN-114).
  setBusy = function (on) { origSetBusy(on); composer.sync(); sidebar.setState(threadId, on ? "running" : ""); };
  var origRefresh = refresh;
  refresh = function () {
    origRefresh();
    setTimeout(function () { composer.sync(); }, 250);
  };

  var autosize = BC.bindAutosize(text);
  BC.bindComposerKeys(text, function () { if (busy) enqueue(); else ask(); });
  if (window.HuoMore) { window.HuoMore.ask = function () { if (busy) enqueue(); else ask(); }; window.HuoMore.busy = function () { return !!busy; }; }
  text.addEventListener("input", syncSend);
  var attachBar = root.querySelector("[data-attach-bar]");
  if (attachBar && window.MutationObserver) new MutationObserver(syncSend).observe(attachBar, { childList: true });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    // While the model works the button stops it, unless something is written: then it queues it.
    if (busy && hasDraft()) enqueue();
    else if (busy) abortActive();
    else ask();
  });
  modelSel.addEventListener("change", function () {
    showState();
    syncHarnessUi();
    composer.sync();
    if (!threadId) history.replaceState(null, "", "/chat?model=" + encodeURIComponent(modelSel.value));
  });
  effortSel.addEventListener("change", function () {
    composer.sync();
    try { localStorage.setItem("baton-chat-effort", effortSel.value); } catch (e) {}
  });
  harnessRadios.forEach(function (r) {
    r.addEventListener("change", function () { syncHarnessUi(); composer.sync(); });
  });
  if (harnessFolderSel) {
    harnessFolderSel.addEventListener("change", function () {
      syncHarnessUi();
      composer.sync();
      try { localStorage.setItem("baton-chat-harness-folder", harnessFolderSel.value); } catch (e) {}
    });
  }
  if (harnessWebSel) {
    // Not remembered: each conversation starts without internet in its commands.
    harnessWebSel.addEventListener("change", function () { composer.sync(); });
  }
  if (presetSel) {
    presetSel.addEventListener("change", function () {
      syncPresetUi();
      updateContextMeter();
      composer.sync();
      try { localStorage.setItem("baton-chat-preset", presetSel.value); } catch (e) {}
    });
  }
  if (customSys) {
    customSys.addEventListener("input", function () {
      updateContextMeter();
      try { localStorage.setItem("baton-chat-custom-sys", customSys.value); } catch (e) {}
    });
  }
  root.querySelectorAll("[data-new]").forEach(function (btn) {
    btn.addEventListener("click", function () { startNew(); composer.sync(); });
  });

  if (boot.active_thread && boot.active_thread.agent === "local") {
    applyThread(boot.active_thread);
  } else {
    drafts.switchTo(draftKey(""));
    renderAll();
    showState();
    syncHarnessUi();
  }
  // GN-168: a prompt link fills the box. It never sends and never touches the permission mode.
  if (window.HuoMore) window.HuoMore.linked(boot.active_thread ? {} : boot, T.linked_prompt_note);
  composer.sync();
  var modelTimer;
  function scheduleModels() {
    clearTimeout(modelTimer);
    if (document.hidden) return;
    var slow = idleChecks >= 3 && option().dataset.status !== "loading";
    modelTimer = setTimeout(function () {
      if (busy) scheduleModels();
      else refresh();
    }, slow ? 20000 : 4000);
  }
  function checkNow() {
    clearTimeout(modelTimer);
    idleChecks = 0;
    if (!document.hidden && !busy) refresh();
    else scheduleModels();
  }
  modelSel.addEventListener("change", checkNow);
  document.addEventListener("visibilitychange", checkNow);
  scheduleModels();
})();
