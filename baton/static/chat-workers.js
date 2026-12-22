// Workers launched from the chat (CH-07). A worker is a task in the ordinary
// queue, linked to this conversation: its own worktree, agent and model, a
// pull request at the end. This file draws the launch form, one card per
// worker with its live state, and the result when it ends. A result only ever
// reaches the conversation's agent through the composer, after a click, or, for
// a worker the agent asked for (AO-08), when he ticked "Give it the result".
(function () {
  var BC = window.BatonChat;
  if (!BC) return;
  var el = BC.el;

  function createWorkers(opts) {
    var T = opts.T || {}, csrf = opts.csrf, log = opts.log, root = opts.root;
    var threadId = "", form = null, byId = {}, timer = null, gen = 0;
    var POLL_MS = 4000;

    function api(path, body) {
      return fetch(path, body === undefined ? { cache: "no-store" } : {
        method: "POST", headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
        body: JSON.stringify(body)
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) throw new Error(j.detail || "HTTP " + r.status);
          return j;
        });
      });
    }
    function base() { return "/api/chat-threads/" + encodeURIComponent(threadId) + "/workers"; }

    // ------------------------------------------------------------- state
    // The launch buttons only show where a worker can run (CSS: .has-workers).
    function setThread(id) {
      var mine = ++gen;
      threadId = id || "";
      form = null;
      root.classList.remove("has-workers");
      if (!threadId) { stop(); return; }
      api(base() + "/form").then(function (f) {
        if (mine !== gen) return;
        form = f;
        root.classList.toggle("has-workers", !!f.allowed);
      }).catch(function () {});
      refresh();
      requests();
    }
    function reset() { gen++; reqGen++; threadId = ""; form = null; byId = {}; reqs = {}; stop(); root.classList.remove("has-workers"); }
    function stop() { if (timer) { clearTimeout(timer); timer = null; } }
    function refresh() {
      stop();
      if (!threadId) return;
      var mine = gen;
      api(base()).then(function (res) {
        if (mine !== gen) return;
        var open = false;
        (res.workers || []).forEach(function (w) {
          byId[w.id] = w;
          updateCards(w);
          if (w.finished) ensureResult(w);
          else open = true;
        });
        // A card whose task is no longer listed (deleted from the database by hand).
        log.querySelectorAll(".worker-card:not(.is-result)").forEach(function (c) {
          if (!byId[c.dataset.worker]) c.querySelector(".worker-meta").textContent = T.worker_gone || "";
        });
        // Only while one is still working, and not while the page is hidden.
        if (open) timer = setTimeout(function () { if (!document.hidden) refresh(); else timer = null; }, POLL_MS);
      }).catch(function () { timer = setTimeout(refresh, POLL_MS * 3); });
    }
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden && threadId && !timer) refresh();
    });

    // ------------------------------------------------------------- cards
    function links(row, w) {
      // HX-04: its result, plan, changes, checks and log, beside the conversation.
      if (window.HuoPanel) {
        var look = el("button", "btn small ghost", T.worker_look || "Details");
        look.type = "button";
        look.addEventListener("click", function () { window.HuoPanel.open("work", { kind: "task", id: w.id }); });
        row.appendChild(look);
      }
      var task = el("a", "btn small ghost", T.worker_open_task || "Open task");
      task.href = w.url || "/tasks/" + encodeURIComponent(w.id);
      row.appendChild(task);
      if (w.pr_url) {
        var pr = el("a", "btn small ghost", (T.worker_open_pr || "Pull request") + (w.merged ? " · " + (T.worker_merged || "merged") : ""));
        pr.href = w.pr_url;
        pr.rel = "noopener";
        row.appendChild(pr);
      }
    }
    // The card where the worker was launched; its state changes as the task runs.
    function launchCard(id, title) {
      var card = el("div", "worker-card");
      card.dataset.worker = id;
      var head = el("div", "worker-head");
      head.appendChild(el("strong", "worker-label", T.worker_btn || "Worker"));
      head.appendChild(el("span", "worker-state"));
      card.appendChild(head);
      card.appendChild(el("p", "worker-title", title || ""));
      card.appendChild(el("p", "worker-meta muted small"));
      card.appendChild(el("div", "worker-actions"));
      log.appendChild(card);
      if (opts.onInsert) opts.onInsert();
      if (byId[id]) fill(card, byId[id]);
      return card;
    }
    function fill(card, w) {
      var state = card.querySelector(".worker-state");
      state.textContent = w.status_label || w.status;
      state.className = "worker-state pill st st-" + w.status;
      card.querySelector(".worker-title").textContent = w.title;
      var meta = w.who || "";
      if (!w.finished && (w.step || w.message)) meta += (meta ? " — " : "") + (w.step || w.message);
      card.querySelector(".worker-meta").textContent = meta;
      var row = card.querySelector(".worker-actions");
      row.replaceChildren();
      links(row, w);
      card.classList.toggle("is-finished", !!w.finished);
    }
    function updateCards(w) {
      log.querySelectorAll('.worker-card[data-worker="' + CSS.escape(w.id) + '"]:not(.is-result)').forEach(function (c) { fill(c, w); });
      var res = log.querySelector('.worker-card.is-result[data-worker="' + CSS.escape(w.id) + '"]');
      if (res) fillResult(res, w);
    }
    // The result, as a line of the conversation (saved by the server).
    function resultCard(id, text) {
      var card = el("div", "worker-card is-result");
      card.dataset.worker = id;
      var head = el("div", "worker-head");
      head.appendChild(el("strong", "worker-label", T.worker_result || "Worker result"));
      head.appendChild(el("span", "worker-state"));
      card.appendChild(head);
      card.appendChild(el("p", "worker-title"));
      var body = el("div", "worker-body msg-body");
      if (text) body.innerHTML = BC.md(text);
      else body.appendChild(el("p", "muted", T.worker_no_result || "The worker left no report."));
      card.appendChild(body);
      card.appendChild(el("div", "worker-actions"));
      log.appendChild(card);
      if (opts.onInsert) opts.onInsert();
      if (byId[id]) fillResult(card, byId[id]);
      return card;
    }
    function fillResult(card, w) {
      var state = card.querySelector(".worker-state");
      state.textContent = w.status_label || w.status;
      state.className = "worker-state pill st st-" + w.status;
      card.querySelector(".worker-title").textContent = w.title;
      var row = card.querySelector(".worker-actions");
      if (row.dataset.ready) return;
      row.dataset.ready = "1";
      if (w.agent_text) {
        var give = el("button", "btn small", T.worker_give || "Give to the agent");
        give.type = "button";
        give.title = T.worker_give_help || "";
        give.addEventListener("click", function () {
          opts.onGive(w.agent_text);
          give.textContent = T.worker_given || "In the message box";
          setTimeout(function () { give.textContent = T.worker_give || "Give to the agent"; }, 2000);
        });
        row.appendChild(give);
      }
      links(row, w);
    }
    function ensureResult(w) {
      if (log.querySelector('.worker-card.is-result[data-worker="' + CSS.escape(w.id) + '"]')) return;
      resultCard(w.id, w.result || "");
    }
    // A saved line of the conversation: "worker:<id>", "worker-result:<id>" or,
    // where the agent asked for one (AO-08), "worker-request:<id>".
    function renderSaved(m) {
      var launch = /^worker:(.+)$/.exec(m.meta || ""), result = /^worker-result:(.+)$/.exec(m.meta || "");
      var asked = /^worker-request:(.+)$/.exec(m.meta || "");
      if (launch) launchCard(launch[1], m.content);
      else if (result) resultCard(result[1], m.content);
      else if (asked) requestCard(asked[1], m.content);
      return !!(launch || result || asked);
    }

    // ------------------------------------------------------------ requests (AO-08)
    // A worker the agent asked for. The server saved it when the turn ended; the card
    // shows what the worker would be told and really allowed, and Approve, Change, Deny.
    // The agent never chooses the agent, model or permissions: Huo's suggestion is first.
    var reqs = {}, reqGen = 0;
    function reqBase() { return "/api/chat-threads/" + encodeURIComponent(threadId) + "/worker-requests"; }
    function requestCard(id, what) {
      var card = log.querySelector('.wreq-card[data-wreq="' + CSS.escape(id) + '"]');
      if (card) return card;
      card = el("div", "worker-card wreq-card");
      card.dataset.wreq = id;
      var head = el("div", "worker-head");
      head.appendChild(el("strong", "worker-label", T.wreq_label || "Worker request"));
      head.appendChild(el("span", "worker-state"));
      card.appendChild(head);
      card.appendChild(el("p", "worker-title", what || ""));
      card.appendChild(el("p", "worker-meta muted small"));
      card.appendChild(el("div", "worker-body msg-body"));
      card.appendChild(el("div", "wreq-choice"));
      card.appendChild(el("div", "worker-actions"));
      log.appendChild(card);
      if (opts.onInsert) opts.onInsert();
      if (reqs[id]) fillRequest(card, reqs[id]);
      return card;
    }
    function requests() {
      if (!threadId) return;
      var mine = ++reqGen, tid = threadId;
      api(reqBase()).then(function (res) {
        if (mine !== reqGen || tid !== threadId) return;
        (res.requests || []).forEach(function (r) {
          reqs[r.id] = r;
          fillRequest(requestCard(r.id, r.what), r);
        });
      }).catch(function () {});
    }
    function decide(r, body, card) {
      card.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
      var err = card.querySelector(".worker-error");
      return api(reqBase() + "/" + encodeURIComponent(r.id), body).then(function (res) {
        if (res.request) { reqs[r.id] = res.request; fillRequest(card, res.request); }
        if (res.task_id) { launchCard(res.task_id, r.what); refresh(); }
      }).catch(function (e) {
        card.querySelectorAll("button").forEach(function (b) { b.disabled = false; });
        if (err) { err.textContent = (T.error || "Error:") + " " + e.message; err.hidden = false; }
      });
    }
    function fillRequest(card, r) {
      var state = card.querySelector(".worker-state");
      state.textContent = (r.state_label || r.state) + (r.via === "telegram" ? " · " + (T.wreq_via_telegram || "on Telegram") : "");
      state.className = "worker-state pill wreq-" + r.state;
      card.classList.toggle("is-finished", r.state !== "open");
      card.querySelector(".worker-title").textContent = r.what;
      var meta = r.role ? (T.wreq_role || "Role") + ": " + r.role : "";
      if (r.who) meta += (meta ? " · " : "") + r.who;
      if (r.state === "changed" && r.note) meta += (meta ? " — " : "") + r.note;
      card.querySelector(".worker-meta").textContent = meta;
      card.querySelector(".worker-body").innerHTML = BC.md(r.instructions || "");
      var choice = card.querySelector(".wreq-choice"), row = card.querySelector(".worker-actions");
      choice.replaceChildren();
      row.replaceChildren();
      if (r.task_url) {
        var task = el("a", "btn small ghost", T.worker_open_task || "Open task");
        task.href = r.task_url;
        row.appendChild(task);
      }
      if (r.state !== "open") return;
      var sel = null, perm = null, give = null;
      if (r.choices && r.choices.length) {
        // One list of "agent · model", Huo's suggestion first and marked.
        sel = el("select", "");
        var s = r.suggested || {}, items = [];
        r.choices.forEach(function (c) {
          var models = c.models.length ? c.models : [{ id: "", label: T.worker_f_default || "Default" }];
          if (c.agent !== "opencode") models = [{ id: "", label: T.worker_f_default || "Default" }].concat(c.models);
          models.forEach(function (m) {
            var unique = items.every(function (x) { return !(x.agent === c.agent && x.model === m.id); });
            if (unique) items.push({ agent: c.agent, model: m.id, label: c.label + " · " + m.label, perm: c.permissions });
          });
        });
        items.sort(function (a, b) {
          var sa = a.agent === s.agent && a.model === s.model, sb = b.agent === s.agent && b.model === s.model;
          return sa === sb ? 0 : (sa ? -1 : 1);
        });
        items.forEach(function (x) {
          var mark = x.agent === s.agent && x.model === s.model ? " (" + (T.wreq_suggested || "suggested") + ")" : "";
          var o = el("option", "", x.label + mark);
          o.value = x.agent + "|" + x.model;
          o.dataset.perm = x.perm || "";
          sel.appendChild(o);
        });
        perm = el("p", "wreq-perm small");
        var syncPerm = function () {
          var o = sel.options[sel.selectedIndex];
          perm.textContent = (T.wreq_perm || "Permissions") + ": " + (o ? o.dataset.perm : "");
        };
        sel.addEventListener("change", syncPerm);
        syncPerm();
        var who = el("label", "worker-field");
        who.appendChild(el("span", "worker-field-label", T.wreq_who || "Worker"));
        who.appendChild(sel);
        choice.appendChild(who);
        choice.appendChild(perm);
        var box = el("label", "worker-check");
        give = el("input", "");
        give.type = "checkbox";
        box.appendChild(give);
        box.appendChild(document.createTextNode(" " + (T.wreq_give || "Give it the result when it ends")));
        choice.appendChild(box);
      } else if (r.reason) {
        choice.appendChild(el("p", "muted small", r.reason));
      }
      var err = el("p", "worker-error");
      err.hidden = true;
      choice.appendChild(err);
      if (sel) {
        var ok = el("button", "btn small", T.wreq_approve || "Approve");
        ok.type = "button";
        ok.addEventListener("click", function () {
          var v = sel.value.split("|");
          decide(r, { action: "approve", agent: v[0], model: v.slice(1).join("|"), give_result: !!(give && give.checked) }, card);
        });
        row.appendChild(ok);
      }
      var change = el("button", "btn small ghost", T.wreq_change || "Change");
      change.type = "button";
      change.addEventListener("click", function () {
        if (choice.querySelector(".wreq-note")) return;
        var note = el("textarea", "wreq-note");
        note.rows = 3;
        note.placeholder = T.wreq_note_ph || "";
        note.setAttribute("aria-label", T.wreq_change || "Change");
        var send = el("button", "btn small", T.wreq_send_change || "Send note");
        send.type = "button";
        send.addEventListener("click", function () {
          decide(r, { action: "change", note: note.value }, card);
        });
        choice.appendChild(note);
        choice.appendChild(send);
        note.focus();
      });
      row.appendChild(change);
      var deny = el("button", "btn small ghost", T.wreq_deny || "Deny");
      deny.type = "button";
      deny.addEventListener("click", function () { decide(r, { action: "deny" }, card); });
      row.appendChild(deny);
    }

    // -------------------------------------------------------------- launch
    // A button that opens the form with `source()` as the instructions.
    // `label: false` draws the word with CSS, so it is not part of the text it
    // sits in (a plan item reads as the step alone); the name stays for screen readers.
    function button(source, cls, label) {
      var name = T.worker_btn || "Worker";
      var b = el("button", "worker-launch " + (cls || ""), label === false ? null : name);
      b.type = "button";
      b.title = T.worker_btn_help || "";
      if (label === false) { b.dataset.label = name; b.setAttribute("aria-label", name); }
      b.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); open(source()); });
      return b;
    }
    function attach(metaEl, getText) {
      if (!metaEl || metaEl.querySelector(".worker-launch")) return;
      var b = button(getText, "msg-worker msg-act");
      b.prepend(window.HuoIcon.el("person"));
      b.lastChild.replaceWith(el("span", "msg-act-word", T.worker_btn || "Worker"));
      b.setAttribute("aria-label", T.worker_btn || "Worker");
      metaEl.appendChild(b);
    }
    function field(labelText, input) {
      var wrap = el("label", "worker-field");
      wrap.appendChild(el("span", "worker-field-label", labelText));
      wrap.appendChild(input);
      return wrap;
    }
    function option(sel, value, label) {
      var o = el("option", "", label);
      o.value = value;
      sel.appendChild(o);
    }
    function open(sourceText, openerEl) {
      if (!form || !form.allowed) return;
      var opener = openerEl || document.activeElement;
      var dialog = el("dialog", "worker-dialog");
      dialog.setAttribute("aria-labelledby", "worker-dialog-title");
      var box = el("form", "worker-form");
      box.method = "dialog";
      var heading = el("h3", "", T.worker_form_title || "New worker");
      heading.id = "worker-dialog-title";
      box.appendChild(heading);
      var where = (form.where_kind === "folder" ? T.worker_where_folder : T.worker_where_repo) || "";
      box.appendChild(el("p", "muted small", where.replace("{where}", form.where)));
      var src = String(sourceText || "").trim();
      var title = el("input");
      title.required = true;
      title.maxLength = 200;
      title.value = (src.split("\n").find(function (l) { return l.trim(); }) || "").replace(/^[#>*\-\s]+/, "").slice(0, 120);
      box.appendChild(field(T.worker_f_title || "Title", title));
      var details = el("textarea");
      details.rows = 6;
      details.value = src;
      box.appendChild(field(T.worker_f_details || "Instructions", details));
      var ctxWrap = el("label", "worker-check small");
      var ctxBox = el("input");
      ctxBox.type = "checkbox";
      ctxBox.checked = !!form.context;
      ctxWrap.appendChild(ctxBox);
      ctxWrap.appendChild(document.createTextNode(" " + (T.worker_f_context || "Add the end of this conversation")));
      if (form.context) box.appendChild(ctxWrap);

      var agentSel = el("select"), modelSel = el("select"), effortSel = el("select");
      form.choices.forEach(function (c) { option(agentSel, c.agent, c.label); });
      var row = el("div", "worker-row");
      var modelField = field(T.worker_f_model || "Model", modelSel), effortField = field(T.worker_f_effort || "Effort", effortSel);
      row.appendChild(field(T.worker_f_agent || "Agent", agentSel));
      row.appendChild(modelField);
      row.appendChild(effortField);
      box.appendChild(row);
      function choice() { return form.choices.find(function (c) { return c.agent === agentSel.value; }) || form.choices[0]; }
      function fillEfforts() {
        var c = choice(), m = c.models.find(function (x) { return x.id === modelSel.value; });
        var was = effortSel.value;
        effortSel.replaceChildren();
        option(effortSel, "", T.worker_f_default || "Default");
        ((m && m.efforts) || []).forEach(function (e) { option(effortSel, e, (form.effort_labels || {})[e] || e); });
        if (Array.from(effortSel.options).some(function (o) { return o.value === was; })) effortSel.value = was;
        effortField.hidden = effortSel.options.length < 2;
      }
      function fillModels() {
        var c = choice();
        modelSel.replaceChildren();
        if (c.agent !== "opencode") option(modelSel, "", T.worker_f_default || "Default");
        c.models.forEach(function (m) { option(modelSel, m.id, m.label); });
        modelField.hidden = !c.models.length;
        fillEfforts();
      }
      agentSel.addEventListener("change", fillModels);
      modelSel.addEventListener("change", fillEfforts);
      // Start from the conversation's own agent and model, where a worker can use them.
      var d = form.default || {};
      if (form.choices.some(function (c) { return c.agent === d.agent; })) agentSel.value = d.agent;
      fillModels();
      if (Array.from(modelSel.options).some(function (o) { return o.value === d.model; })) modelSel.value = d.model;
      fillEfforts();
      if (Array.from(effortSel.options).some(function (o) { return o.value === d.effort; })) effortSel.value = d.effort;

      var err = el("p", "worker-error");
      err.hidden = true;
      box.appendChild(err);
      var actions = el("div", "worker-actions");
      var cancel = el("button", "btn ghost", T.worker_close || "Cancel");
      cancel.type = "button";
      cancel.addEventListener("click", function () { dialog.close(); });
      var go = el("button", "btn", T.worker_launch || "Launch");
      go.type = "submit";
      actions.appendChild(cancel);
      actions.appendChild(go);
      box.appendChild(actions);
      box.addEventListener("submit", function (e) {
        e.preventDefault();
        var text = details.value.trim();
        if (ctxBox.checked && form.context) text = (text ? text + "\n\n---\n" : "") + form.context;
        go.disabled = true;
        err.hidden = true;
        api(base(), { title: title.value, details: text, agent: agentSel.value, model: modelSel.value, effort: effortSel.value })
          .then(function (w) {
            byId[w.id] = w;
            dialog.close();
            launchCard(w.id, w.title);
            refresh();
          })
          .catch(function (e2) {
            err.textContent = (T.error || "Error:") + " " + e2.message;
            err.hidden = false;
            go.disabled = false;
          });
      });
      dialog.appendChild(box);
      dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });
      dialog.addEventListener("close", function () {
        dialog.remove();
        if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus();
      });
      document.body.appendChild(dialog);
      dialog.showModal();
      title.focus();
    }

    return {
      setThread: setThread, reset: reset, refresh: refresh, renderSaved: renderSaved, requests: requests,
      attach: attach, button: button, open: open,
      canLaunch: function () { return !!(form && form.allowed); }
    };
  }

  BC.createWorkers = createWorkers;
})();
