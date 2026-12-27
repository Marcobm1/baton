// Agents chat (OpenCode, Gemini, Claude Code, Codex). Baton keeps the active
// process on the server, persists turns into SQLite (chat_threads/chat_messages)
// for cross-device history, and replays events over SSE.
(function () {
  var root = document.querySelector("[data-agents]");
  if (!root || !root.querySelector("[data-form]")) return;
  var BC = window.BatonChat, T = BC.strings, boot = BC.boot;
  var el = BC.el, selectedLabel = BC.selectedLabel, shortFolder = BC.shortFolder;
  var createAssistantBubble = BC.createAssistantBubble;
  var csrf = root.dataset.csrf;
  function $(s) { return root.querySelector(s); }
  var log = $("[data-log]"), empty = $("[data-empty]"), form = $("[data-form]"), text = $("[data-text]");
  var send = $("[data-send]"), modelSel = $("[data-oc-model]"), effortSel = $("[data-oc-effort]");
  var folderSel = $("[data-oc-folder]"), resumeSel = $("[data-oc-resume]"), payg = $("[data-payg-warn]"), fixed = $("[data-fixed]");
  var fixedText = $("[data-fixed-text]"), fullBadge = $("[data-full-badge]");
  // GN-193: Confirm's container reaches only its provider, GitHub and the package
  // registries; "Open web" (per chat, off by default) gives it the open network.
  var webBadge = $("[data-open-web-badge]");
  var openWeb = false;
  var fullWarn = $("[data-full-warn]"), fullNote = $("[data-full-note]");
  var confirmRadio = root.querySelector('[data-mode][value="confirm"]');
  var fullRadio = root.querySelector('[data-mode][value="full"]');
  // GN-180: Claude Code and Codex have a third mode, "On this computer" (host).
  var hostRadio = root.querySelector('[data-mode][value="host"]');
  var containerConfirm = root.dataset.containerConfirm === "1";
  var scrollBtn = $("[data-scroll-bottom]");
  var scrollEl = $("[data-chat-scroll]");
  var scroller = BC.createScroller(scrollBtn, scrollEl);
  document.addEventListener("huo:grew", function () { scroller.follow(false); });      // HX-63: a visual got its height
  var attachments = BC.createAttachments(root, text, { csrf: csrf, T: T, anyFile: true, maxImages: 10, onChange: function () { syncSend(); } });
  window.HuoAttach = attachments;      // HX-53: the "@" menu adds conversations
  // TL-11: "n / 20,000" from 90 % of what the server takes; past it the text can go as a document.
  var charCount = BC.bindCharCount(text, $("[data-char-count]"), {
    max: T.max_prompt_chars, T: T, toDocument: function (value) { return attachments.addText(value); } });
  var sandboxReady = root.dataset.sandboxReady === "1";
  // What is typed here survives a reload and follows the conversation (GN-107).
  var drafts = window.BatonDrafts ? window.BatonDrafts.field(text, { before: form }) : { switchTo: function () {}, rekey: function () {}, drop: function () {} };
  function draftKey(id) { return "chat:" + (root.dataset.agent || "opencode") + ":" + (id || "new"); }

  var agent = root.dataset.agent || "opencode";
  var suffix = agent === "opencode" ? "" : "-" + agent;
  var STORE = "baton-agents-chat" + suffix, PREFS = "baton-agents-prefs" + suffix;
  var effortsByModel = modelSel.dataset.efforts ? JSON.parse(modelSel.dataset.efforts) : null;
  var allEfforts = Array.from(effortSel.options).map(function (o) { return o.cloneNode(true); });
  function setEfforts() {
    if (!effortsByModel) return;
    var allowed = effortsByModel[modelSel.value] || [], was = effortSel.value;
    effortSel.replaceChildren.apply(effortSel, allEfforts.filter(function (o) {
      return o.value === "default" || allowed.indexOf(o.value) >= 0;
    }).map(function (o) { return o.cloneNode(true); }));
    if (effortSel.querySelector('option[value="' + CSS.escape(was) + '"]')) effortSel.value = was;
  }
  var opening = 0;                                        // which of the conversations he asked for is on its way
  var chat = null, threadId = "", after = 0, source = null, busy = false, current = null;
  var debateCopy = false;
  var refused = false;
  var lastOwnText = "", limitCard = null;
  BC.setWords(T);
  var helpers = BC.createHelpers({ box: $("[data-helpers]"), thread: function () { return threadId; } });       // HX-61
  var toolsView = BC.createToolsView(log, { csrf: csrf,
    T: T,
    showToolName: true,
    onInsert: function (kind) {
      empty.hidden = true;
      if (kind !== "notice") current = null;
    }
  });

  // ------------------------------------------------------------ helpers
  // `once`: it can be sent again, so it does not wait for ever for an answer that will not come (HX-82).
  function api(path, body, method) {
    var said = JSON.stringify(body || {});
    return fetch(path, method === "GET" ? { cache: "no-store" } : {
      method: "POST", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
      body: said, signal: body && body.once && AbortSignal.timeout ? AbortSignal.timeout(25000 + said.length / 40) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var e = new Error(j.detail || "HTTP " + r.status); e.status = r.status; e.away = !r.headers.has("x-huo"); throw e; }
        return j;
      });
    });
  }
  function add(node) { log.appendChild(node); empty.hidden = true; return node; }
  // SL: a SHIFT-LEFT line's card, drawn once, after the answer (shift-left.js).
  var SL = window.HuoShiftLeft || null;
  function slText(s) { return SL ? SL.hide(s) : String(s || ""); }
  function slCard(id) {
    if (!SL || !id || log.querySelector('.sl-card[data-sl="' + CSS.escape(id) + '"]')) return;
    add(SL.card(id, { csrf: csrf, T: T, noteCard: notes.noteCard }));
  }
  function note(cls, msg) { return toolsView.onNotice(msg, null, cls); }

  // The usage limit stopped a turn (GN-116): a card with the reset time, "send at reset" and
  // "switch agent". The server works out the time; the page only draws it.
  function retireLimit(state) {
    if (limitCard) limitCard.retire(state);
    limitCard = null;
  }
  function showLimit(cliText) {
    retireLimit();
    var base = "/api/agents/" + encodeURIComponent(chat ? chat.id : "");
    var card = BC.createLimitCard({
      T: T, agent: agent, text: cliText,
      fetchInfo: function () {
        return fetch("/api/chat-limit?agent=" + encodeURIComponent(agent) + "&chat=" + encodeURIComponent(chat ? chat.id : "") +
          "&text=" + encodeURIComponent((cliText || "").slice(0, 1000)), { cache: "no-store" })
          .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || "HTTP " + r.status); return j; }); });
      },
      schedule: function () { return api(base + "/resend"); },
      cancel: function () { return api(base + "/resend/cancel"); },
      lastText: function () { return lastOwnText; },
      // GN-166: "Continue in Codex" takes the conversation along, not only the last message.
      continueIn: threadId ? continueIn : null,
      review: reviewFor,
      // A send is due: has the turn started? (The page may have been asleep or on another device.)
      poll: function () {
        if (!chat) return;
        fetch("/api/agents/" + encodeURIComponent(chat.id), { cache: "no-store" })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (info) {
            if (!info || !(info.busy || info.events > after)) return;
            if (info.busy) setBusy(true);
            listen();
          }).catch(function () {});
      }
    });
    add(card.el);
    limitCard = card;
    scroller.follow(false);
    return card;
  }

  // ------------------------------------------------------- continue in (GN-166)
  // Another agent carries this chat on in the same folder. The server makes the new
  // chat and links the two; its first message takes this conversation along. What is
  // written here (or, from the usage-limit card, the last message) waits there as a draft.
  function continueIn(target, draft, model) {
    if (!threadId) return Promise.reject(new Error(T.cont_none || ""));
    return api("/api/chat-threads/" + encodeURIComponent(threadId) + "/continue", { agent: target, model: model || "" })
      .then(function (res) {
        if (draft && window.BatonDrafts && window.BatonDrafts.stash) {
          window.BatonDrafts.stash("chat:" + res.agent + ":" + res.thread, draft);
        }
        window.location.href = res.href;
      });
  }
  function reviewFor(target) { document.dispatchEvent(new CustomEvent("huo:handoff", { detail: { agent: target } })); }
  function showContinue() {
    if (!threadId) return;
    var old = log.querySelector(".continue-card");
    if (old) old.remove();
    var card = BC.createContinueCard({
      T: T,
      fetchTargets: function () {
        return fetch("/api/chat-threads/" + encodeURIComponent(threadId) + "/continue", { cache: "no-store" })
          .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.detail || "HTTP " + r.status); return j.targets || []; }); });
      },
      go: function (target, model) { return continueIn(target, text.value.trim(), model); },
      review: reviewFor,
      onClose: function () { text.focus(); }
    });
    add(card.el);
    scroller.follow(false);
  }
  var continueBtn = $("[data-continue-in]");
  if (continueBtn) continueBtn.addEventListener("click", function () {
    var menu = continueBtn.closest("details");
    if (menu) {
      menu.open = false;
      var trigger = menu.querySelector("summary");
      if (trigger) trigger.setAttribute("aria-expanded", "false");
    }
    showContinue();
  });
  // A saved link between the two chats: "<agent> <thread id> <title>". Returns the agent's name.
  // GN-164: a fork's links have the same shape ("Forked from: <title> →").
  var LINK_TEXT = { "continued-from": "cont_from", "continued-to": "cont_to", "forked-from": "fork_from", "forked-to": "fork_to",
    "rewound-from": "rw_link" };
  function linkLine(m) {
    var parts = (m.content || "").split(" ");
    var other = parts[0] || "", tid = parts[1] || "", title = parts.slice(2).join(" ");
    var label = (T.agent_labels || {})[other] || other;
    var line = el("p", "muted small cont-link",
      (T[LINK_TEXT[m.meta]] || "").replace("{agent}", label) + ": ");
    var a = el("a", "", (title || T.untitled) + " →");
    a.href = "/chat?agent=" + encodeURIComponent(other) + "&thread=" + encodeURIComponent(tid);
    line.appendChild(a);
    add(line);
    return label;
  }

  // HX-78: who asked for this conversation: another agent and, when it is in Huo, a link to where it is.
  function startedLine(content) {
    var by = {};
    try { by = JSON.parse(content || "{}") || {}; } catch (e) { return; }
    var line = el("p", "muted small cont-link by-start");
    line.append(window.HuoIcon.el(by.item ? "clock" : "bot"), by.item ? schedLink(T.by_start, { id: by.item, name: by.who }) : el("span", "", T.by_start.replace("{who}", by.who || "?")));
    if (by.thread) {
      var a = el("a", "", (by.title || T.untitled) + " →");
      a.href = "/chat?agent=" + encodeURIComponent(by.agent || "") + "&thread=" + encodeURIComponent(by.thread);
      line.appendChild(a);
    }
    add(line);
  }

  // HX-09: the handoff he reviewed, kept with the chat it started. Before his first message
  // it also says when the folder is no longer the one he reviewed.
  function reviewedCard(content, waiting) {
    var data = {};
    try { data = JSON.parse(content || "{}") || {}; } catch (e) { return; }
    var seen = data.facts || {}, card = el("details", "handoff-card"), sum = el("summary", "", T.rev_note);
    if (seen.sha) sum.appendChild(el("code", "", (seen.branch || "HEAD") + " · " + seen.sha.slice(0, 8)));
    card.appendChild(sum);
    card.appendChild(el("pre", "", String(data.note || "")));
    add(card);
    if (!waiting || !seen.sha) return;
    var line = el("p", "warn handoff-moved");
    line.hidden = true;
    card.after(line);
    fetch("/api/chat-threads/" + encodeURIComponent(threadId) + "/handoff", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (now) {
        if (!now || !now.moved) return;
        var f = now.facts || {};
        line.textContent = T.rev_moved.replace("{now}", f.sha ? (f.branch || "HEAD") + " · " + f.sha.slice(0, 8) : "—");
        line.hidden = false;
      }).catch(function () { /* silent: the agent is told anyway when he sends */ });
  }

  // ------------------------------------------------------ fork from here (GN-164)
  // Under an answer: a new chat for this agent with the conversation up to that answer.
  // `id` is the saved message's id; a live answer has none yet and means "the last answer".
  var liveFork = null, liveForkTurn = 0;
  function forkFrom(id) {
    if (!threadId) return Promise.resolve();
    return api("/api/chat-threads/" + encodeURIComponent(threadId) + "/fork", { message: id || "" })
      .then(function (res) { window.location.href = res.href; })
      .catch(function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
  }
  function attachFork(metaEl, id) {
    if (!metaEl || metaEl.querySelector("[data-msg-fork]")) return null;
    var btn = BC.answerAction("branch", T.fork_btn, T.fork_btn_title);
    btn.setAttribute("data-msg-fork", id ? String(id) : "");
    btn.addEventListener("click", function () {
      btn.disabled = true;
      forkFrom(id).then(function () { btn.disabled = false; });
    });
    metaEl.appendChild(btn);
    return btn;
  }
  // HX-06: the same question to two agents. The sheet is loaded when he first asks for it.
  var compareUrl = document.currentScript.src.replace("agents-chat.js", "workbench-compare.js");
  function compare(asked) {
    import(compareUrl).then(function (m) { m.open(asked); })
      .catch(function () { window.BatonNotify.toast(T.error, { kind: "bad" }); });
  }
  // HX-120: the helpers it recommends, as cards after its text. What draws them is loaded with the first one.
  var cardsUrl = compareUrl.replace("workbench-compare.js", "aide-cards.js"), cardsUse = null;
  function helperCards(anchor, found) {
    var holder = anchor.parentNode.querySelector(":scope > .hp-cards");
    if (!found.blocks.length && !found.open) { if (holder) holder.remove(); return; }
    if (!holder) {
      holder = el("section", "hp-cards");
      (anchor.parentNode.querySelector(":scope > .step-cards") || anchor.parentNode.querySelector(":scope > .note-proposals") || anchor).after(holder);
    }
    cardsUse = cardsUse || import(cardsUrl);
    cardsUse.then(function (m) {
      m.draw(holder, found, { csrf: csrf, coming: T.helpers_coming, thread: function () { return threadId; }, made: function () { sidebar.refresh(threadId); } });
    }).catch(function () { cardsUse = null; holder.textContent = T.error; });
  }
  function compareFrom(question, before, box) {
    var words = $("[data-text]");
    compare({
      question: question, before: before || "", thread: threadId || "", folder: folderSel.value,
      mode: (root.querySelector("[data-mode]:checked") || {}).value || "", agent: agent, model: modelSel ? modelSel.value : "",
      conversation: box ? log.querySelector(".msg-user") !== box : !!log.querySelector(".msg-assistant"),
      // What was in the box went as the question.
      onAsked: function () { if (!before && words.value.trim() === question) { words.value = ""; words.dispatchEvent(new Event("input", { bubbles: true })); } }
    });
  }
  var compareBtn = $("[data-compare]");
  if (compareBtn) compareBtn.addEventListener("click", function () {
    var menu = compareBtn.closest("details");
    if (menu) menu.open = false;
    compareFrom($("[data-text]").value.trim());
  });
  // The first line of a chat that an answer started.
  function comparedLine(id) {
    var line = el("p", "muted small cont-link", T.cmp_from + " ");
    var see = el("button", "cmp-see", T.cmp_see);
    see.type = "button";
    see.setAttribute("data-compare-saved", id);
    see.addEventListener("click", function () { compare({ saved: id }); });
    line.appendChild(see);
    add(line);
  }
  // A live answer can only be forked while it is the last one: the next turn takes it away.
  function dropLiveFork() {
    if (liveFork) liveFork.remove();
    liveFork = null;
    liveForkTurn += 1;
  }

  // ----------------------------------------------------------- ask aside (GN-164)
  // A read-only, throwaway copy of this conversation's session, in a sheet beside the
  // chat, for a quick question while a turn runs. "Add to chat" quotes its last answer
  // in the composer (never sent by itself); "Close" ends it, and nothing is kept.
  var aside = null;
  // HX-31: an answer in pieces. `undo` takes back what a failed request had already shown.
  function grown(text, ev) { return (ev.undo ? text.slice(0, -ev.undo) : text) + (ev.text || ""); }
  function quoted(textValue) {
    return String(textValue || "").replace(/\r/g, "").trim().split("\n")
      .map(function (line) { return line ? "> " + line : ">"; }).join("\n");
  }
  function openAside() {
    if (aside) { aside.input.focus(); return; }
    if (!chat || !chat.alive) { window.BatonNotify.toast(T.aside_err_none, { kind: "bad" }); return; }
    var sheet = el("section", "aside-sheet");
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-label", T.aside_title);
    sheet.setAttribute("data-aside", "");
    var head = el("div", "aside-head");
    head.appendChild(el("h2", "aside-title", T.aside_title));
    var closeBtn = el("button", "btn btn-small", T.aside_close);
    closeBtn.type = "button";
    closeBtn.setAttribute("data-aside-close", "");
    head.appendChild(closeBtn);
    sheet.appendChild(head);
    sheet.appendChild(el("p", "muted small aside-help", T.aside_help));
    var logEl = el("div", "aside-log");
    logEl.setAttribute("aria-live", "polite");
    sheet.appendChild(logEl);
    var asideForm = el("form", "aside-form");
    var input = el("textarea", "aside-input");
    input.rows = 2;
    input.placeholder = T.aside_placeholder;
    input.setAttribute("aria-label", T.aside_placeholder);
    input.setAttribute("data-aside-text", "");
    var askBtn = el("button", "btn btn-primary btn-small", T.aside_send);
    askBtn.type = "submit";
    askBtn.setAttribute("data-aside-send", "");
    var addBtn = el("button", "btn btn-small", T.aside_add);
    addBtn.type = "button";
    addBtn.disabled = true;
    addBtn.setAttribute("data-aside-add", "");
    var actions = el("div", "aside-actions");
    actions.appendChild(askBtn);
    actions.appendChild(addBtn);
    asideForm.appendChild(input);
    asideForm.appendChild(actions);
    sheet.appendChild(asideForm);
    document.body.appendChild(sheet);

    var state = aside = { el: sheet, input: input, id: "", after: 0, stream: null, answer: null, last: "" };
    var status = el("p", "muted small", T.aside_starting);
    logEl.appendChild(status);
    askBtn.disabled = input.disabled = true;
    api("/api/agents/" + encodeURIComponent(chat.id) + "/aside").then(function (info) {
      state.id = info.id;
      state.after = info.events || 0;
      status.remove();
      askBtn.disabled = input.disabled = false;
      input.focus();
    }).catch(function (e) {
      status.textContent = e.message || T.error;
      status.className = "small aside-error";
    });

    function line(cls, value) {
      var p = el("p", cls, value);
      logEl.appendChild(p);
      logEl.scrollTop = logEl.scrollHeight;
      return p;
    }
    function onEvent(ev) {
      state.after = ev.seq + 1;
      if (ev.type === "user") {
        state.answer = null;
      } else if (ev.type === "text") {
        if (!state.answer) state.answer = { el: line("aside-answer msg-body", ""), text: "" };
        state.answer.text = grown(state.answer.text, ev);
        var answer = state.answer;
        if (!answer.frame) answer.frame = requestAnimationFrame(function () {
          answer.frame = null;
          if (!answer.el.isConnected) return;
          BC.drawMd(answer.el, answer.text, true);
          logEl.scrollTop = logEl.scrollHeight;
        });
      } else if (ev.type === "notice" && ev.key === "aside_declined") {
        line("muted small", T.aside_declined.replace("{tool}", ev.tool || ""));
      } else if (ev.type === "error") {
        line("small aside-error", T.error + " " + (ev.text || ""));
      } else if (ev.type === "done") {
        if (state.answer && state.answer.text.trim()) {
          state.last = state.answer.text.trim();
          addBtn.disabled = false;
        }
        state.answer = null;
      }
    }
    function listenAside() {
      if (state.stream || !state.id) return;
      // TL-07: BatonStream reopens a silent stream from `state.after`, and lets it go
      // while the page is hidden (a hidden page is not watching).
      state.stream = new BatonStream("/api/agents/" + encodeURIComponent(state.id) + "/events", {
        events: ["idle"], resumeParam: "after", cursor: function () { return state.after; }, hiddenClose: true,
        onEvent: function (e) {
          if (e.type === "message") { try { onEvent(JSON.parse(e.data)); } catch (err) {} return; }
          if (state.stream) state.stream.close();
          state.stream = null;
          askBtn.disabled = false;
        }
      });
    }
    asideForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var q = input.value.trim();
      if (!q || !state.id || askBtn.disabled) return;
      askBtn.disabled = true;
      line("aside-question", q);
      input.value = "";
      api("/api/agents/" + encodeURIComponent(state.id) + "/prompt", { text: q, notes: false })
        .then(function () { listenAside(); })
        .catch(function (err) { askBtn.disabled = false; line("small aside-error", err.message || T.error); });
    });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); asideForm.requestSubmit(); }
      if (e.key === "Escape") closeAside();
    });
    addBtn.addEventListener("click", function () {
      if (!state.last || text.disabled) return;
      var current = text.value.replace(/\s+$/, "");
      text.value = (current ? current + "\n\n" : "") + T.aside_quote + "\n" + quoted(state.last) + "\n\n";
      text.dispatchEvent(new Event("input"));
      text.focus();
    });
    closeBtn.addEventListener("click", closeAside);
  }
  function closeAside() {
    if (!aside) return;
    var state = aside;
    aside = null;
    if (state.stream) state.stream.close();
    state.el.remove();
    if (state.id) api("/api/agents/" + encodeURIComponent(state.id) + "/close").catch(function () {});
    text.focus();
  }
  document.addEventListener("huo:ask-aside", function (ev) {        // HX-45: about what he selected
    openAside();
    if (!aside) return;
    var asked = aside.input.value.trimEnd();         // a question he was writing stays
    aside.input.value = (asked ? asked + "\n\n" : "") + quoted(ev.detail.text) + "\n\n";
    aside.input.focus();
    aside.input.setSelectionRange(aside.input.value.length, aside.input.value.length);
  });
  var asideBtn = $("[data-ask-aside]");
  if (asideBtn) asideBtn.addEventListener("click", function () {
    var menu = asideBtn.closest("details");
    if (menu) {
      menu.open = false;
      var trigger = menu.querySelector("summary");
      if (trigger) trigger.setAttribute("aria-expanded", "false");
    }
    openAside();
  });

  function isLocalModel(m) {
    return typeof m === "string" && m.toLowerCase().indexOf("local-") === 0 && m.indexOf("/") > 0;
  }
  function isAbliteratedName(m) {
    return /abliterat|uncensor/i.test(m || "");
  }
  // Why All permissions is not on offer, in the order the server checks it.
  function fullOffText(m, isOC) {
    if (!sandboxReady) return root.dataset.sandboxSetup || (isOC ? T.full_off : (T.full_off_agent || T.full_off));
    if (isAbliteratedName(m)) return T.full_abliterated;
    if (isOC && !isLocalModel(m)) return T.full_local_only;
    return T.full_off;
  }
  // A work folder, and a session saved on this computer, offer only "On this
  // computer" (GN-144 answers 4 and 5); it is never picked before they are chosen.
  function hostOnly() {
    if (!containerConfirm || !hostRadio) return false;
    var f = folderSel && folderSel.options[folderSel.selectedIndex];
    if (f && f.hasAttribute("data-work-folder")) return true;
    var r = resumeSel && resumeSel.options[resumeSel.selectedIndex];
    return !!(r && r.value && r.dataset.place !== "container");
  }
  var forcedHost = false;
  function applyPlace() {
    if (chat || !hostRadio) return;
    if (hostOnly()) {
      if (!hostRadio.checked) forcedHost = true;
      hostRadio.checked = true;
    } else if (forcedHost) {
      forcedHost = false;
      if (hostRadio.checked && confirmRadio) confirmRadio.checked = true;
    }
  }
  // What Confirm in the container still needs (GN-179). OpenCode with a cloud model
  // also needs its sign-in (data-confirm-setup); with a local model, what All
  // permissions needs.
  function confirmMissing() {
    if (agent === "opencode") {
      var m = chat ? chat.model : (modelSel.value || "");
      if (isLocalModel(m)) return sandboxReady ? "" : (root.dataset.sandboxSetup || T.full_off);
      return root.dataset.confirmSetup || "";
    }
    return sandboxReady ? "" : (root.dataset.sandboxSetup || T.full_off_agent || "");
  }
  // Whether the chat (or the one about to start) runs in a container, where the
  // "Open web" switch applies: Confirm (GN-193) and All permissions (GN-200).
  function webSwitchApplies() {
    if (chat) return (chat.mode === "confirm" || chat.mode === "full") && (!!chat.egress || !!chat.open_web);
    if (fullRadio && fullRadio.checked) return !fullRadio.disabled;
    if (!containerConfirm) return false;
    return !!(confirmRadio && confirmRadio.checked) && !hostOnly();
  }
  function webOn() {
    return webSwitchApplies() && (chat ? !!chat.open_web : openWeb);
  }
  function confirmDesc() {
    var missing = containerConfirm ? confirmMissing() : "";
    if (missing) return missing + " " + T.confirm_host_hint;
    return T.confirm_help;
  }
  function updateFullMode() {
    applyPlace();
    if (!fullRadio) return;
    var m = chat ? chat.model : (modelSel.value || "");
    var isOC = agent === "opencode";
    var allowed = sandboxReady && !isAbliteratedName(m) && (!isOC || isLocalModel(m));
    // A running conversation already in All permissions keeps it on offer (to stay or leave).
    fullRadio.disabled = !allowed && !(chat && chat.mode === "full");
    if (chat) {
      if (fullNote && !allowed && chat.mode !== "full") fullNote.textContent = fullOffText(m, isOC);
      else if (fullNote) fullNote.textContent = isOC ? T.full_help : (T.full_help_agent || T.full_help);
      if (fullWarn) fullWarn.hidden = chat.mode !== "full";
      return;
    }
    if (!allowed && fullRadio.checked && confirmRadio) confirmRadio.checked = true;
    if (fullNote) fullNote.textContent = allowed ? (isOC ? T.full_help : (T.full_help_agent || T.full_help)) : fullOffText(m, isOC);
    if (fullWarn) fullWarn.hidden = !(allowed && fullRadio.checked);
  }

  // ------------------------------------------------------------- choices
  var catalog = $("[data-catalog]");
  var groups = [], buttons = new Map();
  // HX-74: his favourites are a group of their own, at the top of whatever is shown. Each one
  // keeps where it is served from (`data-home`), so its tab can be found.
  function tabOf(option) { return option.dataset.home || option.parentNode.dataset.catalogKey; }
  function chooseCatalog(key, model) {
    var matching = groups.filter(function (g) { return g.dataset.catalogKey === key; });
    var active = model || modelSel.value;
    if (active) {
      matching.sort(function (a, b) {
        var aHas = Array.from(a.children).some(function (o) { return o.value === active; });
        var bHas = Array.from(b.children).some(function (o) { return o.value === active; });
        return (bHas ? 1 : 0) - (aHas ? 1 : 0);
      });
      matching.forEach(function (g) {
        var opt = Array.from(g.children).find(function (o) { return o.value === active; });
        if (opt && g.firstElementChild !== opt) g.insertBefore(opt, g.firstElementChild);
      });
    }
    modelSel.replaceChildren(...groups.filter(function (g) { return g.dataset.catalogKey === "fav"; }), ...matching);
    var stays = active && Array.from(modelSel.options).some(function (o) { return o.value === active; });
    if (stays) modelSel.value = active;
    else if (matching.length && matching[0].firstElementChild) modelSel.value = matching[0].firstElementChild.value;
    setEfforts();
    buttons.forEach(function (button, id) {
      button.setAttribute("aria-pressed", String(id === key));
      button.classList.toggle("ghost", id !== key);
    });
    showPayg();
    updateFullMode();
  }
  function restoreModel(model) {
    var found = null;
    groups.forEach(function (g) { found = found || Array.from(g.children).find(function (option) { return option.value === model; }); });
    if (found) chooseCatalog(tabOf(found), model);
    return !!found;
  }
  function drawCatalog() {
    groups = Array.from(modelSel.children);
    buttons.clear();
    catalog.replaceChildren();
    groups.forEach(function (group) {
      var key = group.dataset.catalogKey;
      if (key === "fav" || buttons.has(key)) return;
      var button = el("button", "btn small", group.dataset.catalogLabel);
      button.type = "button";
      button.addEventListener("click", function () {
        if (button.getAttribute("aria-pressed") === "true") return;
        chooseCatalog(key);
        savePrefs();
      });
      catalog.appendChild(button);
      buttons.set(key, button);
    });
    catalog.hidden = buttons.size < 2;
    if (groups.length) chooseCatalog(buttons.size ? buttons.keys().next().value : "fav");
  }
  // HX-74: the list again, after a star or an update of the agent, with his choice where it was.
  function fillModels(got) {
    modelSel.replaceChildren.apply(modelSel, got.groups.map(function (g) {
      var node = document.createElement("optgroup");
      node.label = g.label;
      node.dataset.catalogKey = g.tab;
      node.dataset.catalogLabel = g.tab_label;
      g.models.forEach(function (m) {
        var o = new Option(got.labels[m] || m, m), home = (g.homes || {})[m] || "";
        if (home) o.dataset.home = home;
        if (g.payg || home === "payg") o.setAttribute("data-payg", "");
        node.appendChild(o);
      });
      return node;
    }));
    effortsByModel = got.efforts;
    if (!effortsByModel) effortSel.replaceChildren(...allEfforts.map(o => o.cloneNode(true)));
    starred = got.fav;
    goFast = got.fast || [];
    newModels = got.new || [];
    drawCatalog();
  }
  var modelRevision = 0;
  document.addEventListener("huo:favourite", function (event) {
    providers.invalidate(event.detail.agent);
    if (agent === event.detail.agent) renewModels().catch(function (error) { console.warn("Model refresh failed", error.name); });
  });
  function renewModels() {
    var forAgent = agent, revision = ++modelRevision;
    if (!window.HuoAgents) return Promise.resolve();
    var was = modelSel.value;
    return window.HuoAgents.listOf(agent, chat ? chat.model : was).then(function (got) {
      if (!got.groups.length) return;
      if (agent !== forAgent || revision !== modelRevision) return;
      var current = modelSel.value, effort = effortSel.value;
      providers.invalidate(agent);
      fillModels(got);
      setModel({model: current, effort: effort});
      syncComposer();
    });
  }
  // HX-74: Claude's fast mode and Codex's faster service, for this conversation and off until he says.
  var goFast = (boot.fast || []).slice(), speedWords = (window.HuoAgents || {}).words || {}, speedSel = document.createElement("select");
  [["", speedWords.agm_normal], ["fast", speedWords.agm_fast_more]].forEach(function (o) { speedSel.add(new Option(o[1] || "", o[0])); });
  function canGoFast() { return goFast.indexOf(chat ? chat.model : modelSel.value) >= 0; }
  speedSel.addEventListener("change", function () {
    if (!chat || busy || changing) return;
    var target = chat, want = !!speedSel.value;
    api("/api/agents/" + encodeURIComponent(target.id) + "/speed", { fast: want }).then(function (info) {
      Object.assign(target, info);
      if (target === chat) listen();
    }).catch(function (e) {
      note("warn", T.error + " " + e.message);
      if (target === chat) speedSel.value = target.fast ? "fast" : "";
      syncComposer();
    });
  });
  var starred = (boot.favourites || []).slice(), newModels = boot.new_models || [];          // HX-94: offered since less than two weeks
  drawCatalog();
  try {
    var prefs = JSON.parse(localStorage.getItem(PREFS) || "{}");
    restoreModel(prefs.model);
    [[effortSel, prefs.effort], [folderSel, prefs.folder]].forEach(function (p) {
      if (p[1] && p[0].querySelector('option[value="' + CSS.escape(p[1]) + '"]')) p[0].value = p[1];
    });
  } catch (e) {}
  if (boot.selected_folder) {
    var matchOpt = Array.from(folderSel.options).find(function (o) {
      return o.value.toLowerCase() === String(boot.selected_folder).toLowerCase();
    });
    if (matchOpt) folderSel.value = matchOpt.value;
  }
  // GN-168: a prompt link fills the box. It never sends, and it leaves the permission mode alone.
  // LE-08: "Ask about this part" also attaches the part, built by the server.
  if (boot.linked_model) restoreModel(boot.linked_model);
  // HX-74: what he said a new chat starts with goes before what this device remembers.
  // HX-108: a helper's conversation starts with what the helper has.
  var aide = null;
  function startAs() {
    var first = aide && aide.agent === agent ? aide : boot.starts;
    if (!first || !first.model || !restoreModel(first.model)) return;
    effortSel.value = first.effort && effortSel.querySelector('option[value="' + CSS.escape(first.effort) + '"]') ? first.effort : "default";
  }
  sayAide(boot.aide);
  if (!boot.linked_model && !boot.active_thread) startAs();
  // HX-68: what its project starts a conversation with goes before the usual, and what he has chosen in this one by
  // hand before both. `usual` is what there was before any project's.
  var byHand = { model: !!boot.linked_model }, usual = { model: modelSel.value, effort: effortSel.value }, applied = false;
  function setModel(to) {
    if (!to.model || !restoreModel(to.model)) return;
    effortSel.value = to.effort && effortSel.querySelector('option[value="' + CSS.escape(to.effort) + '"]') ? to.effort : "default";
  }
  function startIn() {
    if (chat || threadId || busy) return;
    var own = window.HuoProjects.of(folderSel.value).start || {}, all = aide && aide.asks === "full";
    if (aide) own = { place: own.place, mode: all ? "full" : "confirm", asks: all ? "" : aide.asks };
    var mode = root.querySelector('[data-mode][value="' + (own.mode || "confirm") + '"]');
    if (!byHand.model) { applied = own.agent === agent && !!own.model; setModel(applied ? own : usual); }
    if (!byHand.mode && mode) (mode.disabled ? confirmRadio : mode).checked = true;
    if (!asks.byHand()) asks.start("", own.asks);
    if (window.HuoCopy) window.HuoCopy.usual(own.place);
    showPayg(); updateFullMode(); syncHeaderContext(); syncComposer();
  }
  // Whose conversation this is, or will be: its name over the title and over the question, and the way to its page.
  function sayAide(next) {
    aide = next || null;
    document.querySelectorAll("[data-chat-aide]").forEach(function (a) {
      a.hidden = !aide;
      if (!aide) return;
      a.href = "/helpers?id=" + encodeURIComponent(aide.id);
      a.title = T.aide_open.replace("{name}", function () { return aide.name; });
      a.replaceChildren(window.HuoIcon.face(aide.icon), el("span", "", aide.name));
      // HX-112: beside the conversation, where there is room for both.
      a.onclick = function (ev) {
        if (ev.ctrlKey || ev.metaKey || ev.shiftKey || !window.HuoPanel || !matchMedia("(min-width: 1100px)").matches) return;
        ev.preventDefault();
        window.HuoPanel.open("helper");
      };
    });
    document.dispatchEvent(new Event("huo:aide"));
  }
  // Another agent is another page: what he had written goes along.
  function startsWithAnother() {
    var own = window.HuoProjects.of(folderSel.value).start || {};
    if (aide || chat || threadId || busy || byHand.model || !own.agent || own.agent === agent || attachments.attached() ||
        !Array.from(agentSel.options).some(function (o) { return o.value === own.agent; })) return false;
    if (text.value.trim() && drafts.transfer?.("chat:" + own.agent + ":new") !== "ok") {
      window.BatonNotify.toast(window.HuoAgents.words.agm_draft_blocked, {kind: "bad"});
      return false;
    }
    location.href = "/chat?folder=" + encodeURIComponent(folderSel.value);
    return true;
  }
  if (window.HuoMore && !boot.active_thread) window.HuoMore.linked(boot, boot.proposal ? T.aide_proposed : T.linked_prompt_note);
  function savePrefs() {
    try {
      var mine = chat || threadId || byHand.model ? { model: modelSel.value, effort: effortSel.value } : usual;      // not a project's (HX-68)
      localStorage.setItem(PREFS, JSON.stringify({ model: mine.model, effort: mine.effort,
        // The next conversation starts in his folder, not in the copy this one had (HX-39).
        folder: window.HuoCopy ? window.HuoCopy.repo(folderSel.value) : folderSel.value }));
    } catch (e) {}
  }
  function showPayg() {
    var o = modelSel.options[modelSel.selectedIndex];
    payg.hidden = !(o && o.hasAttribute("data-payg"));
  }
  var header = window.BatonChat.initHeader({
    root: root,
    csrf: csrf,
    scroller: scroller,
    attachments: attachments,
    sendOriginal: function () { ask({ plain: true }); },
    debateAide: function () { return aide ? aide.id : ""; },
    adoptDebate: function (origin) {
      debateCopy = !!window.HuoCopy?.pending();
      root.classList.toggle("awaits-copy", debateCopy);
      threadId = origin.id;
      drafts.rekey(draftKey(threadId));
      header.setThread(threadId, origin.title);
      workers.setThread(threadId);
      history.replaceState(null, "", "/chat?agent=" + encodeURIComponent(agent) + "&thread=" + encodeURIComponent(threadId));
      sidebar.refresh(threadId);
    },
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
    onAfterDelete: function () {
      drafts.drop();
      clearView();
      history.replaceState(null, "", "/chat?agent=" + encodeURIComponent(agent));
      sidebar.refresh("");
    }
  });
  function syncHeaderContext(info) {
    var opt = folderSel && folderSel.options[folderSel.selectedIndex], on = (opt && opt.dataset.branch) || "";
    root.classList.toggle("has-git", !!on);
    if (branchChip) {
      branchChip.hidden = !on;
      branchChip.replaceChildren(window.HuoIcon.el("branch"), el("span", "cc-chip-label", on));
    }
    if (info && info.folder) {
      var matched = Array.from((folderSel && folderSel.options) || []).find(function (o) {
        return o.value === info.folder || o.dataset.label === info.folder || o.textContent === info.folder;
      });
      var b = matched ? (matched.dataset.branch || "") : "";
      header.setContext(info.folder, b, matched ? matched.value : "");
      return;
    }
    var label = (opt && (opt.dataset.label || opt.textContent)) || "";
    var branch = (opt && opt.dataset.branch) || "";
    header.setContext(label, branch, opt ? opt.value : "");
  }
  var agentSel = $("[data-agent-switch]");
  // The host is a per-chat decision. Confirm stays the default after a session scan.
  function canBrowse() {
    return !!window.HuoAgents && !chat && !threadId && !busy && !aide && !boot.shared &&
      !changing && !resumeSel?.value && !window.HuoCopy?.pending() && !root.classList.contains("is-sending");
  }
  var providers = window.HuoChatProviders.create({
    root: root, agents: agentSel, folder: folderSel, input: text, attachments: attachments, drafts: drafts,
    allowed: canBrowse, apply: applyProvider, pending: function (on) {
      if (on) form.setAttribute("aria-busy", "true"); else form.removeAttribute("aria-busy");
      syncSend();
    }
  });
  function applyProvider(data, model, prior) {
    var previous = { model: modelSel.value, effort: effortSel.value };
    var p = data.profile;
    opening++; view++; modelRevision++;
    // A reconnect must never send a queued attempt through a newly selected agent.
    if (outbox) outbox.leave();
    agent = agentSel.value = root.dataset.agent = p.agent;
    suffix = agent === "opencode" ? "" : "-" + agent;
    STORE = "baton-agents-chat" + suffix;
    PREFS = "baton-agents-prefs" + suffix;
    sidebar.setAgent(agent);
    // The failed launch and its sign-in shortcut belonged to the old provider.
    log.querySelectorAll(":scope > [data-launch-error]").forEach(node => node.remove());
    empty.hidden = !!log.querySelector(":scope > *:not([data-empty])");
    window.HuoNotes.agent = agent;
    Object.assign(T, p.strings);
    boot.starts = p.start;
    $(".start-note")?.remove();
    $(".chat-ideas .empty-body").textContent = T.ideas_help;
    $("[data-agent-health]").dataset.agentHealth = agent;
    resumeSel.replaceChildren(resumeSel.options[0]);
    for (var session of p.sessions) {
      var option = new Option(session.label, session.id);
      Object.assign(option.dataset, {folder: session.folder, model: session.model, effort: session.effort, place: session.place});
      resumeSel.add(option);
    }
    resumeSel.value = speedSel.value = "";
    forcedHost = openWeb = sandboxReady = false;
    confirmRadio.checked = true;
    root.dataset.sandboxReady = "0";
    root.dataset.sandboxSetup = root.dataset.confirmSetup = T.setup_wait;
    root.dataset.setupPending = T.setup_failed;
    byHand = {model: true, mode: true};
    applied = false;
    fillModels(data);
    effortSel.value = "default";
    if (!prior) {
      try { prior = JSON.parse(localStorage.getItem(PREFS) || "null"); }
      catch { /* silent: optional preferences */ }
      if (p.start?.model) prior = p.start;
      var own = window.HuoProjects.of(folderSel.value).start;
      if (own?.agent === agent && own.model) prior = own;
    }
    if (model) setModel({model: model, effort: prior?.model === model ? prior.effort : ""});
    else if (prior) setModel(prior);
    usual = {model: modelSel.value, effort: effortSel.value};
    asks.start("");
    updateFullMode();
    showPayg();
    syncComposer();
    renderQuota(null);
    refreshQuota();
    checkSetup();
    return previous;
  }
  window.HuoChatAccount = {
    get agent() { return agent; }, canBrowse: canBrowse, pick: providers.pick,
    canUse: function (id) {
      return id === agent && !!hostRadio && !hostRadio.checked && !hostRadio.disabled &&
        !chat && !threadId && !busy && !changing && !providers.busy() && !aide && !resumeSel?.value;
    },
    use: function (id) {
      if (!this.canUse(id)) return;
      byHand.mode = true;
      hostRadio.checked = true;
      updateFullMode();
      syncComposer();
      text.focus();
    }
  };
  // HX-20: the side panel follows this chat's folder; `wait` joins several steps in one look.
  window.HuoThread = function () { return threadId; };
  function folderMoved(wait) { document.dispatchEvent(new CustomEvent("huo:folder", { detail: { wait: wait || 0 } })); }
  var composer = null;
  function syncComposer() { if (composer) composer.sync(); }
  // HX-15: a new chat says where it will run, in its title, and that word changes it.
  var whereBtn = $("[data-empty-folder]"), whereBranch = $("[data-empty-branch]"), branchChip = $("[data-branch-chip]");
  function sayWhere() {
    if (!whereBtn) return;
    var option = folderSel.options[folderSel.selectedIndex], branch = option ? option.dataset.branch : "";
    whereBtn.replaceChildren(el("span", "", shortFolder(folderSel)), window.HuoIcon.el("down"));
    whereBranch.hidden = !branch;
    whereBranch.replaceChildren(window.HuoIcon.el("branch"), " " + (branch || ""), window.HuoIcon.el("down"));
  }
  // HX-65: the folder is on another branch: he changed it here, or the agent did.
  document.addEventListener("huo:branch", function (ev) {
    var option = Array.from(folderSel.options).find(function (o) { return o.value === ev.detail.folder; });
    if (!option) return;
    option.dataset.branch = ev.detail.branch;
    sayWhere(); syncHeaderContext(); syncComposer();
    if (window.HuoCopy) window.HuoCopy.show();
    sidebar.refresh(threadId);
    if (ev.detail.moved) folderMoved();
  });
  if (whereBtn) {
    folderSel.addEventListener("change", sayWhere);
    whereBtn.addEventListener("click", function (ev) {
      ev.stopPropagation();          // the click that opens the list would also close it
      composer.open("folder");
    });
    sayWhere();
  }
  function catalogTabs() {
    var tabs = [];
    buttons.forEach(function (button, key) {
      tabs.push({
        label: button.textContent,
        active: button.getAttribute("aria-pressed") === "true",
        onPick: function () {
          if (!chat) byHand.model = true;
          chooseCatalog(key);
          savePrefs();
          syncComposer();
        }
      });
    });
    return tabs;
  }
  [modelSel, effortSel, folderSel].forEach(function (s) {
    s.addEventListener("change", function () {
      if (s === modelSel) setEfforts();
      if (chat && s !== folderSel) { byHand.model = true; changeSettings(s === modelSel); return; }
      if (s === folderSel) {
        if (startsWithAnother()) return;
        notes.refresh(folderSel.value);
        startIn();
      } else byHand.model = true;
      savePrefs(); showPayg(); updateFullMode(); syncHeaderContext(); syncComposer();
    });
  });
  if (resumeSel) {
    resumeSel.addEventListener("change", function () {
      var o = resumeSel.options[resumeSel.selectedIndex];
      if (!o || !o.value) { syncComposer(); return; }
      if (o.dataset.folder && folderSel.querySelector('option[value="' + CSS.escape(o.dataset.folder) + '"]')) {
        folderSel.value = o.dataset.folder;
      }
      if (o.dataset.model && modelSel.querySelector('option[value="' + CSS.escape(o.dataset.model) + '"]')) {
        modelSel.value = o.dataset.model;
        setEfforts();
      }
      if (o.dataset.effort && effortSel.querySelector('option[value="' + CSS.escape(o.dataset.effort) + '"]')) {
        effortSel.value = o.dataset.effort;
      }
      showPayg(); updateFullMode(); syncHeaderContext(); syncComposer();
    });
  }
  root.querySelectorAll("[data-mode]").forEach(function (r) {
    r.addEventListener("change", function () { updateFullMode(); syncComposer(); });
  });
  function lock(info) {
    // The model and effort can change between turns (GN-46); the folder, the mode
    // and a resumed session stay what the conversation started with.
    [folderSel, resumeSel].forEach(function (s) { if (s) s.disabled = !!info; });
    // The mode can change between turns too (GN-46); updateFullMode decides whether
    // All permissions is offered for this model and this computer.
    if (confirmRadio) confirmRadio.disabled = false;
    root.classList.toggle("is-started", !!info);
    if (fixed) fixed.hidden = !info;
    if (restartItem) restartItem.hidden = !info;
    if (info) speedSel.value = info.fast ? "fast" : "";
    folderMoved();
    if (info) {
      restoreModel(info.model);
      modelSel.value = info.model;
      setEfforts();
      effortSel.value = info.effort;
      if (info.mode === "full" && fullRadio) fullRadio.checked = true;
      else if (info.mode === "host" && hostRadio) hostRadio.checked = true;
      else if (confirmRadio) confirmRadio.checked = true;
      var msg = T.fixed.replace("{model}", info.model).replace("{folder}", info.folder);
      if (fixedText) fixedText.textContent = msg; else if (fixed) fixed.textContent = msg;
      if (fullBadge) fullBadge.hidden = info.mode !== "full";      // "On this computer" is said once, in the message box (HX-126)
      if (webBadge) webBadge.hidden = !info.open_web;
    } else {
      if (fullBadge) fullBadge.hidden = true;
      if (webBadge) webBadge.hidden = true;
      openWeb = false;          // a new chat starts with "Open web" off (GN-193)
      if (confirmRadio) confirmRadio.checked = true;
      if (resumeSel) resumeSel.value = "";
      if (!modelSel.value && groups.length) chooseCatalog(groups[0].dataset.catalogKey);
    }
    showPayg();
    updateFullMode();
    if (info) asks.set(info.asks); else asks.start("");
    syncHeaderContext(info);
    syncComposer();
    context = info ? info.context || null : null;
    renderContext();
    if (!info) setCache(null); else setCache(info.cache);
    renderGoal(info ? info.goal : threadId ? goalSeen : null);      // HX-92: its agent closed; the goal waits all the same
  }
  // A new model or effort for a running conversation (GN-46). It is asked between
  // turns; the agent switches and says what is now in force, and the line it adds
  // to the conversation arrives with the next events.
  var changing = false, picking = false;
  function changeSettings(modelChanged) {
    if (!chat || busy || changing) { lock(chat); return; }
    if (modelSel.value === chat.model && effortSel.value === chat.effort) return;
    var mine = view, target = chat;
    var body = modelChanged ? { model: modelSel.value, effort: effortSel.value } : { effort: effortSel.value };
    changing = picking = true;
    form.setAttribute("aria-busy", "true");
    syncComposer();
    syncSend();
    setStatus(T.settings_changing);
    api("/api/agents/" + encodeURIComponent(chat.id) + "/settings", body)
      .then(function (info) {
        if (mine !== view || chat !== target) return;
        Object.assign(chat, info);
        listen();
      })
      .catch(function (e) {
        if (mine !== view || chat !== target) return;
        note("warn", T.settings_failed.replace("{error}", e.message || ""));
        if (e.status === 404) { forget(); lock(null); }
      })
      .then(function () {
        if (mine !== view) return;
        changing = picking = false;
        form.removeAttribute("aria-busy");
        if (chat) lock(chat);
        if (modelChanged) refreshQuota();
        setStatus("");
        syncSend();
      });
  }
  // A model's name as its option shows it, even when another family is on the list.
  function modelLabel(m) {
    for (var i = 0; i < groups.length; i++) {
      var opt = Array.from(groups[i].children).find(function (o) { return o.value === m; });
      if (opt) return (opt.textContent || "").trim() || m;
    }
    return m;
  }
  // Confirm <-> All permissions in a running conversation (GN-46): a new session in
  // the other mode, given the conversation so far with the next message.
  // `web` (GN-193) turns Confirm's "Open web" on or off: also a new container.
  function changeMode(mode, web) {
    if (!chat || busy || changing) return;
    var mine = view;
    changing = true;
    syncComposer();
    setStatus(T.mode_changing);
    if (source) { source.close(); source = null; }
    var body = { mode: mode };
    if (web !== undefined) body.open_web = !!web;
    api("/api/agents/" + encodeURIComponent(chat.id) + "/mode", body)
      .then(function (info) {
        if (mine !== view) return;
        chat = info;
        after = 0;
        try { localStorage.setItem(STORE, JSON.stringify({ id: chat.id, thread_id: threadId })); } catch (e) {}
        listen();
      })
      .catch(function (e) {
        if (mine !== view) return;
        note("warn", T.mode_failed.replace("{error}", e.message || ""));
        if (e.status === 404) { forget(); lock(null); }
      })
      .then(function () {
        if (mine !== view) return;
        changing = false;
        if (chat) lock(chat);
        setStatus("");
      });
  }
  function modeText(before, mode) {
    return (mode === "full" ? T.mode_changed_full : mode === "host" ? T.mode_changed_host : T.mode_changed_confirm);
  }

  function settingsText(ev) {
    // The effort as its chip names it ("Alto", "Por defecto").
    var option = allEfforts.find(function (o) { return o.value === ev.effort; });
    var effort = option ? (option.textContent || "").trim() : (ev.effort === "default" ? T.settings_effort_default : ev.effort);
    var msg = T.settings_changed.replace("{model}", modelLabel(ev.model)).replace("{effort}", effort);
    return ev.resolved ? msg + " (" + ev.resolved + ")" : msg;
  }

  // HX-30: under the conversation while a turn runs: how long it has been, and the step.
  var nowEl = $("[data-turn-now]"), nowTimer = 0, nowFrom = 0;
  function showNow(on, since) {
    if (!nowEl) return;
    if (since) nowFrom = since;
    clearInterval(nowTimer);
    nowEl.hidden = !on;
    root.classList.toggle("is-working", on);
    if (!on) log.querySelectorAll(".is-live").forEach(function (body) { body.classList.remove("is-live"); });
    if (!on) { nowFrom = 0; nowEl.querySelector("[data-turn-step]").textContent = ""; return; }
    if (!nowFrom) nowFrom = Date.now();
    var tick = function () { nowEl.querySelector("[data-turn-time]").textContent = T.turn_working.replace("{time}", BC.fmtDuration(Date.now() - nowFrom)); };
    tick();
    nowTimer = setInterval(tick, 1000);
  }
  var busyAt = 0;
  function setBusy(on) {
    var was = busy;
    busy = on;
    if (was !== on) document.dispatchEvent(new CustomEvent("huo:busy", { detail: !!on }));       // HX-82
    if (was !== on) showNow(on);
    // HX-59: it ended while he looks elsewhere. An old turn read again on opening ends at once: no sound.
    if (on && !was) { busyAt = Date.now(); if (window.HuoMore) window.HuoMore.forget(); }
    else if (was && !on && Date.now() - busyAt > 1500) {
      if (window.HuoNotices) window.HuoNotices.away("done");
      if (window.HuoMore && chat && chat.alive !== false) window.HuoMore.ended(threadId);     // HX-60: his next message, suggested
    }
    syncSend();
    renderContext();
    renderCold();
    // The model and effort chips open and close with the turn (GN-46).
    if (was !== on) {
      syncComposer();
      if (composer) composer.redraw("mode");      // open since before: its places wait for the turn, and now do not
    }
  }

  // --------------------------------------------------------------- goal
  // A goal keeps the agent going (CH-05): the server sends "continue" after a
  // turn that did not meet it, up to a cap. The page picks the cap for the
  // next message, shows the count, and can end it.
  var goalTurns = 0;      // the cap chosen for the next message; 0 is an ordinary message
  var goalCheck = "";     // AO-13: the owner's named check the goal ends on ("" = the agent's word)
  // The checks the owner listed for the chosen folder (names only, from the page).
  function goalChecks() {
    var all = (boot && boot.goal_checks) || {};
    return (folderSel && all[folderSel.value]) || [];
  }
  function goalResultText(goal) {
    var name = goal.check, r = goal.result;
    if (goal.checking) return T.goal_check_running.replace("{name}", name);
    if (!r) return T.goal_check_waiting.replace("{name}", name);
    var key = r.outcome === "pass" ? "goal_check_pass" : r.outcome === "fail" ? "goal_check_fail" : "goal_check_error";
    return T[key].replace("{name}", name).replace("{turn}", r.turn)
      .replace("{code}", r.exit_code === null || r.exit_code === undefined ? "-" : r.exit_code);
  }
  var goalSeen = null, goalOpen = false;
  function renderGoal(goal) {
    var box = $("[data-goal]");
    if (!box) return;
    if (!goal || !goalSeen || goal.objective !== goalSeen.objective) goalOpen = false;
    goalSeen = goal || null;
    // HX-92: one he paused, or that stopped before it was met, stays here to go on with it.
    var active = !!(chat && goal && goal.state === "active"), waits = !!goal && !active && !goal.quiet
      && (goal.state === "paused" || goal.state === "ended" && ["done", "met", "ended"].indexOf(goal.reason) < 0);
    box.hidden = !active && !waits;
    box.classList.toggle("is-waiting", waits);
    box.replaceChildren();
    if (box.hidden) return;
    box.appendChild(el("span", "cc-goal-label", active ? T.goal : goal.state === "paused" ? T.goal_paused : T.goal_stopped));
    box.appendChild(el("span", "cc-goal-count", T.goal_count.replace("{n}", goal.used).replace("{max}", goal.max)));
    // A long one is cut: a press shows it whole.
    var words = el("button", "cc-goal-text");
    words.appendChild(el("span", "", goal.objective));
    words.type = "button";
    words.title = T.goal_whole;
    words.setAttribute("aria-expanded", String(goalOpen));
    words.addEventListener("click", function () { goalOpen = !goalOpen; words.setAttribute("aria-expanded", String(goalOpen)); });
    box.appendChild(words);
    if (goal.check) {
      var r = goal.result, tone = goal.checking || !r ? "" : r.outcome === "pass" ? " is-good" : " is-bad";
      box.appendChild(el("span", "cc-goal-check" + tone, goalResultText(goal)));
    }
    function button(words, press) {
      var b = el("button", "cc-goal-end", words);
      b.type = "button";
      b.addEventListener("click", function () {
        b.disabled = true;
        press().catch(function (e) { if (e.left) return; note("warn", T.error + " " + e.message); b.disabled = false; });
      });
      box.appendChild(b);
    }
    function tell(what) {
      return api(chat ? "/api/agents/" + encodeURIComponent(chat.id) + "/goal/" + what
        : "/api/agents/threads/" + encodeURIComponent(threadId) + "/goal/stop").then(function (info) { renderGoal(info.goal); })
        .catch(function (e) {
          // It closed after half an hour of silence, and nothing here said so.
          if (e.status !== 404 || !chat || !threadId || what === "pause") throw e;
          leave();
          return what === "stop" ? tell(what) : ensureChat().then(function () { return tell(what); });
        });
    }
    if (active) button(T.goal_pause, function () { return tell("pause"); });
    else button(T.goal_go_on, async function () {
      var idle = !busy, mine = view;
      if (idle) setBusy(true);
      try { await ensureChat(); await tell("resume"); } catch (e) {
        var s = log.querySelector(".ag-starting"); if (s) s.remove();
        if (idle && !e.left) setBusy(false);
        throw e;
      }
      if (idle || !source) follow(mine);        // it was listening to the one that closed
    });
    button(T.goal_end_btn, function () { return tell("stop"); });
  }
  function goalEndText(reason, detail) {
    return (T["goal_end_" + reason] || T.goal_end_ended).replace("{detail}", detail || "").trim();
  }
  // What the owner wrote as a goal carries a small label; an automatic "continue" is drawn apart.
  // HX-54: the names of what went with a message are in its text; here the files themselves are shown.
  function withoutNames(value, files) {
    if (!files || !files.length) return value;
    var names = files.map(function (f) { return "[" + f.name.replace(/\.pdf\.txt$/, ".pdf") + "]"; });
    return value.split("\n").filter(function (line) { return names.indexOf(line) < 0 && !/^\[\d+ image\(s\)\]$/.test(line); }).join("\n").trim();
  }
  // HX-79: what a recurring template sent, by its time or because its address was called, with the way to it.
  function byWhat(sched) { return /^wf-/.test(sched.id) ? T.by_flow : sched.hook ? T.by_hook : T.by_timer; }
  function schedLink(words, sched) {
    var a = el("a", "", words.replace("{who}", sched.name || "?"));
    // HX-80: a step of a workflow says its run and its line, "wf-1a2b3c4d.12".
    a.href = /^wf-/.test(sched.id) ? "/tasks/workflows?run=" + encodeURIComponent(sched.id.split(".")[0]) : "/tasks/recurring#tpl-" + encodeURIComponent(sched.id);
    return a;
  }
  function savedSched(meta) {
    var found = /^(timer|hook):([a-f0-9]{8}|wf-[a-f0-9]{8}\.\d+):(.*)$/.exec(meta || "");
    return found ? { hook: found[1] === "hook", id: found[2], name: found[3] } : null;
  }
  function userMessage(saved, goal, n, max, step, files, by, sched) {
    var textShown = withoutNames(saved, files);
    var auto = goal === "continue" || !!step || !!by || !!sched;
    if (!auto) lastOwnText = textShown;       // what "Switch to" carries to another agent (GN-116)
    var box = add(el("article", "msg msg-user" + (by || sched ? " msg-auto msg-by" : auto ? " msg-auto" : "")));
    if (by || sched) {                        // HX-78: another agent's, not his: nothing to edit or go back to
      var who = el("div", "msg-tag");
      who.append(window.HuoIcon.el(by ? "bot" : sched.hook ? "globe" : "clock"), by ? T.by_msg.replace("{who}", by) : schedLink(byWhat(sched), sched));
      box.appendChild(who);
    }
    if (goal === "start") box.appendChild(el("div", "msg-tag", T.goal));
    if (step) box.appendChild(el("div", "msg-tag", T.step_title));
    var shown = goal === "continue" ? T.goal_continue.replace("{n}", n).replace("{max}", max)
      : step ? (step === "done" ? T.step_msg_done : T.step_msg_skipped).replace("{what}", textShown) : textShown;
    var bodyEl = el("div", "msg-body", shown);
    if (files && files.length) attachments.renderSent(box, files);
    if (shown || !(files && files.length)) box.appendChild(bodyEl);
    if (!auto || by || sched) BC.foldLong(bodyEl, auto ? shown : BC.foldNotes(bodyEl, shown), T);
    if (!auto) {
      var meta = box.appendChild(el("p", "msg-meta msg-user-meta"));
      BC.attachCopyButton(meta, function () { return textShown; }, T);
      var back = BC.answerAction("edit", T.rw_btn);
      back.setAttribute("data-msg-rewind", "");
      back.addEventListener("click", function () { editFrom(box, saved, back, files); });
      meta.appendChild(back);
      var seen = BC.answerAction("diff", T.turn_changes);        // HX-65
      seen.setAttribute("data-msg-changes", "");
      seen.addEventListener("click", function () {
        messageId(box, saved).then(function (id) { window.HuoPanel.open("changes", { message: Number(id) }); })
          .catch(function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
      });
      meta.appendChild(seen);
      sentHere.push({ box: box, saved: saved, files: files });
      if (window.HuoPromptLink && textShown) {                   // HX-88
        var share = BC.answerAction("link", T.ans.prompt_link);
        share.setAttribute("data-msg-link", "");
        share.addEventListener("click", function () { window.BatonNotify.copyAndTell(window.HuoPromptLink(textShown)); });
        meta.appendChild(share);
      }
      var two = BC.answerAction("columns", T.cmp_btn);
      two.setAttribute("data-msg-compare", "");
      two.addEventListener("click", function () {
        messageId(box, saved).then(function (id) { compareFrom(textShown, id, box); })
          .catch(function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
      });
      meta.appendChild(two);
    }
    return box;
  }

  // ------------------------------------------------------ edit from here (HX-22)
  // The chat goes on from before one of his messages, whose text returns to the box. What it
  // would do to the files is asked first and shown by name; nothing changes before he picks.
  var sentHere = [];
  // HX-65: the same from the panel's list of turns, by the message's id.
  window.HuoRewind = function (id, opener) {
    api("/api/chat-threads/" + encodeURIComponent(threadId), null, "GET").then(function (th) {
      var saved = (th.messages || []).filter(function (m) { return m.role === "user" && (!m.meta || m.meta === "goal"); });
      var own = Array.from(log.querySelectorAll(".msg-user:not(.msg-auto)"));
      var at = saved.findIndex(function (m) { return m.id === id; }), box = at < 0 ? null : own[own.length - (saved.length - at)];
      var one = sentHere.find(function (each) { return each.box === box; });
      if (!one || String(saved[at].content).trim() !== String(one.saved).trim()) throw new Error(T.error);
      box.dataset.messageId = String(id);
      editFrom(box, one.saved, opener, one.files);
    }).catch(function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
  };
  function messageId(box, shown) {
    if (box.dataset.messageId) return Promise.resolve(box.dataset.messageId);
    // A message of this visit has no id on the page: find it by its place from the end.
    var own = Array.prototype.filter.call(log.querySelectorAll(".msg-user:not(.msg-auto)"), function () { return true; });
    var fromEnd = own.length - own.indexOf(box);
    return api("/api/chat-threads/" + encodeURIComponent(threadId), null, "GET").then(function (th) {
      var saved = (th.messages || []).filter(function (m) { return m.role === "user" && (!m.meta || m.meta === "goal"); });
      var hit = saved[saved.length - fromEnd];
      if (!hit || String(hit.content).trim() !== String(shown).trim()) throw new Error(T.error);
      return (box.dataset.messageId = String(hit.id));
    });
  }
  function fileList(title, paths) {
    var box = el("div", "rw-files");
    box.appendChild(el("p", "", title.replace("{n}", paths.length)));
    var list = box.appendChild(el("ul"));
    paths.slice(0, 8).forEach(function (p) { list.appendChild(el("li", "", p)); });
    if (paths.length > 8) list.appendChild(el("li", "muted", T.rw_more.replace("{n}", paths.length - 8)));
    return box;
  }
  function editFrom(box, shown, opener, sent) {
    if (!threadId) return;
    var dialog = el("dialog", "worker-dialog rw-dialog"), plan = null, id = "";
    var head = el("h3", "", T.rw_title), files = el("div", "rw-plan"), actions = el("div", "worker-dialog-actions");
    head.id = "rw-title";
    dialog.setAttribute("aria-labelledby", head.id);
    files.setAttribute("role", "status");
    files.appendChild(el("p", "muted small", T.rw_loading));
    var no = el("button", "btn ghost", T.rw_cancel), only = el("button", "btn ghost", T.rw_only), all = el("button", "btn", T.rw_files);
    [no, only, all].forEach(function (b) { b.type = "button"; actions.appendChild(b); });
    only.disabled = true;
    all.hidden = true;
    dialog.append(head, el("p", "", T.rw_body), files, actions);
    no.addEventListener("click", function () { dialog.close(); });
    dialog.addEventListener("close", function () { dialog.remove(); if (opener.isConnected) opener.focus(); });
    document.body.appendChild(dialog);
    dialog.showModal();
    no.focus();
    function wrong(e) { files.replaceChildren(el("p", "warn", (e && e.message) || T.error)); }
    function look() {
      return messageId(box, shown).then(function (found) {
        id = found;
        return api("/api/chat-threads/" + encodeURIComponent(threadId) + "/rewind?message=" + encodeURIComponent(id), null, "GET");
      }).then(function (got) {
        plan = got;
        only.disabled = false;
        files.replaceChildren();
        if (got.why) { files.appendChild(el("p", "muted small", got.why)); return; }
        if (got.back.length) files.appendChild(fileList(T.rw_back, got.back));
        if (got.removed.length) files.appendChild(fileList(T.rw_removed, got.removed));
        if (got.kept.length) files.appendChild(fileList(T.rw_kept, got.kept));
        all.hidden = !(got.back.length + got.removed.length);
        if (all.hidden && !got.kept.length) files.appendChild(el("p", "muted small", T.rw_same));
      });
    }
    function go(withFiles) {
      [only, all].forEach(function (b) { b.disabled = true; });
      api("/api/chat-threads/" + encodeURIComponent(threadId) + "/rewind", { message: id, stamp: withFiles ? plan.stamp : "" })
        .then(function (res) {
          window.BatonDrafts.stash(draftKey(res.thread), withoutNames(res.text, sent));
          try { sessionStorage.setItem("huo-rewound", JSON.stringify({ thread: res.thread, undo: res.undo, files: res.files, bring: sent || [] })); }
          catch (e) { /* silent: without the message there is no Undo, the chat is in Archived */ }
          window.location.href = res.href;
        }).catch(function (e) {
          all.disabled = false;
          // The files moved while he read: the new plan takes the place of the old one.
          look().then(function () { files.prepend(el("p", "warn", e.message)); }).catch(wrong);
        });
    }
    only.addEventListener("click", function () { go(false); });
    all.addEventListener("click", function () { go(true); });
    look().catch(wrong);
  }
  // On the page it leads to: say what happened, with Undo while he has not written.
  function tellRewound() {
    var done = null;
    try { done = JSON.parse(sessionStorage.getItem("huo-rewound") || "null"); sessionStorage.removeItem("huo-rewound"); }
    catch (e) { return; }
    if (!done || done.thread !== threadId) return;
    if (done.bring && done.bring.length) attachments.bring(done.bring);       // its pictures and files too
    if (!window.BatonNotify) return;
    var said = !done.files ? T.rw_done : done.files === 1 ? T.rw_done_one : T.rw_done_files.replace("{n}", done.files);
    window.BatonNotify.toast(said, { kind: "info", ms: 20000, action: { label: T.undo, onClick: function () {
      api("/api/chat-threads/" + encodeURIComponent(done.thread) + "/rewind/undo", { undo: done.undo })
        .then(function (res) { window.location.href = res.href; })
        .catch(function (e) { window.BatonNotify.toast(e.message || T.error, { kind: "bad" }); });
    } } });
  }

  // ------------------------------------------------------------ context
  // How full the agent's context is and "Compact and continue" (CH-04). The
  // figures are the agent's own. Compacting only ever starts with this click.
  var context = null;
  function renderContext() {
    var meter = $("[data-ctx-meter]");
    if (!meter) return;
    var c = chat && context ? context : {};
    var used = c.used || 0, limit = c.limit || 0;
    var canCompact = !!(c.can_compact && used);
    meter.hidden = !used;
    if (!used) return;
    var pct = limit ? Math.min(100, Math.round(used / limit * 100)) : 0;
    var offer = pct >= 80;
    meter.classList.toggle("is-warn", offer && pct < 90);
    meter.classList.toggle("is-bad", pct >= 90);
    $("[data-ctx-text]").textContent = T.ctx_label + ": " + BC.formatTokens(used) +
      (limit ? " / " + BC.formatTokens(limit) + " · " + pct + "%" : "");
    $("[data-ctx-bar]").hidden = !limit;
    $("[data-ctx-fill]").style.width = pct + "%";
    var button = $("[data-ctx-compact]");
    button.hidden = !canCompact;
    meter.classList.toggle("has-compact", canCompact);
    button.disabled = !!busy;
    button.classList.toggle("is-offer", offer);
    button.textContent = offer ? T.ctx_compact_go : T.ctx_compact;
    button.title = (offer ? T.ctx_offer.replace("{pct}", pct) + " " : "") + T.ctx_compact_help;
    drawCard();
  }
  // HX-92: pressed, it says what those tokens are: read from the cache, new, its answer, and what is left.
  var card = $("#ctx-card"), count = function (n) { return n.toLocaleString(document.documentElement.lang || undefined); };
  function drawCard() {
    if (!card || !card.matches(":popover-open")) return;
    var used = context ? context.used : 0, limit = context && context.limit || 0, parts = context && context.parts, words = T.ctx_card;
    if (!chat || !used) { card.hidePopover(); return; }
    var rows = parts ? [["cached", parts.cached], ["fresh", parts.fresh], ["answer", parts.answer]] : [["used", used]];
    var bar = el("span", "ctx-parts"), list = el("dl", "ctx-rows");
    rows.concat(limit > used ? [["free", limit - used]] : []).forEach(function (row) {
      var name = el("dt", "is-" + row[0], words[row[0]]);
      if (row[0] !== "free" && limit) { var part = el("i", "is-" + row[0]); part.style.width = Math.min(100, row[1] / limit * 100) + "%"; bar.appendChild(part); }
      list.append(name, el("dd", "", count(row[1])));
    });
    bar.hidden = !limit;
    card.replaceChildren(el("h3", "", words.window), bar, list);
    if (limit && context.can_compact && Number(card.dataset.own)) card.appendChild(el("p", "small muted", words.own_at.replace("{pct}", card.dataset.own)));
    var at = $("[data-ctx-text]").getBoundingClientRect();
    card.style.left = Math.max(8, Math.min(at.right - card.offsetWidth, innerWidth - card.offsetWidth - 8)) + "px";
    card.style.top = Math.max(8, at.top - card.offsetHeight - 6) + "px";
    card.style.visibility = "";
  }
  if (card) {
    card.addEventListener("beforetoggle", function () { card.style.visibility = "hidden"; });      // until it has its place
    card.addEventListener("toggle", drawCard);
    window.addEventListener("resize", drawCard);
  }
  function compactedText(before, after) {
    return before && after
      ? T.ctx_compacted_to.replace("{before}", BC.formatTokens(before)).replace("{after}", BC.formatTokens(after))
      : T.ctx_compacted;
  }
  var compactButton = $("[data-ctx-compact]");
  if (compactButton) compactButton.addEventListener("click", function () {
    if (!chat || busy) return;
    var mine = view;
    setBusy(true);
    api("/api/agents/" + encodeURIComponent(chat.id) + "/compact")
      .then(function () { follow(mine); })
      .catch(function (e) { note("warn", T.error + " " + e.message); setBusy(false); });
  });
  // "Compact first, then send" (GN-166): from 80 % of the context, sending asks first.
  // Compacting runs as its own turn; the message is then queued on the server, so it
  // goes right after a compaction the agent confirmed, and waits (held) after one that
  // failed. "Send anyway" is not asked again until the context reaches the next band
  // (90 %) or is compacted. Never automatic: both are the owner's tap.
  var declinedBand = 0, choiceBox = null;
  function contextPct() {
    var c = chat && context ? context : {};
    return c.used && c.limit ? Math.min(100, Math.round(c.used / c.limit * 100)) : 0;
  }
  function closeChoice() {
    if (choiceBox) choiceBox.remove();
    choiceBox = null;
  }
  function offerCompact(content, imgs, docs, files) {
    var pct = contextPct();
    var band = pct >= 90 ? 90 : pct >= 80 ? 80 : 0;
    if (!band || band <= declinedBand || goalTurns || !(context && context.can_compact)) return false;
    closeChoice();
    var box = el("div", "ctx-choice");
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", T.ctx_send_title.replace("{pct}", pct));
    box.appendChild(el("p", "", T.ctx_send_title.replace("{pct}", pct)));
    box.appendChild(el("p", "small muted", T.ctx_send_help));
    var actions = el("div", "ctx-choice-actions");
    function choice(label, cls, run) {
      var b = el("button", "btn small " + cls, label);
      b.type = "button";
      b.addEventListener("click", run);
      actions.appendChild(b);
      return b;
    }
    var first = choice(T.ctx_send_compact, "ctx-choice-compact", function () {
      closeChoice();
      if (!chat || busy) return;
      setBusy(true);
      api("/api/agents/" + encodeURIComponent(chat.id) + "/compact")
        .then(function () { listen(); enqueue(content, imgs, docs, files); })
        .catch(function (e) { note("warn", T.error + " " + e.message); setBusy(false); });
    });
    choice(T.ctx_send_anyway, "ghost ctx-choice-send", function () {
      declinedBand = band;
      closeChoice();
      ask();
    });
    choice(T.ctx_send_cancel, "ghost ctx-choice-cancel", function () { closeChoice(); text.focus(); });
    box.appendChild(actions);
    box.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { ev.preventDefault(); closeChoice(); text.focus(); }
    });
    form.parentNode.insertBefore(box, form);
    choiceBox = box;
    first.focus();
    return true;
  }

  // ------------------------------------------------------- cold cache (TL-20)
  // Claude keeps a conversation in its prompt cache for a while after each answer
  // (`ttl`: 1 h or 5 min). Past it, a long conversation is read again at full price,
  // so beside Send: "May be cold · 240k tokens · Compact first / Keep". The server
  // counts how long is left (`left_s`), so this clock is never compared with its.
  // Never automatic: both buttons are the owner's tap.
  var coldChip = $("[data-cold-chip]"), cache = null, coldTimer = 0, coldKept = false;
  function setCache(c) {
    if (!c || !c.ttl) {
      if (c === null) { clearTimeout(coldTimer); cache = null; renderCold(); }
      return;                       // an agent that does not say keeps what is known
    }
    var coldAt = Date.now() + (c.left_s == null ? c.ttl : c.left_s) * 1000;
    // The same answer seen again (lock() runs often): keep "Keep".
    if (cache && cache.used === (c.used || 0) && cache.ttl === c.ttl && Math.abs(cache.coldAt - coldAt) < 5000) return;
    clearTimeout(coldTimer);
    cache = { used: c.used || 0, ttl: c.ttl, coldAt: coldAt };
    coldKept = false;
    var wait = coldAt - Date.now();
    if (wait > 0) coldTimer = setTimeout(renderCold, Math.min(wait + 500, 2147483000));
    renderCold();
  }
  function isCold() {
    return !!(cache && cache.used >= (T.cold_from || 200000) && Date.now() >= cache.coldAt);
  }
  function renderCold() {
    if (!coldChip) return;
    var show = isCold() && !coldKept && !busy && !changing && !goalTurns;
    coldChip.hidden = !show;
    if (!show) return;
    var said = T.cold_text.replace("{tokens}", BC.formatTokens(cache.used));
    $("[data-cold-text]").textContent = said;
    coldChip.setAttribute("aria-label", said);
    coldChip.title = T.cold_help.replace("{ttl}", cache.ttl >= 3600 ? T.cold_ttl_long : T.cold_ttl_short);
  }
  // "Keep": the message goes as written, and the 80 % question is not asked on top.
  function keepCold() {
    coldKept = true;
    renderCold();
    var pct = contextPct();
    if (pct >= 80) declinedBand = Math.max(declinedBand, pct >= 90 ? 90 : 80);
    if (hasDraft()) ask(); else text.focus();
  }
  // "Compact first": the agent compacts (starting it again for a closed chat), then the
  // draft waits in the queue and goes right after, as with "Compact first, then send".
  async function compactCold() {
    if (busy || attachments.busy()) return;
    var content = attachments.words(text.value.trim()), imgs = attachments.list(), docs = attachments.docs(), files = attachments.files();
    coldKept = true;
    closeChoice();
    setBusy(true);
    try {
      await ensureChat();
      if (!(chat.context && chat.context.can_compact)) {
        // This agent cannot compact now: nothing is lost, the message goes as written.
        setBusy(false);
        if (content || imgs.length || docs.length || files.length) ask();
        return;
      }
      await api("/api/agents/" + encodeURIComponent(chat.id) + "/compact");
      listen();
      if (content || imgs.length || docs.length || files.length) enqueue(content, imgs, docs, files);
    } catch (e) {
      if (e.left) return;
      var s = log.querySelector(".ag-starting"); if (s) s.remove();
      note("warn", T.error + " " + e.message);
      if (e.status === 404) { forget(); lock(null); }
      setBusy(false);
    }
  }
  if (coldChip) {
    coldChip.querySelector("[data-cold-keep]").addEventListener("click", keepCold);
    coldChip.querySelector("[data-cold-compact]").addEventListener("click", compactCold);
  }

  // ------------------------------------------------------- quota chip (TL-20)
  // Beside the agent and model: "62 % left · resets 14:00" for this chat's quota,
  // the window with the least left; its age when the reading is old, and the warning
  // style from 90 % used. The server picks the window; the time is written here, in
  // this device's clock.
  var quotaChip = $("[data-quota-chip]"), quotaAsk = 0;
  function resetClock(at) {
    var d = new Date(at * 1000), now = new Date(), lang = document.documentElement.lang || undefined;
    var time = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === now.toDateString() ? time
      : d.toLocaleDateString(lang, { weekday: "short" }) + " " + time;
  }
  // HX-73: what is left or what is used, as he chose on Quotas for this device.
  function limitText(q) {
    var used = false;
    try { used = localStorage.getItem("huo-limits-as") === "used"; } catch (e) { /* silent: what is left, as always */ }
    return used ? T.qchip_used.replace("{pct}", q.used) : T.qchip_left.replace("{pct}", q.left);
  }
  function renderQuota(q) {
    if (!quotaChip) return;
    quotaChip.hidden = !q;
    if (!q) return;
    var parts = [q.exhausted ? T.quota_exhausted : limitText(q)];
    if (q.resets_at) parts.push(T.qchip_resets.replace("{time}", resetClock(q.resets_at)));
    if (q.age) parts.push(T.qchip_read.replace("{age}", q.age));
    quotaChip.replaceChildren(el("strong", "", parts[0]));
    parts.slice(1).forEach(function (part) { quotaChip.append(" · ", el("span", "", part)); });
    quotaChip.classList.toggle("is-bad", !!q.exhausted);
    quotaChip.classList.toggle("is-warn", !!q.warn && !q.exhausted);
    quotaChip.title = T.qchip_title.replace("{window}", (T.qchip_kinds || {})[q.kind] || q.kind || "");
  }
  function refreshQuota() {
    if (!quotaChip) return;
    if (picking) return;
    var n = ++quotaAsk, model = chat ? chat.model : (modelSel.value || "");
    if (quotaChip.dataset.model !== model) {
      quotaChip.dataset.model = model;
      renderQuota(null);
    }
    fetch("/api/chat-quota?agent=" + encodeURIComponent(agent) + "&model=" + encodeURIComponent(model), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { if (n === quotaAsk) renderQuota(d && d.chip); })
      .catch(function (error) {
        if (n === quotaAsk) renderQuota(null);
        console.warn("Could not read chat quota", error.name);
      });
  }
  modelSel.addEventListener("change", refreshQuota);

  // While the agent works the button stops it, unless something is written:
  // then it adds the message to the queue.
  function hasDraft() { return !!(attachments.words(text.value.trim()) || attachments.list().length || attachments.docs().length || attachments.files().length); }
  function syncSend() {
    BC.setSendState(send, !busy ? "send" : hasDraft() ? "queue" : "stop", T);
    if (charCount) charCount();
    send.disabled = picking || !!providers?.busy();
  }

  // ------------------------------------------------------------- queue
  // Messages written during a turn wait on the server (so they survive a
  // reload and show on the phone too). This only draws what the server says.
  var queueBox = $("[data-queue]");
  // Workers (CH-07): a plan item or an answer sent to a task of the queue.
  // A result reaches the agent only through the composer, after a click.
  var workers = BC.createWorkers({
    root: root, log: log, csrf: csrf, T: T,
    onInsert: function () { empty.hidden = true; scroller.follow(false); },
    onGive: function (result) {
      text.value = text.value.trim() ? text.value.replace(/\s+$/, "") + "\n\n" + result : result;
      autosize(); syncSend(); text.focus();
    }
  });
  // HX-67: the pull request this conversation follows.
  var pulls = BC.createPulls ? BC.createPulls({
    box: $("[data-pull]"), log: log, csrf: csrf, thread: function () { return threadId; },
    onInsert: function () { empty.hidden = true; scroller.follow(false); },
    onGive: function (words, doc) {
      text.value = text.value.trim() ? text.value.replace(/\s+$/, "") + "\n\n" + words : words;
      attachments.restore({ documents: [doc] });
      autosize(); syncSend(); text.focus();
    }
  }) : { look: function () {}, renderSaved: function () { return false; } };
  // HX-79: what is on its way to this conversation, and sending what he wrote later.
  if (BC.createLater) BC.createLater({ box: $("[data-coming]"), text: text, csrf: csrf, thread: function () { return threadId; }, T: T });
  var planView = BC.createPlanView($("[data-plan]"), T, {
    itemAction: function (entry, li) {
      li.appendChild(workers.button(function () { return entry.content; }, "plan-worker", false));
    }
  });
  var newWorker = document.querySelector("[data-new-worker]");
  if (newWorker) newWorker.addEventListener("click", function () {
    var menu = newWorker.closest("details");
    var trigger = menu ? menu.querySelector("summary") : newWorker;
    if (menu) {
      menu.open = false;
      if (trigger) trigger.setAttribute("aria-expanded", "false");
    }
    workers.open("", trigger);
  });
  var notes = BC.createNotes({ csrf: csrf, T: T, thread: function () { return threadId; }, aide: function () { return aide; }, onChange: function () { syncComposer(); } });
  window.HuoNotes = { choice: notes.choice, choose: notes.choose, agent: agent, aide: function () { return aide; } };   // the Context tab (HX-06)
  function queueApi(id, action) {
    // HX-76: they also wait in a conversation whose agent closed: it opens again to take them.
    return ensureChat().then(function () {
      var of = chat.id;
      return api("/api/agents/" + encodeURIComponent(of) + "/queue/" + encodeURIComponent(id) + "/" + action).then(function (res) { res.of = of; return res; });
    });
  }
  // HX-118: the page hears of the queue twice, as an event and in the answer to his click, and in any order. An older
  // one does not come back over a newer one (`rev`), nor one of a conversation (`of`) he has left; and the same one is
  // not drawn again: his click would fall between the button that goes and the one that comes.
  var queueSeen = { of: "", rev: 0 }, queueNow = null, queueDrawn = "";
  function renderQueue(state, of) {
    if (!queueBox || (of && !(chat && chat.id === of))) return;
    if (state && state.rev) {
      if (chat && queueSeen.of === chat.id && state.rev < queueSeen.rev) return;
      queueSeen = { of: chat ? chat.id : "", rev: state.rev };
    }
    var items = (state && state.items) || [], drawn = items.length ? JSON.stringify([items, !!state.held]) : "";
    queueNow = state;
    if (drawn && drawn === queueDrawn) return;
    queueDrawn = drawn;
    queueBox.replaceChildren();
    queueBox.hidden = !items.length;
    if (!items.length) return;
    queueBox.classList.toggle("is-held", !!state.held);
    queueBox.appendChild(el("div", "cc-queue-head", state.held ? T.queue_held : T.queue_title));
    items.forEach(function (item) {
      var row = el("div", "cc-queue-item");
      var shown = item.step ? (item.step === "done" ? T.step_msg_done : T.step_msg_skipped).replace("{what}", item.text) : item.text;
      var body = el("div", "cc-queue-text", (item.by ? T.by_msg.replace("{who}", item.by) + ": " : item.sched ? byWhat(item.sched).replace("{who}", item.sched.name) + ": " : "") + shown);
      if (item.attachments) body.appendChild(el("span", "cc-queue-more", " " + T.queue_images.replace("%s", item.attachments)));
      row.appendChild(body);
      var actions = el("div", "cc-queue-actions");
      function button(label, cls, run) {
        var b = el("button", "btn ghost small" + (cls ? " " + cls : ""), label);
        b.type = "button";
        b.addEventListener("click", function () {
          actions.querySelectorAll("button").forEach(function (x) { x.disabled = true; });
          queueDrawn = "";                  // what comes next is drawn, the same or not: these buttons are off
          run().catch(function (e) { note("warn", T.error + " " + e.message); renderQueue(queueNow); });
        });
        actions.appendChild(b);
      }
      button(T.queue_now, "cc-queue-now", function () {
        return queueApi(item.id, "send").then(function (res) {
          renderQueue(res.queue, res.of);
          if (!chat || chat.id !== res.of) return;
          // A held queue had no turn running: one starts now, so follow it.
          if (res.outcome === "started") { setBusy(true); listen(); }
        });
      });
      // Editing takes the message back to the composer. Its images cannot come back, so no Edit
      // then; nor for the answer to a step, which is not something he wrote.
      if (!item.attachments && !item.step && !item.by && !item.sched) button(T.queue_edit, "", function () {
        return queueApi(item.id, "remove").then(function (res) {
          renderQueue(res.queue, res.of);
          text.value = res.text + (text.value.trim() ? "\n" + text.value : "");
          autosize(); syncSend(); text.focus();
        });
      });
      button(T.queue_remove, "", function () {
        return queueApi(item.id, "remove").then(function (res) { renderQueue(res.queue, res.of); });
      });
      row.appendChild(actions);
      queueBox.appendChild(row);
    });
  }
  function stopTurn() {
    if (busy && !chat && window.HuoSetup && window.HuoSetup.stop()) return;      // HX-90: its copy is still being made
    if (!(busy && chat)) return;
    var target = chat;
    // AO-08: with unfinished workers, Stop offers "Also cancel N workers" first.
    BC.askCancelWorkers(threadId, T.wreq_stop_title || "Stop the turn", T.wreq_stop || "Stop", document.activeElement)
      .then(function (a) {
        if (!a.go || target !== chat) return;
        return api("/api/agents/" + encodeURIComponent(target.id) + "/cancel" + (a.workers ? "?workers=1" : ""))
          .then(function (res) { if (res.queue) renderQueue(res.queue, target.id); if (a.workers) workers.refresh(); });
      })
      .catch(function () {});
  }

  var asks = window.HuoAsks.create({          // HX-62
    T: T, chat: function () { return chat; }, call: api, open: function () { composer.open("mode"); },
    place: function () { return (root.querySelector("[data-mode]:checked") || {}).value || "confirm"; },
    drawn: function () { if (composer) syncComposer(); }
  });

  composer = window.BatonChat.initComposerControls({
    root: root,
    labels: { locked: T.locked, filterModels: T.filter_models },
    chips: [
      { id: "agent", title: T.lbl_agent, select: agentSel, label: function () { return selectedLabel(agentSel); }, isLocked: function () { return !!chat; } },
      { id: "model", title: T.lbl_model, select: modelSel, label: function () { return chat && !picking ? modelLabel(chat.model) : selectedLabel(modelSel); }, isLocked: function () { return !!chat && (busy || changing); }, selectExtra: function () { return { activeModel: chat && chat.model, catalogTabs: catalogTabs(), isNew: function (model) { return newModels.indexOf(model) >= 0; }, star: window.HuoAgents && {
          name: window.HuoAgents.words.agm_fav, has: function (model) { return starred.indexOf(model) >= 0; },
          set: function (model, on) { return window.HuoAgents.mark(agent, model, "fav", on).then(renewModels); } } }; },
        browse: { agents: agentSel, allowed: canBrowse, pick: providers.pick, listOf: providers.listOf },
        settings: window.HuoAgents && { get href() { return "/settings#agent-" + agent; }, name: window.HuoAgents.words.agm_settings },
        opened: function (body) {
          // The line goes over the search and the list, inside what scrolls on a phone.
          if (window.HuoAgents) window.HuoAgents.notice(agent, body, function () {
            renewModels().then(function () { composer.redraw("model"); }).catch(function () { /* silent: the list he has still works */ });
          });
        },
        also: [{ title: T.lbl_effort, select: effortSel, label: function () { return effortSel.value && effortSel.value !== "default" ? selectedLabel(effortSel) : ""; }, isHidden: function () { return effortSel.options.length <= 1; } },
          { title: speedWords.agm_speed, select: speedSel, inline: true, hint: function () { return speedSel.value ? speedWords["agm_speed_hint_" + agent.replace("-", "_")] : ""; },
            label: function () { return speedSel.value ? speedWords.agm_fast : ""; }, isHidden: function () { return !canGoFast(); } }] },
      { id: "folder", title: T.lbl_folder, select: folderSel, label: function () { return shortFolder(folderSel); }, isLocked: function () { return !!chat; },
        more: function () { return [{ icon: "folder-add", text: T.project_add, run: function (from) { window.HuoProjects.open("sources", { from: from }); } }]; },
        settings: { href: "/settings#projects", name: T.projects } },
      {
        id: "mode", title: T.lbl_mode, shortcut: "Shift+Tab",
        label: function () {
          var name = hostRadio && hostRadio.checked ? T.host_label : fullRadio && fullRadio.checked ? T.full_label : T.confirm_label;
          if (asks.short() && matchMedia("(max-width: 959px)").matches) return asks.short();      // its colour still says the place
          return [name, asks.short(), !(hostRadio && hostRadio.checked) && webOn() ? T.open_web_label : ""].filter(Boolean).join(" · ");
        },
        tone: function () {
          if (hostRadio && hostRadio.checked) return "warn";
          if (fullRadio && fullRadio.checked) return "bad";
          return webOn() ? "warn" : "";
        },
        isLocked: function () { return !!chat && (changing || busy && !asks.levels().length); },
        renderPopover: function (body, close) {
          asks.draw(body, close);           // HX-62: first what changes at once; then the place, which is another session
          if (asks.levels().length > 1) body.appendChild(el("span", "cc-pop-title asks-place", T.asks_place));
          var modes = [
            { val: "confirm", radio: confirmRadio, title: T.confirm_label, desc: confirmDesc(), danger: false },
            { val: "full", radio: fullRadio, title: T.full_label, desc: fullNote ? fullNote.textContent : T.full_off, danger: true },
            { val: "host", radio: hostRadio, title: T.host_label, desc: T.host_help, danger: false, warn: true }
          ];
          // In a work folder only "On this computer" is offered (GN-144 answer 4).
          var workFolder = (function () {
            var f = folderSel && folderSel.options[folderSel.selectedIndex];
            return !!(containerConfirm && f && f.hasAttribute("data-work-folder"));
          })();
          modes.forEach(function (item) {
            if (!item.radio) return;
            if (workFolder && item.val !== "host") return;
            if (!chat && hostOnly() && item.val !== "host") return;
            var active = item.radio.checked;
            var row = el("button", "cc-pop-mode" + (active ? " is-active" : "") + (item.danger ? " is-danger" : "") + (item.warn ? " is-warn" : ""));
            row.type = "button";
            row.disabled = !!item.radio.disabled || !!chat && busy && !active;      // the place waits for the turn; what it asks does not
            if (active) row.setAttribute("aria-current", "true");
            var top = el("span", "cc-pop-mode-head");
            top.appendChild(el("span", "cc-pop-mode-title", item.title));
            if (active && window.HuoIcon) top.appendChild(el("span", "cc-pop-check")).appendChild(window.HuoIcon.el("check"));
            row.appendChild(top);
            if (item.desc) row.appendChild(el("span", "cc-pop-mode-desc", item.desc));
            row.addEventListener("click", function () {
              close(false);
              // In a running conversation it is a new session in the other mode (GN-46).
              if (chat) { if (chat.mode !== item.val) changeMode(item.val); return; }
              byHand.mode = true;
              item.radio.checked = true;
              updateFullMode();
              syncComposer();
              if (!text.disabled) text.focus();
            });
            body.appendChild(row);
          });
          // GN-193, GN-200: "Open web" for Confirm and All permissions in the container,
          // off by default. In a running chat it is a new container with the other
          // network, like a mode.
          if (!workFolder && webSwitchApplies()) {
            var on = webOn();
            var wrow = el("button", "cc-pop-mode cc-pop-web" + (on ? " is-active is-warn" : ""));
            wrow.type = "button";
            wrow.setAttribute("role", "switch");
            wrow.setAttribute("aria-checked", on ? "true" : "false");
            wrow.disabled = !!chat && busy;       // another container, so it waits for the turn like the places
            var whead = el("span", "cc-pop-mode-head");
            whead.appendChild(el("span", "cc-pop-mode-title", T.open_web_label + ": " + (on ? T.open_web_state_on : T.open_web_state_off)));
            wrow.appendChild(whead);
            wrow.appendChild(el("span", "cc-pop-mode-desc", on ? T.open_web_desc_on : T.open_web_desc_off));
            wrow.addEventListener("click", function () {
              close(false);
              if (chat) { changeMode(chat.mode, !on); return; }
              openWeb = !on;
              syncComposer();
              if (!text.disabled) text.focus();
            });
            body.appendChild(wrow);
          }
          if (chat) body.appendChild(el("p", "cc-pop-note muted small", T.mode_switch_help));
        }
      },
      {
        id: "notes", title: T.notes, label: function () { return notes.label(); }, tone: function () { return notes.tone(); },
        renderPopover: function (body, close) { notes.renderPopover(body, close); }
      },
      {
        id: "goal", title: T.goal,
        label: function () {
          if (!goalTurns) return T.goal_chip_off;
          return goalCheck ? T.goal_chip_check.replace("{n}", goalTurns).replace("{check}", goalCheck)
            : T.goal_chip_on.replace("{n}", goalTurns);
        },
        tone: function () { return goalTurns ? "warn" : ""; },
        renderPopover: function (body, close) {
          [0, 1, 3, 5, 10].forEach(function (n) {
            var active = goalTurns === n;
            var row = el("button", "cc-pop-mode" + (active ? " is-active" : "") + (n ? " is-warn" : ""));
            row.type = "button";
            if (active) row.setAttribute("aria-current", "true");
            var top = el("span", "cc-pop-mode-head");
            top.appendChild(el("span", "cc-pop-mode-title",
              !n ? T.goal_off : n === 1 ? T.goal_turns_one : T.goal_turns.replace("{n}", n)));
            if (active && window.HuoIcon) top.appendChild(el("span", "cc-pop-check")).appendChild(window.HuoIcon.el("check"));
            row.appendChild(top);
            if (!n) row.appendChild(el("span", "cc-pop-mode-desc", T.goal_off_desc));
            row.addEventListener("click", function () {
              goalTurns = n;
              syncComposer();
              close(false);
              if (!text.disabled) text.focus();
            });
            body.appendChild(row);
          });
          body.appendChild(el("p", "cc-pop-note muted small", T.goal_help));
          // AO-13: end the goal on one of the owner's checks for this folder, not on the agent's word.
          var names = goalChecks();
          if (goalCheck && names.indexOf(goalCheck) < 0) goalCheck = "";
          if (!goalTurns || !names.length) return;
          body.appendChild(el("p", "cc-goal-pop-head", T.goal_check_title));
          [""].concat(names).forEach(function (name) {
            var active = goalCheck === name;
            var row = el("button", "cc-pop-mode" + (active ? " is-active" : ""));
            row.type = "button";
            if (active) row.setAttribute("aria-current", "true");
            var top = el("span", "cc-pop-mode-head");
            top.appendChild(el("span", "cc-pop-mode-title", name || T.goal_check_none));
            if (active && window.HuoIcon) top.appendChild(el("span", "cc-pop-check")).appendChild(window.HuoIcon.el("check"));
            row.appendChild(top);
            row.addEventListener("click", function () {
              goalCheck = name;
              syncComposer();
              close(false);
              if (!text.disabled) text.focus();
            });
            body.appendChild(row);
          });
          body.appendChild(el("p", "cc-pop-note muted small", T.goal_check_help));
        }
      },
      { id: "resume", title: T.lbl_resume, select: resumeSel, label: function () { return selectedLabel(resumeSel); }, isHidden: function () { return !resumeSel || resumeSel.options.length <= 1; }, isLocked: function () { return !!chat; } }
    ],
    isBusy: function () { return !!busy; },
    onCancel: stopTurn,
    onCycleMode: function (openChip) {
      // HX-62: everything, everything but editing, its own reviewer and, before the first message, All permissions.
      var levels = asks.levels(), next = levels.indexOf(asks.level()) + 1;
      if (levels.length > 1 && (chat || next < levels.length)) { asks.choose(levels[next % levels.length]); return; }
      if (chat) return;
      asks.choose(levels[0]);
      if (fullRadio && !fullRadio.disabled) {
        byHand.mode = true;
        if (fullRadio.checked && confirmRadio) confirmRadio.checked = true;
        else fullRadio.checked = true;
        updateFullMode();
        syncComposer();
      } else {
        openChip("mode");
      }
    }
  });

  // ------------------------------------------------------------- history
  // The conversation on the screen. What waited for an answer while he went to another one must
  // not go on in it: `left()` is thrown, and says nothing.
  var view = 0;
  function left() { return Object.assign(new Error("left"), { left: true }); }
  function clearView(stays) {
    providers.reset();
    view++;
    changing = picking = false;
    form.removeAttribute("aria-busy");
    if (debateCopy) window.HuoCopy.restore(null);
    debateCopy = false;
    root.classList.remove("awaits-copy");
    if (stays !== true) sayAide(null);                  // HX-108: sent, and going on with another: of the same helper
    kept.stop();
    more = false;
    if (source) { source.close(); source = null; }
    closeAside();          // GN-164: a side question belongs to the chat it was asked from
    if (outbox) outbox.leave();
    liveFork = null;
    // HX-60: one at work goes on in the background, as when he opens another from the list.
    if (chat && !busy && !helpers.running() && stays !== true) api("/api/agents/" + encodeURIComponent(chat.id) + "/close").catch(function () {});
    forget();
    threadId = "";
    drafts.switchTo(draftKey(""));
    header.setThread("", "");
    document.dispatchEvent(new CustomEvent("huo:thread", { detail: { id: "" } }));
    retireLimit();
    closeChoice();
    declinedBand = 0;
    lastOwnText = "";
    notes.reset();
    toolsView.clear();
    helpers.clear();
    log.querySelectorAll(":scope > :not([data-empty])").forEach(function (n) { n.remove(); });
    sentHere = [];
    scroller.release();
    empty.hidden = false;
    sayWhere();
    after = 0; current = null;
    attachments.clear();
    text.disabled = send.disabled = false;
    renderQueue(null);
    enqueueing = false;
    sending();
    planView.set([]);
    workers.reset();
    setBusy(false);
    lock(null);
    folderMoved();
    sidebar.setActive("");
  }

  // HX-39: he deleted the copy, and the server ended the agent that was in it.
  document.addEventListener("huo:copy-gone", function (ev) {
    var gone = folderSel.querySelector('option[value="' + CSS.escape(ev.detail.key) + '"]');
    if (gone) gone.remove();
    folderSel.value = ev.detail.repo;
    if (resumeSel) resumeSel.value = "";
    if (source) source.close();
    source = null;
    setBusy(false);
    setStatus("");
    forget();
    lock(null);
    if (threadId) note("muted small cont-first", window.HuoCopy.gone());
    sayWhere();
    syncHeaderContext();
    syncComposer();
    sidebar.refresh(threadId);
  });

  // HX-32: the end of a long chat is drawn now, the answers above it right after, from the
  // newest up, in the time the page has free. Their height does not matter until they are
  // on the screen (content-visibility), so nothing moves.
  var DRAWN_NOW = 24, later = [], idle = window.requestIdleCallback || function (run) { return setTimeout(run, 1); };
  var holds = !!(window.CSS && CSS.supports("overflow-anchor", "auto") && CSS.supports("content-visibility", "auto"));
  function drawSaved(body, text, fromEnd) {
    if (!holds || fromEnd <= DRAWN_NOW) return BC.drawMd(body, text);
    later.push({ body: body, text: text });
  }
  function drawLater() {
    var until = performance.now() + 8, one;
    while (performance.now() < until && (one = later.pop())) if (one.body.isConnected) BC.drawMd(one.body, one.text);
    if (later.length) idle(drawLater, { timeout: 300 });
  }

  var wantedWork = "";
  try { wantedWork = decodeURIComponent((/^#work-(.+)$/.exec(location.hash) || [])[1] || ""); } catch (e) { /* not ours */ }
  // Whoever reads the whole conversation from the page (chat-review.js) has it drawn first.
  document.addEventListener("huo:draw-all", function () {
    later.splice(0).forEach(function (one) { BC.drawMd(one.body, one.text); });
  });

  function renderSavedThread(th) {
    clearView();
    applied = false;
    later = [];
    threadId = th.id || "";
    drafts.switchTo(draftKey(threadId));
    header.setThread(threadId, th.title || "", th.debates);
    sayAide(window.HuoAides.of(th.aide_id));
    sidebar.setActive(threadId);
    if (th.model) restoreModel(th.model);
    if (th.effort && effortSel.querySelector('option[value="' + CSS.escape(th.effort) + '"]')) {
      effortSel.value = th.effort;
    }
    // HX-76: it goes on in the place and with the permissions it had.
    var its = th.mode && root.querySelector('[data-mode][value="' + CSS.escape(th.mode) + '"]');
    if (its && !its.disabled) its.checked = true;
    if (th.copy && window.HuoCopy) window.HuoCopy.known(th.copy);      // HX-39
    if (th.folder_key && folderSel.querySelector('option[value="' + CSS.escape(th.folder_key) + '"]')) {
      folderSel.value = th.folder_key;
    }
    // HX-39: the copy it had is gone. It goes on in his folder, with a new session.
    var copyGone = !!window.HuoCopy && th.copy === false;
    if (copyGone && folderSel.querySelector('option[value="' + CSS.escape(window.HuoCopy.repo(th.folder_key)) + '"]')) {
      folderSel.value = window.HuoCopy.repo(th.folder_key);
    }
    if (!copyGone && resumeSel && th.session_id && resumeSel.querySelector('option[value="' + CSS.escape(th.session_id) + '"]')) {
      resumeSel.value = th.session_id;
    }
    folderMoved();
    updateFullMode();
    if (th.pending_copy) {
      debateCopy = true;
      root.classList.add("awaits-copy");
      window.HuoCopy.restore(th.pending_copy);
    }
    asks.start(th.asks);
    syncHeaderContext();
    syncComposer();
    notes.refresh(folderSel.value);
    var savedLimit = null;
    var hasNote = false;                       // HX-09
    var cameFrom = "", wroteHere = false;      // GN-166: a chat that carries another on
    var forkWaits = false, forkNative = false; // GN-164: a fork before its first message
    var backHere = false;                      // HX-22: the chat went back and waits for his message
    // GN-165: one fold per saved turn, from the owner's message to the last answer.
    var savedTurn = null, turnFrom = 0, turnTo = 0;
    function foldSavedTurn() {
      if (savedTurn) savedTurn.finish(Math.max(0, (turnTo - turnFrom) * 1000));
      savedTurn = null;
    }
    (th.messages || []).forEach(function (m, index, all) {
      if (m.role === "user") { foldSavedTurn(); turnFrom = turnTo = m.created_at || 0; }
      else if (m.role !== "system") turnTo = m.created_at || turnTo;
      if (m.role === "system" && m.meta === "usage-limit") {
        // Only the last message can still be acted on; an older card is just what happened.
        if (index === all.length - 1) savedLimit = showLimit(m.content || "");
        else note("warn", T.error + " " + (m.content || ""));
        return;
      }
      if (m.role === "system" && (m.meta === "continued-from" || m.meta === "continued-to")) {
        var who = linkLine(m);
        if (m.meta === "continued-from") cameFrom = who;
        return;
      }
      if (m.role === "system" && m.meta === "started-by") { startedLine(m.content); return; }
      if (m.role === "system" && m.meta === "moved") { foldSavedTurn(); window.HuoFresh.mark(window.HuoList.movedLine(m.content, T)); return; }      // HX-91
      if (m.role === "system" && m.meta === "continued-note") {
        hasNote = true;
        reviewedCard(m.content, !all.some(function (x) { return x.role === "user"; }));
        return;
      }
      if (m.role === "system" && (m.meta === "forked-from" || m.meta === "forked-to" || m.meta === "rewound-from")) {
        linkLine(m);
        if (m.meta === "rewound-from") backHere = true;
        if (m.meta === "forked-from") forkWaits = true;
        return;
      }
      if (m.role === "system" && m.meta === "went-on") { foldSavedTurn(); turnFrom = turnTo = m.created_at || 0; kept.line(m.content); return; }
      if (m.role === "system" && m.meta === "cut") {
        if (index === all.length - 1) kept.card(m.content);
        else note("muted small kept-line", T.kept_cut);
        return;
      }
      if (m.role === "system" && m.meta === "compared") { comparedLine(m.content || ""); forkWaits = true; return; }
      if (m.role === "system" && m.meta === "fork-session") { forkNative = true; return; }
      if (m.role === "user") {
        wroteHere = true;
        forkWaits = backHere = false;
        // A goal's automatic message was saved as "<n>/<max>".
        var auto = m.meta === "goal-continue" ? (m.content || "").split("/") : null;
        // The answer to a step was saved as "step-<outcome>:<id>" with the step's name.
        var stepped = /^step-(done|skipped):(.*)$/.exec(m.meta || "");
        if (auto) userMessage("", "continue", auto[0], auto[1]);
        else if (stepped) {
          BC.settleStep(log, stepped[2], stepped[1], T);
          userMessage(m.content || "", "", 0, 0, stepped[1]);
        } else userMessage(m.content || "", m.meta === "goal" ? "start" : "", 0, 0, "", m.files, (/^by:(.+)$/.exec(m.meta || "") || [])[1], savedSched(m.meta)).dataset.messageId = m.id;
      } else if (m.role === "system") {
        // A worker launched here, or its result (CH-07).
        if (workers.renderSaved(m) || pulls.renderSaved(m)) return;
        var shifted = /^shift-left:(.+)$/.exec(m.meta || "");
        if (shifted) { slCard(shifted[1]); return; }
        // Where the context was compacted: "<tokens before> <tokens after>".
        var counts = (m.content || "").split(" ");
        if (m.meta === "fresh") { foldSavedTurn(); toolsView.clear(); if (window.HuoFresh) window.HuoFresh.mark(); }          // HX-83
        if (m.meta === "compacted") note("muted small", compactedText(+counts[0] || 0, +counts[1] || 0));
        // Why a goal ended: "<reason> <detail>".
        if (m.meta === "goal-end") note("muted small", goalEndText(counts[0], counts.slice(1).join(" ")));
        // The model or effort changed between turns: "<model> <effort>" (GN-46).
        if (m.meta === "mode") note("muted small ag-settings", modeText(counts[0], counts[1]));
        if (m.meta === "open-web") note("muted small ag-settings", m.content === "on" ? T.open_web_on : T.open_web_off);
        if (m.meta === "settings") note("muted small ag-settings", settingsText({ model: counts[0], effort: counts[1] || "default", resolved: counts[2] || "" }));
      } else {
        var b = createAssistantBubble(T);
        add(b.el);
        if (m.reasoning) {
          b.think.hidden = false;
          b.thinkText.textContent = m.reasoning;
        }
        if (m.tools && m.tools.length) {
          // Saved tool rows (UI-6): the same compact rows and diffs as live.
          savedTurn = savedTurn || BC.createTurnFold(T);
          var saved = BC.createToolsView(b.tools, { T: T, showToolName: true, turn: savedTurn, lazy: true });
          m.tools.forEach(function (ev) { saved.onTool(ev); });
        }
        var savedParts = notes.split(slText(m.content || ""));
        var savedCards = BC.splitHelpers(savedParts.text, true);
        var savedSteps = BC.splitSteps(BC.splitWorkerRequests(savedCards.text, true), true);
        drawSaved(b.body, savedSteps.text, all.length - index);
        notes.renderProposals(b.body, savedParts.proposals);
        BC.renderStepCards(b.body, savedSteps.steps, stepOpts);
        helperCards(b.body, savedCards);
        if (m.content) {
          b.attachCopy(function () { return m.content; });
          workers.attach(b.meta, function () { return m.content; });
          if (m.id) attachFork(b.meta, m.id);
        }
      }
    });
    foldSavedTurn();
    if (later.length) idle(drawLater, { timeout: 300 });
    if (cameFrom && !wroteHere) note("muted small cont-first", (hasNote ? T.rev_first : T.cont_first).replace("{agent}", cameFrom));
    if (backHere) note("muted small cont-first", T.rw_first);
    if (copyGone) note("muted small cont-first", window.HuoCopy.gone());
    if (th.copy && window.HuoSetup) window.HuoSetup.look(th.folder_key, add, function () { return threadId === th.id; });
    if (forkWaits) note("muted small cont-first", T.fork_first + (forkNative ? " " + T.fork_native : ""));
    workers.setThread(threadId);
    history.replaceState(null, "", "/chat?agent=" + encodeURIComponent(agent) + "&thread=" + encodeURIComponent(threadId));
    scroller.follow(true);
    document.dispatchEvent(new CustomEvent("huo:thread", { detail: { id: threadId } }));      // chat-find.js
    // TL-20: the last answer's prompt cache, live or saved with the thread.
    setCache(th.cache || null);
    // The plan saved with the thread; a running agent's own copy is newer.
    planView.set(th.live && th.live.alive && (th.live.plan || []).length ? th.live.plan : th.plan);
    renderGoal(th.live && th.live.alive ? th.live.goal : th.goal_kept);
    // Its agent is still running (a reload, or the same thread on another
    // device): join it. Events before `after` are the saved messages above.
    if (th.live && th.live.alive) {
      chat = th.live;
      after = th.live.after || 0;
      try { localStorage.setItem(STORE, JSON.stringify({ id: chat.id, thread_id: threadId })); } catch (e) {}
      lock(chat);
      setBusy(chat.busy);
      renderQueue(chat.queue);
      listen();
    }
    if (outbox) outbox.here(draftKey(threadId), function () { ask(); });
    if (th.live && th.live.alive) { /* it is listening already */ }
    else if (th.going_on) kept.follow();                     // HX-76: in a moment
    else if ((th.waiting || []).length) renderQueue({ items: th.waiting, held: true });
    if (th.live || log.querySelector(".helper-row")) helpers.look();       // HX-61: how long each took, and who is still at it
    // After `chat` is known: a live conversation can send again, a closed one can only switch.
    if (savedLimit) savedLimit.load();
    if (wantedWork) { reveal(wantedWork); wantedWork = ""; }
  }

  // HX-04: "#work-<id>", the way back from a task: the conversation opens where that work started.
  function reveal(id) {
    var mine = true, stop = function () { mine = false; };
    ["wheel", "touchstart", "keydown"].forEach(function (kind) { document.addEventListener(kind, stop, { once: true, passive: true }); });
    document.dispatchEvent(new Event("huo:draw-all"));
    scroller.elsewhere();
    function go() {
      var at = mine && log.querySelector('.worker-card[data-worker="' + CSS.escape(id) + '"]');
      if (!at) return;
      at.scrollIntoView({ block: "center" });
      at.classList.add("is-wanted");
    }
    // Again when the cards above it have their state, unless he is already reading elsewhere.
    requestAnimationFrame(function () { go(); });
    setTimeout(function () { go(); }, 500);
    setTimeout(function () {
      var at = log.querySelector(".worker-card.is-wanted");
      if (at) at.classList.remove("is-wanted");
    }, 3000);
  }

  var sidebar = BC.initSidebar({
    csrf: csrf,
    agent: agent,
    activeId: (boot.active_thread && boot.active_thread.id) || "",
    initial: boot,
    T: T,
    labels: BC.listLabels(T),
    onNew: function () {
      newChat();              // HX-108: as the button of the bar: with what a new one starts with, and of no helper
    },
    onSelect: function (th) {
      providers.cancel();
      var mine = ++opening;                               // the last one he asked for, whichever comes first
      fetch("/api/chat-threads/" + encodeURIComponent(th.id), { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(async function (full) {
          if (!full || mine !== opening) return;
          // Only a saved Full session needs the deferred readiness result.
          if (full.mode === "full" && !full.live?.alive && root.dataset.setupPending) await setupCheck;
          if (mine === opening) renderSavedThread(full);
        })
        .catch(function (error) { console.warn("Could not open the conversation", error.name); });
    },
    onRenamedActive: function (title) { header.setTitle(title); },
    onActiveMeta: function (th) {
      if (th && th.title) header.setTitle(th.title);
      // HX-61: it went on by itself (a subagent in the background ended) after its stream was over.
      // The list may have been asked for before that: the conversation itself says how it is now.
      // The opening stream can say "idle" while a prompt is in flight. Its sender will listen.
      function needsStream() { return !busy && !root.classList.contains("is-sending"); }
      if (!(th && th.at_work && th.id === threadId && needsStream())) return;
      if (!chat) { kept.follow(); return; }              // HX-78: its agent was closed, and somebody else's message opened it again
      var its = chat, seen = after;
      api("/api/agents/" + encodeURIComponent(its.id), null, "GET").then(function (info) {
        // A later stream may already have delivered the answer while this check was on the way.
        if (info.busy && chat === its && after === seen && needsStream()) { setBusy(true); listen(); }
      }).catch(function (error) { console.warn("Checking chat activity", error.name); });
    },
    onDeletedActive: function () {
      drafts.drop();
      clearView();
      history.replaceState(null, "", "/chat?agent=" + encodeURIComponent(agent));
    }
  });

  // ------------------------------------------------------------ drawing
  var statusTextEl = $("[data-status-text]");
  var statusMetaEl = $("[data-status-meta]");

  function setStatus(liveMsg) {
    if (nowEl) nowEl.querySelector("[data-turn-step]").textContent = liveMsg && liveMsg !== T.thinking ? liveMsg : "";
    if (statusTextEl) {
      statusTextEl.textContent = liveMsg || T.kbd_hint || "";
      // The keys hint only shows while typing on a keyboard (CSS); live status always shows.
      statusTextEl.classList.toggle("is-hint", !liveMsg);
    }
    // The model is already on its chip: no need to repeat it here.
    if (statusMetaEl) statusMetaEl.textContent = "";
  }
  function stopCurrentThink() {
    if (current && current.thinkTimer) current.thinkTimer.stop();
  }
  function assistant() {
    if (current) return current;
    toolsView.resetGroup();
    var b = createAssistantBubble(T);
    add(b.el);
    b.body.classList.add("is-live");       // its blocks fade in as they come (chat-frame.css)
    current = { el: b.el, bubble: b, text: "", thought: "", queued: false, thinkTimer: b.thinkTimer };
    return current;
  }
  function paint(m) {
    if (m.queued) return;
    m.queued = true;
    requestAnimationFrame(function () {
      m.queued = false;
      if (m.thought && m.shownThought !== m.thought) {
        m.bubble.think.hidden = false;
        m.bubble.thinkText.textContent = m.shownThought = m.thought;
      }
      // HX-16: a piece of reasoning does not change the answer: drawing it again would throw
      // away the buttons and the cards in it (idea of Codex's #346).
      if (m.shownText === m.text && m.shownFinal === !!m.final) { scroller.follow(false); return; }
      m.shownText = m.text;
      m.shownFinal = !!m.final;
      // A line the agent wrote as a proposed note becomes a card, not text.
      var parts = notes.split(slText(m.text));
      // A step for the owner (CH-06) becomes a card; a block still arriving stays hidden.
      // A worker request (AO-08) is drawn as its own card from what the server saved.
      var carded = BC.splitHelpers(parts.text, !!m.final);
      var stepped = BC.splitSteps(BC.splitWorkerRequests(carded.text, !!m.final), !!m.final);
      BC.drawMd(m.bubble.body, stepped.text, !m.final);
      notes.renderProposals(m.bubble.body, parts.proposals);
      BC.renderStepCards(m.bubble.body, stepped.steps, stepOpts);
      helperCards(m.bubble.body, carded);
      if (m.text) {
        m.bubble.attachCopy(function () { return m.text; });
        workers.attach(m.bubble.meta, function () { return m.text; });
      }
      scroller.follow(false);
    });
  }
  // The current answer has ended: a step block left open counts now.
  function finishCurrent() {
    if (current) { current.final = true; paint(current); }
  }
  // HX-88: what he slips into a turn waits until the agent reads it, and the page says so.
  var cutForNext = false;
  function readOne() {
    var state = log.querySelector(".msg-unread");
    if (state) state.remove();
    return !!state;
  }
  // His message is in the conversation at once, before its agent has started. The real one takes its place.
  var sendingBox = null, sendingFrom = null;
  // HX-90: the card of the copy goes under the message that asked for it.
  function setupUnder(message) {
    var card = log.querySelector(".setup-card.is-first");
    if (card) message.after(card);
    return card;
  }
  function sending(words) {
    clearTimeout(sendingFrom);
    if (sendingBox) { sendingBox.remove(); sendingBox = null; }
    root.classList.toggle("is-sending", !!words);
    if (!words) return;
    var mine = view;
    sendingFrom = setTimeout(function () {                     // most go in less than this, and it would only blink
      if (mine !== view || !root.classList.contains("is-sending")) return;
      sendingBox = el("article", "msg msg-user is-sending");
      sendingBox.append(el("div", "msg-body", words), el("span", "msg-state", T.ans.sending));
      add(sendingBox);
      setupUnder(sendingBox);
      scroller.sent(sendingBox);
    }, 250);
  }
  var compactNote = null;
  function handle(ev) {
    after = ev.seq + 1;
    if (ev.type === "taken") { readOne(); return; }
    if (ev.type === "cutting") { cutForNext = true; return; }
    if (ev.type === "user") {
      sending();
      dropLiveFork();
      stopCurrentThink(); finishCurrent(); current = null; toolsView.resetGroup(); refused = false;
      toolsView.finishTurn(0);   // a turn that never reported "done" still folds
      if (ev.after) {                     // HX-76: Huo's own "go on", not a message of his
        retireLimit(ev.resent ? "sent" : "");
        kept.line(ev.after);
        if (busy) showNow(true, Date.now());
        setStatus(T.thinking);
        return;
      }
      // The owner wrote: the usage-limit card is over. Baton's own resend (GN-116) says it was sent.
      retireLimit(ev.resent ? "sent" : "");
      // A queued message shows what was typed (`note`); `text` may add attachment paths.
      if (ev.step) BC.settleStep(log, ev.step_id, ev.step, T);   // answered, here or on another device
      var sentBox = userMessage(ev.note || ev.text, ev.goal, ev.n, ev.max, ev.step, ev.files, ev.by, ev.sched);
      if (ev.seq < (chat?.replayTo || 0)) sentBox.dataset.replayed = "1";
      var setup = setupUnder(sentBox); if (setup) setup.classList.remove("is-first");
      if (ev.unread) sentBox.insertBefore(el("span", "msg-state msg-unread", T.ans.unread), sentBox.querySelector(".msg-meta"));
      // TL-11: his message at the top, the answer read from its first line.
      if (busy) showNow(true, Date.now());
      setStatus(T.thinking); scroller.sent(sentBox); return;
    } else if (ev.type === "queue") {
      renderQueue(ev); return;
    } else if (ev.type === "helper") {
      helpers.set(ev); return;
    } else if (ev.type === "text") {
      var m = assistant(); m.thinkTimer.stop(); m.text = grown(m.text, ev); paint(m); return;
    } else if (ev.type === "thought") {
      var t = assistant(); t.thinkTimer.start(); t.thought = grown(t.thought, ev); setStatus(T.thinking); paint(t); return;
    } else if (ev.type === "tool") {
      stopCurrentThink();
      toolsView.onTool(ev);
      var st = ev.status || "pending";
      if (st === "completed" && !["read", "search", "fetch", "think"].includes(ev.kind)) folderMoved(1500);
      if (st === "in_progress" || st === "pending") setStatus(((T.kinds && T.kinds[ev.kind]) || ev.kind || "tool") + " " + (ev.title || ev.name || ""));
    } else if (ev.type === "permission") {
      stopCurrentThink();
      toolsView.onPermission(ev, function (allow, note, always) {
        var body = { id: ev.id, allow: allow };
        if (always) body.always = always;
        if (note) body.note = note;
        return api("/api/agents/" + encodeURIComponent(chat.id) + "/permission", body);
      }, { canNote: agent === "claude-code" || agent === "codex" });   // the others take no reason with a denial (GN-167, HX-92)
      setStatus(T.perm_title + (matchMedia("(pointer: coarse)").matches ? "" : " · " + (T.perm_keys || "1 / 2")));
      if (window.HuoNotices) window.HuoNotices.away("asks");
    } else if (ev.type === "question") {
      if (window.HuoNotices) window.HuoNotices.away("asks");
      // GN-163: Claude asks with options; answered only with them, or skipped.
      stopCurrentThink();
      toolsView.onQuestion(ev, function (reply) {
        return api("/api/agents/" + encodeURIComponent(chat.id) + "/question", Object.assign({ id: ev.id }, reply));
      });
      setStatus(T.q_title || T.perm_title);
    } else if (ev.type === "permission_done") {
      toolsView.settlePerm(ev.id, ev.outcome, ev.note || "", ev.answers);
      refused = refused || (ev.outcome !== "allowed" && ev.outcome !== "replied");
    } else if (ev.type === "plan") {
      planView.set(ev.entries); return;
    } else if (ev.type === "goal") {
      renderGoal(ev);
      if (ev.state === "ended" && !ev.quiet) note("muted small", goalEndText(ev.reason, ev.detail));
    } else if (ev.type === "context") {
      context = { used: ev.used, limit: ev.limit, can_compact: ev.can_compact, parts: ev.parts };
      renderContext(); return;
    } else if (ev.type === "compact") {
      stopCurrentThink(); current = null; toolsView.resetGroup(); refused = false;
      compactNote = note("muted small", T.ctx_compacting);
      setStatus(T.ctx_compacting);
    } else if (ev.type === "compacted") {
      declinedBand = 0;
      // The "compacting…" line becomes the result, so the history reads as one line.
      if (compactNote && compactNote.isConnected) compactNote.textContent = compactedText(ev.before, ev.after);
      else note("muted small", compactedText(ev.before, ev.after));
      compactNote = null;
    } else if (ev.type === "mode") {
      note("muted small ag-settings", modeText(ev.before, ev.mode));
    } else if (ev.type === "open_web") {
      note("muted small ag-settings", ev.on ? T.open_web_on : T.open_web_off);
    } else if (ev.type === "settings") {
      chat.model = ev.model; chat.effort = ev.effort;
      note("muted small ag-settings", settingsText(ev));
    } else if (ev.type === "asks") {
      asks.set(ev); return;
    } else if (ev.type === "notice") {
      note("muted small", (T[ev.key] || ev.key).replace(/\{(\w+)\}/g, (all, name) => ev[name] || (name === "reason" ? "?" : "")));
    } else if (ev.type === "resend") {
      if (limitCard) { limitCard.settle(ev.state); if (ev.state !== "scheduled" && ev.state !== "cancelled") limitCard = null; }
      return;
    } else if (ev.type === "error") {
      stopCurrentThink(); current = null;
      if (ev.limit) showLimit(ev.text).load();
      else {
        note("warn", T.error + " " + ev.text);
        // HX-08: if its provider says it has a problem, that may be why.
        var failed = log.lastElementChild;
        if (window.HuoHealth) window.HuoHealth.look();         // HX-93: or he is no longer signed in
        if (window.HuoProvider && ["codex", "claude-code"].includes(agent)) window.HuoProvider.line(agent).then(function (says) {
          if (says && failed && failed.isConnected) failed.append(document.createElement("br"), says);
        });
      }
    } else if (ev.type === "done") {
      stopCurrentThink();
      while (readOne()) { /* the turn is over: what it had not read goes in the next */ }
      finishCurrent();
      folderMoved(200);
      // TL-20: this answer refreshed the prompt cache; it lives `cache_ttl` from now.
      if (ev.cache_ttl) setCache({ used: ev.cache_used, ttl: ev.cache_ttl, left_s: ev.cache_ttl });
      // GN-164: the answer that ended this turn can be forked while it is the last one.
      // After the answer is painted, so it sits after Copy and Quote as on a saved answer.
      if (current && current.text && threadId) {
        var forkMeta = current.bubble.meta;
        dropLiveFork();
        var turnNow = liveForkTurn;
        requestAnimationFrame(function () { if (turnNow === liveForkTurn) liveFork = attachFork(forkMeta, ""); });
      }
      current = null;
      toolsView.resetGroup();
      // GN-165: the turn's tool rows fold into "Worked 4m 12s · 14 steps".
      var began = toolsView.turnStart();
      toolsView.finishTurn(began && ev.ts ? ev.ts * 1000 - began : 0);
      if (ev.reason !== "end_turn" && ev.reason !== "completed" && !(ev.reason === "cancelled" && refused)) {
        note("muted small", ev.reason === "cancelled" ? (cutForNext ? T.ans.cut_next : T.stopped) : T.done_reason.replace("{reason}", ev.reason));
      }
      cutForNext = false;
      setStatus("");
      sidebar.refresh(threadId);
      document.dispatchEvent(new CustomEvent("huo:turn-over", { detail: threadId }));       // HX-89
    } else if (ev.type === "worker_request") {
      // AO-08: the agent asked for a worker; its card comes from the server.
      workers.requests();
    } else if (ev.type === "shift_left") {
      // SL: a SHIFT-LEFT line, kept by the server; nothing is written until the owner clicks.
      current = null;
      slCard(ev.id);
    } else if (ev.type === "closed") {
      stopCurrentThink(); closed();
    }
    scroller.follow(false);
  }
  // HX-76: its agent closed (Huo restarted, an update, half an hour of silence, by hand). A turn that
  // was cut may go on by itself; if not, his next message opens the conversation again.
  function closed() {
    if (source) source.close();
    source = null;
    finishCurrent();
    current = null;
    toolsView.cut();
    toolsView.finishTurn(0);
    forget();
    setBusy(false);
    setStatus("");
    kept.follow();
  }
  var restartItem = $("[data-agent-restart]");
  if (restartItem) restartItem.addEventListener("click", function () {
    if (!chat) return;
    var target = chat;
    api("/api/agents/" + encodeURIComponent(target.id) + "/restart").then(function () {
      if (chat === target) closed();              // no stream was open to say so
    }).catch(function (e) { note("warn", T.error + " " + e.message); });
  });
  var kept = window.HuoKept.create({
    T: T, api: api, note: note, add: add, start: function () { return ensureChat(); },
    state: function () { return { chat: chat, thread: threadId, view: view }; },
    join: function (live) {
      chat = live;
      after = 0;                 // it is a new one: all it has said is new here too
      try { localStorage.setItem(STORE, JSON.stringify({ id: chat.id, thread_id: threadId })); } catch (e) {}
      lock(chat);
      setBusy(chat.busy);
      renderQueue(chat.queue);
      listen();
      sidebar.refresh(threadId);
    },
    left: function (waiting) { renderQueue({ items: waiting, held: true }); sidebar.refresh(threadId); },
    went: function () { setBusy(true); setStatus(T.thinking); listen(); sidebar.refresh(threadId); },
    status: setStatus
  });

  // -------------------------------------------------------------- stream
  // `more`: asked to listen while a stream was open. That one may be of the turn before, or of the page opening, with
  // its end on its way: when it ends the page looks once more, or what comes next would never be drawn.
  var more = false;
  // A turn has just begun in the conversation he had open (`was`). That same end may have said "nothing runs" meanwhile.
  function follow(was) {
    if (was === view) setBusy(true);
    listen();
  }
  function listen() {
    if (!chat) return;
    if (source) { more = true; return; }
    // TL-07: BatonStream keeps the stream honest. With no frame for 40 s (the server
    // pings every 15 s) it reopens from `after`, so a socket a sleeping phone killed
    // does not look open; a page hidden for 20 s lets the stream go, so only a page
    // that can be seen counts as watching and a finished turn still reaches Telegram.
    var id = chat.id;
    source = new BatonStream("/api/agents/" + encodeURIComponent(id) + "/events", {
      events: ["idle"], resumeParam: "after", cursor: function () { return after; }, hiddenClose: true,
      onEvent: function (e) {
        if (e.type === "message") { try { handle(JSON.parse(e.data)); } catch (err) {} return; }
        if (source) source.close();
        source = null;
        var again = more && !!chat;
        more = false;
        if (again) { listen(); return; }
        stopCurrentThink();
        setBusy(false);
        setStatus("");
        sidebar.refresh(threadId);
        refreshQuota();            // TL-20: the turn may have moved the quota
      },
      onError: function (e, stream) {
        fetch("/api/agents/" + encodeURIComponent(id), { cache: "no-store" }).then(function (r) {
          if (r.status === 404 && source === stream) closed();
        }).catch(function () {});
      }
    });
  }
  // Its agent is gone and another starts. What still listens to the old one would hear that it closed,
  // and take the new one for closed too.
  function leave() {
    more = false;
    if (source) source.close();
    source = null;
    forget();
  }
  function forget() {
    chat = null;
    try { localStorage.removeItem(STORE); } catch (e) {}
  }

  // ---------------------------------------------------------------- send
  // The conversation's agent, started (or resumed for this thread) if there is none.
  async function ensureChat() {
    if (chat) return chat;
    var mode = root.querySelector("[data-mode]:checked"), mine = view;
    note("muted small ag-starting", T.starting);
    if ((!threadId || debateCopy) && window.HuoCopy) {         // HX-39: in a copy of its own, made now
      var starting = log.querySelector(".ag-starting");
      starting.hidden = true;
      var ready = await window.HuoCopy.ready(text.value, agent, function (card) { card.classList.add("is-first"); add(card); }, function () { return mine === view; });
      if (mine !== view) throw left();
      if (!ready) throw Object.assign(new Error("cancelled"), { cancelled: true });
      starting.hidden = false;
    }
    var made = await api("/api/agents", {
      chose_original: debateCopy && !!folderSel.selectedOptions[0]?.hasAttribute("data-repo") && !window.HuoCopy.pending(),
      agent: agent, model: modelSel.value, effort: effortSel.value,
      folder: folderSel.value, mode: mode ? mode.value : "confirm",
      open_web: !!(mode && (mode.value === "confirm" || mode.value === "full") && webOn()),
      resume: resumeSel ? resumeSel.value : "",
      asks: asks.asked(), aide: aide ? aide.id : "", proposal: aide && boot.aide && aide.id === boot.aide.id ? boot.proposal : "",
      thread_id: threadId || "", fast: !!speedSel.value && canGoFast()
    });
    if (mine !== view) {
      api("/api/agents/" + encodeURIComponent(made.id) + "/close").catch(function () {});
      throw left();
    }
    boot.proposal = "";         // the next conversation of this helper is not that one (HX-110)
    debateCopy = false;
    root.classList.remove("awaits-copy");
    chat = made;
    after = 0;                   // HX-76: also when it opens again on this page: its events begin anew
    var s = log.querySelector(".ag-starting"); if (s) s.remove();
    if (chat.thread_id) {
      if (chat.thread_id !== threadId) workers.setThread(chat.thread_id);
      threadId = chat.thread_id;
      drafts.rekey(draftKey(threadId));
      header.setThread(threadId, undefined);
      history.replaceState(null, "", "/chat?agent=" + encodeURIComponent(agent) + "&thread=" + encodeURIComponent(threadId));
    }
    try { localStorage.setItem(STORE, JSON.stringify({ id: chat.id, thread_id: threadId })); } catch (e) {}
    lock(chat);
    return chat;
  }
  // Done or Skip on a step the agent handed over (CH-06). It reaches the agent as
  // a message of the owner's, with fixed text; while a turn runs it waits in the queue.
  async function answerStep(outcome, step) {
    var wasBusy = busy, mine = view;
    if (!wasBusy) setBusy(true);
    try {
      await ensureChat();
      await api("/api/agents/" + encodeURIComponent(chat.id) + "/prompt",
        { step: { id: step.hash, outcome: outcome, what: step.what } });
      sidebar.refresh(threadId);
      if (!wasBusy) follow(mine);
    } catch (e) {
      if (e.left) return;
      var s = log.querySelector(".ag-starting"); if (s) s.remove();
      if (!wasBusy) setBusy(false);
      if (e.status === 404) { forget(); lock(null); }
      throw e;
    }
  }
  var stepOpts = { T: T, onAnswer: answerStep };

  // HX-82: nobody answered: the message stays in the box and goes when Huo is back.
  var outbox = window.HuoOutbox || null;
  function waits(e, how) {
    return !!outbox && outbox.lost(e) && outbox.hold(draftKey(threadId), function () { ask(how); },
      attachments.list().length + attachments.docs().length + attachments.files().length);
  }

  async function ask(how) {
    if (changing || providers.busy()) return;     // Never send the draft to the previous model while a switch is pending.
    var other = !!(how && how.other), next = !!(how && how.next);
    if (window.HuoMore && window.HuoMore.holds()) return;
    if (!(how && how.plain) && header.requestDebate(false)) return;
    var content = attachments.words(text.value.trim());
    var imgs = attachments.list();
    var docs = attachments.docs(), files = attachments.files();
    if ((!content && !imgs.length && !docs.length && !files.length) || attachments.busy()) return;
    if (busy) {
      // A goal starts a loop: it is not queued behind the turn that is running.
      if (goalTurns) note("warn", T.goal_err_busy);
      else enqueue(content, imgs, docs, files, !!T.steers !== other, next);
      return;
    }
    var over = !!(threadId && window.HuoFresh && window.HuoFresh.armed());
    if (!over && offerCompact(content, imgs, docs, files)) return;
    closeChoice();
    var mine = view, words = text.value;
    setBusy(true);
    sending(text.value.trim() || " ");
    try {
      if (over) await startOver();
      await ensureChat();
      var key = draftKey(threadId);
      var said = {
        text: content, images: imgs, documents: docs, files: files, notes: notes.choice(), goal: goalTurns || undefined,
        goal_check: (goalTurns && goalChecks().indexOf(goalCheck) >= 0 && goalCheck) || undefined };
      if (outbox) said.once = outbox.mark(draftKey(threadId), content + "|" + imgs.length + "|" + docs.length + "|" + files.length);
      try { await api("/api/agents/" + encodeURIComponent(chat.id) + "/prompt", said); } catch (e) {
        // HX-76: it closed after half an hour of silence, or Huo restarted. It opens again and takes it.
        if (e.status !== 404 || !threadId || mine !== view) throw e;
        leave();
        await ensureChat();
        await api("/api/agents/" + encodeURIComponent(chat.id) + "/prompt", said);
      }
      if (!landed(mine, key, words)) return;
      notes.reset();          // HX-06: what he left out, and the profile, were for this conversation
      goalTurns = 0;          // one message, one goal: the next message is ordinary again
      goalCheck = "";
      syncComposer();
      text.value = "";
      attachments.clear();
      autosize();
      syncSend();
      sidebar.refresh(threadId);
      follow(mine);
      if (next) startAnother();
    } catch (e) {
      if (e.left) return;                      // he is in another conversation: the message waits as a draft in this one
      if (mine !== view) { missed(e); return; }
      sending();
      var s2 = log.querySelector(".ag-starting"); if (s2) s2.remove();
      if (e.cancelled) {                       // HX-90: he does not want the copy; his message is still in the box
        empty.hidden = !!log.querySelector(":scope > *:not([data-empty])");
        setBusy(false);
        text.focus();
        return;
      }
      if (waits(e, how)) { setBusy(false); return; }
      var failure = note("warn", T.error + " " + e.message);
      if (!chat && !threadId) failure.dataset.launchError = "";
      if (e.status === 403 && !chat && confirmRadio?.checked && agent !== "opencode" &&
          e.message.endsWith(T.confirm_host_hint) && document.querySelector("[data-accounts]")) {
        var connect = el("button", "btn ghost small", document.getElementById("accounts-title").textContent);
        connect.type = "button";
        connect.dataset.accountsOpen = "";
        connect.dataset.launchError = "";
        connect.prepend(window.HuoIcon.el("plug"));
        add(connect);
      }
      if (e.status === 404) { forget(); lock(null); }
      setBusy(false);
    }
  }

  // HX-83: "/clear": its agent ends, and the message he is sending is the first of a new session.
  async function startOver() {
    var mine = view;
    await api("/api/chat-threads/" + encodeURIComponent(threadId) + "/fresh");
    if (mine !== view) throw left();
    if (source) { source.close(); source = null; }
    forget();
    if (resumeSel) resumeSel.value = "";
    current = null;
    declinedBand = 0;
    planView.set([]);
    setCache(null);
    retireLimit();
    toolsView.clear();
    window.HuoFresh.done();
  }

  // HX-118: the answer to a message can come when he is already in another conversation (pictures from a phone take
  // seconds). What is in the box now is of that one: only the words that went stop being the draft of theirs.
  function landed(mine, key, words) {
    if (outbox) outbox.sent(key);
    if (mine === view) return true;
    if (draftKey(threadId) !== key) window.BatonDrafts.forget(key, words);
    else if (text.value === words) { text.value = ""; autosize(); syncSend(); }        // he came back to it
    return false;
  }
  // It did not go, and he is not there to read it in the conversation.
  function missed(e) { window.BatonNotify.toast(T.error + " " + e.message, { kind: "bad" }); }

  // The agent is working: the message waits in the conversation's queue.
  var enqueueing = false;
  function enqueue(content, imgs, docs, files, steer, next) {
    if (!chat || enqueueing) return;
    enqueueing = true;
    var mine = view, key = draftKey(threadId), words = text.value;
    api("/api/agents/" + encodeURIComponent(chat.id) + "/prompt", { text: content, images: imgs, documents: docs, files: files, notes: notes.choice(), steer: !!steer,
      once: outbox ? outbox.mark(draftKey(threadId), content + "|" + imgs.length + "|" + docs.length + "|" + files.length) : undefined })
      .then(function (res) {
        if (!landed(mine, key, words)) return;
        text.value = ""; attachments.clear(); autosize();
        renderQueue(res.queue);
        if (next) { startAnother(); return; }
        // The turn ended in between and this message started the next one.
        if (!res.queued) { setBusy(true); listen(); }
      })
      .catch(function (e) {
        if (mine !== view) missed(e);
        else if (!waits(e, { next: next })) note("warn", T.error + " " + e.message);
      })
      .then(function () { if (mine === view) { enqueueing = false; syncSend(); } });
  }

  // HX-60: sent, and he is at once in an empty one of the same folder. The other goes on by itself.
  function startAnother() {
    var sent = threadId, goes = agent;
    newChat(true);
    window.BatonNotify.toast(T.sent_on, { kind: "ok", action: { label: T.sent_open, onClick: function () {
      location.href = "/chat?agent=" + encodeURIComponent(goes) + "&thread=" + encodeURIComponent(sent); } } });
  }

  // -------------------------------------------------------------- events
  var autosize = BC.bindAutosize(text);
  // HX-66: a link filled it before this listened, and the panel beside it changes how its lines break.
  var boxWidth = 0;
  new ResizeObserver(function () {
    if (text.offsetWidth === boxWidth) return;
    boxWidth = text.offsetWidth;
    autosize();
  }).observe(text);
  text.addEventListener("input", syncSend);
  // Attaching or removing an image changes what the button does, like typing.
  var attachBar = $("[data-attach-bar]");
  if (attachBar && window.MutationObserver) new MutationObserver(syncSend).observe(attachBar, { childList: true });
  BC.bindComposerKeys(text, ask);
  // SL: the "Shift left" chip sends a fixed message asking for the protocol on the last
  // correction; what the owner typed goes with it as the correction.
  var slBtn = $("[data-shift-left]");
  if (slBtn) slBtn.addEventListener("click", function () {
    if (text.disabled) return;
    var correction = text.value.trim();
    text.value = T.sl_request + (correction ? "\n\n" + T.sl_correction + "\n" + correction : "");
    ask();
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (busy && chat && !hasDraft()) stopTurn();
    else ask();
  });
  root.querySelectorAll("[data-new]").forEach(function (btn) {
    btn.addEventListener("click", function () { newChat(); });
  });
  function newChat(stays) {
    opening++;
    if (applied && !byHand.model) setModel(usual);      // the next one can be in another project
    clearView(stays);
    startAs();
    speedSel.value = "";
    byHand = {};
    usual = { model: modelSel.value, effort: effortSel.value };
    startIn();
    syncComposer();
    history.replaceState(null, "", "/chat?agent=" + encodeURIComponent(agent));
    text.focus();
  }
  if (window.HuoMore) { window.HuoMore.ask = ask; window.HuoMore.busy = function () { return !!busy; }; }

  showPayg();
  syncHeaderContext();
  setStatus("");
  notes.refresh(folderSel.value);
  if (!boot.active_thread) startIn();
  var setupRevision = 0, setupCheck;
  if (root.dataset.setupPending) checkSetup();
  function checkSetup() {
    var revision = ++setupRevision;
    // An informational probe may complete after a mode change. Never apply
    // a preference or select a different permission level on its return.
    setupCheck = api("/api/agent-setup?agent=" + encodeURIComponent(agent)).then(function (result) {
      if (revision !== setupRevision) return;
      if (typeof result.ready !== "boolean" || typeof result.hint !== "string") throw new Error("Invalid setup status");
      sandboxReady = result.ready;
      root.dataset.sandboxReady = sandboxReady ? "1" : "0";
      root.dataset.sandboxSetup = result.hint;
      root.dataset.confirmSetup = result.confirm ?? result.hint;
    }).catch(function (error) {
      if (revision !== setupRevision) return;
      console.warn("Could not check the agent container", error.name);
      root.dataset.sandboxSetup = root.dataset.confirmSetup = root.dataset.setupPending;
    }).then(function () {
      if (revision !== setupRevision) return;
      delete root.dataset.setupPending;
      updateFullMode();
      syncComposer();
      composer.redraw("mode");
    });
  }
  // HX-68: he changed a project in its dialog, or added one.
  document.addEventListener("huo:projects", function (ev) {
    var p = ev.detail.project, option = Array.from(folderSel.options).find(function (o) { return o.value === ev.detail.key; });
    if (!p) return;
    if (!option) {
      option = new Option("", p.key);
      if (p.branch) option.dataset.branch = p.branch;
      if (!p.kind) option.setAttribute("data-repo", "");
      folderSel.append(option);
    }
    option.textContent = p.name || p.label;
    if (p.name) option.dataset.label = p.label; else delete option.dataset.label;
    option.hidden = p.hidden && !option.selected;
    sayWhere();
    startIn();
    syncHeaderContext(chat); syncComposer();
  });
  // It is on GitHub now, under another key: the page is drawn again with it.
  document.addEventListener("huo:project-moved", function (ev) {
    if (threadId) location.reload(); else if (folderSel.value === ev.detail.old) location.href = window.HuoProjects.chat(ev.detail.key);
  });
  if (boot.active_thread && boot.active_thread.agent === agent) {
    renderSavedThread(boot.active_thread);
    tellRewound();
    if (window.HuoMore) window.HuoMore.linked(boot, boot.proposal ? T.aide_proposed : T.linked_prompt_note);       // after his own draft is back
  } else {
    var saved = null;
    try { saved = JSON.parse(localStorage.getItem(STORE) || "null"); } catch (e) {}
    // What a link or another app brings starts a conversation: it does not go into the last one (HX-85).
    if (boot.linked_prompt || boot.linked_model || boot.shared || boot.aide ||
        new URLSearchParams(location.search).get("switch") === "1") saved = null;
    // The draft belongs to the resumed conversation if there is one, else to a new chat.
    if (!(saved && saved.id)) drafts.switchTo(draftKey(""));
    if (saved && saved.id) {
      var resuming = view, beforeSelection = opening;
      fetch("/api/agents/" + encodeURIComponent(saved.id) + "?resume=1", { cache: "no-store" })
        .then(function (r) {
          if (r.status === 404) return null;
          if (!r.ok) throw new Error(String(r.status));
          return r.json();
        })
        .then(function (info) {
          if (resuming !== view || beforeSelection !== opening || threadId || chat) return;
          if (!info) { forget(); drafts.switchTo(draftKey("")); return; }
          chat = info;
          chat.replayTo = info.events;
          drafts.switchTo(draftKey(info.thread_id || ""));
          if (info.thread_id) {
            threadId = info.thread_id;
            header.setThread(threadId, undefined, info.debates);
            sayAide(window.HuoAides.thread(threadId));
            sidebar.refresh(threadId);
            workers.setThread(threadId);
          }
          lock(info);
          setBusy(info.busy);
          renderQueue(info.queue);
          listen();
        }).catch(function (error) {
          console.warn("Rejoining the chat", error.name);
          if (resuming === view && beforeSelection === opening && !threadId && !chat) drafts.switchTo(draftKey(""));
        });
    }
  }
  refreshQuota();
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) return;
    if (chat && !source) listen();
    refreshQuota();
    renderCold();                  // a timer may have slept with the phone
  });
})();
