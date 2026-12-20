// Shift left (SL, docs/shift-left.md): the cards of the SHIFT-LEFT lines an agent writes.
//
// The server keeps each line when the turn or the task ends (baton/shift_left.py) and the
// page draws its card from /api/shift-left/<id>. Nothing here writes a rule by itself: a
// global rule is written by Huo's server when the owner presses Apply, exactly as the card
// shows it (rule, files and diff); a note goes through the note card's own Keep.
(function () {
  "use strict";
  var LEVELS = ["check", "skill", "repo", "global", "nota", "note", "notes", "test", "tests", "repository", "repositorio", "skills"];
  var LINE = /^[ \t>*_`-]*SHIFT-LEFT[*_`]*[ \t]*[:：][ \t]*(.*?)[ \t*_`]*$/i;
  var FENCE = /^[ \t]*(`{3,}|~{3,})/;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function fill(str, a, b) {
    var out = String(str || "");
    out = out.replace("%s", a == null ? "" : a);
    return b == null ? out : out.replace("%s", b);
  }

  // The answer's text without its SHIFT-LEFT lines (the cards show them). The same
  // grammar as shift_left.parse: a line of its own, outside code blocks, a known level.
  function hide(text) {
    var fence = "", out = [];
    String(text || "").split("\n").forEach(function (line) {
      var open = FENCE.exec(line);
      if (open) {
        if (!fence) fence = open[1][0];
        else if (open[1][0] === fence) fence = "";
        out.push(line);
        return;
      }
      var m = !fence && LINE.exec(line);
      if (m) {
        var level = (m[1].split("|")[0] || "").replace(/[\s*_`'"]/g, "").toLowerCase();
        if (m[1].split("|").length >= 3 && LEVELS.indexOf(level) >= 0) return;
      }
      out.push(line);
    });
    return out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
  }

  function post(url, body, csrf) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf || "" },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) { var e = new Error(j.detail || "HTTP " + r.status); e.status = r.status; throw e; }
        return j;
      });
    });
  }

  // One card. `opts`: { csrf, T, noteCard(line, hooks) } — the chat passes the note card
  // of chat-common.js so a `nota` line is the same card as a NOTE-PROPOSAL.
  function card(id, opts) {
    opts = opts || {};
    var T = opts.T || {};
    var box = el("div", "sl-card");
    box.dataset.sl = id;
    var data = null, editing = false;

    function error(msg) {
      var err = box.querySelector(".sl-error") || box.appendChild(el("p", "sl-error warn small"));
      err.textContent = msg;
    }
    function stateText(e) {
      if (e.state === "applied") return e.by === "agent" ? T.sl_by_agent : T.sl_applied;
      return e.state === "discarded" ? T.sl_discarded : T.sl_proposed;
    }
    function head(e) {
      var row = el("div", "sl-head");
      row.appendChild(el("strong", "sl-title", (T.sl_label || "Shift left") + " · " + e.level));
      row.appendChild(el("span", "sl-state muted small" + (e.state === "proposed" ? " is-waiting" : ""), stateText(e)));
      return row;
    }
    function origin(e) {
      var link = e.link || {};
      if (!link.pr && !link.branch) return null;
      var p = el("p", "sl-origin muted small");
      if (link.pr) {
        var a = el("a", "", T.sl_pr || "Pull request");
        a.href = link.pr; a.target = "_blank"; a.rel = "noopener";
        p.appendChild(a);
      } else {
        p.appendChild(el("span", "", (T.sl_branch || "Branch") + ": "));
        p.appendChild(el("code", "", link.branch));
      }
      return p;
    }
    function repeat(e) {
      if (!e.repeat) return null;
      return el("p", "sl-repeat warn small", fill(T.sl_repeat, e.repeat.level, e.repeat.at));
    }
    function draw(e) {
      data = e;
      box.replaceChildren();
      box.classList.toggle("is-finished", e.state !== "proposed");
      box.dataset.level = e.level;
      if (e.level === "nota" && e.state === "proposed" && opts.noteCard) {
        // The note card itself: Keep saves the note (and marks this line), Discard drops it.
        var note = opts.noteCard(e.rule, {
          extra: { shift_left: e.id },
          onDiscard: function () { post("/api/shift-left/" + encodeURIComponent(e.id) + "/discard", {}, opts.csrf).catch(function () {}); }
        });
        if (note) {
          var r = repeat(e);
          if (r) box.appendChild(r);
          box.appendChild(note);
          return;
        }
      }
      box.appendChild(head(e));
      box.appendChild(el("p", "sl-rule", e.applied_rule || e.rule));
      if (e.target || e.applied_target) box.appendChild(el("p", "sl-target muted small", (T.sl_target || "Target") + ": " + (e.applied_target || e.target)));
      var rep = repeat(e);
      if (rep) box.appendChild(rep);
      if (e.problem_text && e.state === "proposed") box.appendChild(el("p", "warn small", e.problem_text));
      var org = origin(e);
      if (org) box.appendChild(org);
      if (e.level === "global" && e.state === "applied" && (e.files || []).length) {
        var paths = e.files.map(function (f) { return f.path; }).join(", ");
        var done = el("p", "sl-done muted small", fill(T.sl_written, paths));
        var backups = e.files.filter(function (f) { return f.backup; }).map(function (f) { return f.backup; });
        if (backups.length) done.textContent += " " + fill(T.sl_backup, backups.join(", "));
        box.appendChild(done);
      }
      if (e.state !== "proposed") return;
      if (e.level === "global") drawGlobal(e);
      else if (e.level === "nota") drawNote(e);
    }
    function drawGlobal(e) {
      var ed = e.edit || { files: [] };
      if (editing) {
        var form = el("div", "sl-edit");
        var label = el("label", "sl-edit-label small", T.sl_rule || "Rule");
        var input = el("textarea", "sl-edit-rule");
        input.rows = 2; input.maxLength = 300; input.value = ed.rule || e.rule;
        label.appendChild(input);
        form.appendChild(label);
        var tlabel = el("label", "sl-edit-label small", T.sl_target || "Target");
        var select = el("select", "sl-edit-target");
        (e.targets || []).forEach(function (t) {
          var o = el("option", "", t.path);
          o.value = t.key;
          if ((ed.keys || []).length === 1 && ed.keys[0] === t.key) o.selected = true;
          if ((ed.keys || []).length === 4 && t.key === "todos") o.selected = true;
          select.appendChild(o);
        });
        tlabel.appendChild(select);
        form.appendChild(tlabel);
        var show = el("button", "btn small ghost", T.sl_preview || "Show the change");
        show.type = "button";
        show.addEventListener("click", function () {
          post("/api/shift-left/" + encodeURIComponent(e.id) + "/preview", { rule: input.value, target: select.value }, opts.csrf)
            .then(function (v) { draw(v); })
            .catch(function (err) { error(err.message); });
        });
        form.appendChild(show);
        box.appendChild(form);
      }
      if (ed.error) box.appendChild(el("p", "sl-error warn small", ed.error));
      (ed.files || []).forEach(function (f) {
        var file = el("div", "sl-file");
        var line = el("p", "sl-file-head small");
        line.appendChild(el("code", "", f.path));
        var note = f.error_text || (f.same ? T.sl_same : !f.exists ? T.sl_new_file : "");
        if (note) line.appendChild(el("span", f.error ? " warn" : " muted", " · " + note));
        file.appendChild(line);
        if (f.diff) file.appendChild(el("pre", "sl-diff", f.diff));
        box.appendChild(file);
      });
      var row = el("div", "sl-actions");
      var writable = !ed.error && (ed.files || []).some(function (f) { return !f.error && !f.same; });
      var blocked = (ed.files || []).some(function (f) { return f.error && f.error !== "not_installed"; });
      var apply = el("button", "btn small", T.sl_apply || "Apply");
      apply.type = "button";
      apply.disabled = !writable || blocked;
      apply.addEventListener("click", function () {
        var bases = {};
        (ed.files || []).forEach(function (f) { if (!f.error) bases[f.key] = f.base; });
        apply.disabled = true;
        post("/api/shift-left/" + encodeURIComponent(e.id) + "/apply",
          { rule: ed.rule, target: (ed.keys || []).length === 4 ? "todos" : (ed.keys || []).join(","), bases: bases }, opts.csrf)
          .then(function (v) { editing = false; draw(v); })
          .catch(function (err) {
            // A file changed since this diff: draw the new diff, then say why.
            if (err.status === 409) refresh(ed.rule, (ed.keys || []).join(","), err.message);
            else { apply.disabled = false; error(err.message); }
          });
      });
      row.appendChild(apply);
      var retouch = el("button", "btn small ghost", T.sl_retouch || "Retouch");
      retouch.type = "button";
      retouch.setAttribute("aria-pressed", editing ? "true" : "false");
      retouch.addEventListener("click", function () { editing = !editing; draw(data); });
      row.appendChild(retouch);
      row.appendChild(discardButton(e));
      box.appendChild(row);
    }
    function drawNote(e) {
      // On /notes (no chat): keep it for every conversation, or drop it.
      var row = el("div", "sl-actions");
      var keep = el("button", "btn small", T.notes_keep_global || "Keep for every conversation");
      keep.type = "button";
      keep.addEventListener("click", function () {
        post("/api/chat-notes/append", { scope: "global", text: e.rule, shift_left: e.id }, opts.csrf)
          .then(function () { load(); })
          .catch(function (err) { error(err.message); });
      });
      row.appendChild(keep);
      row.appendChild(discardButton(e));
      box.appendChild(row);
    }
    function discardButton(e) {
      var b = el("button", "btn small ghost", T.sl_discard || "Discard");
      b.type = "button";
      b.addEventListener("click", function () {
        post("/api/shift-left/" + encodeURIComponent(e.id) + "/discard", {}, opts.csrf)
          .then(function (v) { editing = false; draw(v); })
          .catch(function (err) { error(err.message); });
      });
      return b;
    }
    function refresh(rule, target, why) {
      post("/api/shift-left/" + encodeURIComponent(id) + "/preview", { rule: rule, target: target }, opts.csrf)
        .then(function (v) { draw(v); if (why) error(why); })
        .catch(function (err) { error(err.message); });
    }
    function load() {
      return fetch("/api/shift-left/" + encodeURIComponent(id), { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (e) { if (e) draw(e); else box.remove(); })
        .catch(function () {});
    }
    load();
    return box;
  }

  // /notes: the list's cards, for the lines that still wait for the owner.
  function initList() {
    var list = document.querySelector("[data-sl-list]");
    if (!list) return;
    var T = {};
    try { T = JSON.parse((document.getElementById("sl-strings") || {}).textContent || "{}"); } catch (e) {}
    list.querySelectorAll("[data-sl-card]").forEach(function (slot) {
      slot.appendChild(card(slot.getAttribute("data-sl-card"), { csrf: list.getAttribute("data-csrf") || "", T: T }));
    });
  }

  window.HuoShiftLeft = { hide: hide, card: card };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initList);
  else initList();
})();
