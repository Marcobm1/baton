// Drafts that survive (GN-107, docs/drafts.md): what the owner typed in a form or
// a chat composer is kept in localStorage, so a reload, a closed tab or a phone
// that reclaimed the page does not lose it.
//
//  - Saved a moment after typing, and at once on pagehide / when the page is hidden.
//  - Put back with a small "Draft restored · Discard" line, only into an empty
//    field: never over a form the server already filled in (?followup=, ?title=,
//    a map run, a chat hand-over, a failed submit that came back filled).
//  - Gone after a successful submit or send, and after 7 days.
//
// Forms opt in with `data-draft="<name>"` (every plain text field in them is
// kept). A chat composer binds its textarea with BatonDrafts.field() and
// follows the conversation with switchTo() / rekey(). Without JS nothing here
// runs and the pages behave as before.
(function () {
  "use strict";
  var PREFIX = "baton-draft:";            // every key this file writes starts with it
  var TTL = 7 * 24 * 60 * 60 * 1000;      // a draft nobody touched for a week is dropped
  var DELAY = 400;                        // ms of quiet before a typed change is saved
  var script = document.currentScript;
  var words = {
    restored: (script && script.dataset.restored) || "Draft restored",
    discard: (script && script.dataset.discard) || "Discard"
  };
  var live = [];

  function storage() { try { return window.localStorage; } catch (e) { return null; } }
  function read(key) {
    var ls = storage();
    if (!ls) return null;
    try {
      var raw = ls.getItem(PREFIX + key);
      if (!raw) return null;
      var rec = JSON.parse(raw);
      if (rec && typeof rec.t === "number" && rec.v && typeof rec.v === "object" && Date.now() - rec.t < TTL) return rec;
      ls.removeItem(PREFIX + key);        // expired or damaged
    } catch (e) { /* unreadable storage or JSON: behave as if there is no draft */ }
    return null;
  }
  function remove(key) {
    var ls = storage();
    try { if (ls) ls.removeItem(PREFIX + key); } catch (e) { /* storage refused: nothing to remove */ }
  }
  // Saves `values` ({field: text}); all empty removes the draft instead.
  function write(key, values, submitted) {
    var ls = storage();
    if (!ls) return;
    var filled = Object.keys(values).some(function (n) { return values[n].trim() !== ""; });
    if (!filled) { remove(key); return; }
    var rec = { t: Date.now(), v: values };
    if (submitted) rec.sub = 1;
    try { ls.setItem(PREFIX + key, JSON.stringify(rec)); } catch (e) { /* storage full or blocked: the draft is best effort */ }
  }

  // Runs once per page, before anything is restored. Drops drafts older than 7
  // days, and drafts of a form that was submitted: those succeeded unless this
  // page is the same form again marked data-draft-failed by the server.
  function sweep(failed) {
    var ls = storage();
    if (!ls) return;
    var keys = [];
    try { for (var i = 0; i < ls.length; i++) keys.push(ls.key(i)); } catch (e) { return; }
    keys.forEach(function (full) {
      if (full.indexOf(PREFIX) !== 0) return;
      var key = full.slice(PREFIX.length), rec = read(key);   // read() removes the expired ones
      if (!rec || !rec.sub) return;
      if (failed.indexOf(key) >= 0) write(key, rec.v);        // keep it, without the "submitted" mark
      else remove(key);
    });
  }

  function anchor(field) {
    var label = field.closest("label");
    if (label) return label;
    var prev = field.previousElementSibling;
    return prev && prev.tagName === "LABEL" && prev.htmlFor && prev.htmlFor === field.id ? prev : field;
  }

  // fields: {name: element}. options: key (start bound), before (element the
  // note goes above), watch (also notice `el.value = ...` made by the page).
  function create(fields, options) {
    var names = Object.keys(fields);
    var key = "", timer = 0, quiet = false, sent = false, dirty = false, note = null;
    var native = HTMLTextAreaElement.prototype, inputNative = HTMLInputElement.prototype;
    // A different tab can edit this key while this one is still composing.
    var original = "";
    function elsewhere() {
      if (!options.watch || !key.endsWith(":new")) return false;
      var latest = read(key)?.v.text || "";
      return latest !== original && latest !== fields.text.value;
    }

    function values() {
      var out = {};
      names.forEach(function (n) { out[n] = fields[n].value; });
      return out;
    }
    function empty() {
      var out = {};
      names.forEach(function (n) { out[n] = ""; });
      return out;
    }
    function filled() { return names.some(function (n) { return fields[n].value.trim() !== ""; }); }
    function hideNote() { if (note) note.hidden = true; }
    function save() {
      clearTimeout(timer); timer = 0;
      // Only what was typed here is written: a form that never changed must not
      // wipe a draft another tab saved in the meantime.
      if (!key || quiet || sent || !dirty || elsewhere()) return;
      dirty = false;
      write(key, values());
      if (options.watch) original = read(key)?.v.text || "";
      if (!filled()) hideNote();
    }
    function later() {
      if (!key || quiet || sent) return;
      dirty = true;
      clearTimeout(timer);
      timer = setTimeout(save, DELAY);
    }
    // Sets the fields without saving, and tells the page (autosize, send button).
    function put(v) {
      quiet = true;
      try {
        names.forEach(function (n) {
          var el = fields[n], proto = el instanceof HTMLTextAreaElement ? native : inputNative;
          Object.getOwnPropertyDescriptor(proto, "value").set.call(el, v[n] || "");
          el.dispatchEvent(new Event("input", { bubbles: true }));
        });
      } finally { quiet = false; }
    }
    function showNote() {
      if (!note) {
        note = document.createElement("p");
        note.className = "draft-note small muted wide";
        note.setAttribute("role", "status");
        var label = document.createElement("span");
        label.textContent = words.restored + " · ";
        var button = document.createElement("button");
        button.type = "button";
        button.className = "draft-discard";
        button.textContent = words.discard;
        button.addEventListener("click", discard);
        note.append(label, button);
        var before = options.before || anchor(fields[names[0]]);
        before.parentNode.insertBefore(note, before);
      }
      note.hidden = false;
    }
    function restore() {
      var rec = key && read(key);
      original = rec?.v.text || "";
      if (rec) { put(rec.v); showNote(); }
    }
    function discard() {
      clearTimeout(timer); timer = 0;
      if (key && !elsewhere()) remove(key);
      original = "";
      put(empty());
      hideNote();
      fields[names[0]].focus();
    }

    names.forEach(function (n) { fields[n].addEventListener("input", later); });
    if (options.watch) {
      // The chat code clears and refills its textarea with `text.value = ...`,
      // which fires no event; catching it keeps the saved draft in step.
      names.forEach(function (n) {
        var el = fields[n], proto = el instanceof HTMLTextAreaElement ? native : inputNative;
        var own = Object.getOwnPropertyDescriptor(proto, "value");
        Object.defineProperty(el, "value", {
          configurable: true,
          get: function () { return own.get.call(this); },
          set: function (v) { own.set.call(this, v); later(); }
        });
      });
    }

    var api = {
      // Follow another conversation: keep this one's text under its own key,
      // show the other's. The first call only restores into an empty field.
      switchTo: function (next) {
        if (next === key) return;
        var first = !key;
        save();
        key = next; sent = false; hideNote();
        if (first && filled()) { later(); return; }     // the browser already refilled it
        put(empty());
        restore();
      },
      // Attachments stay in the current tab. Never put file contents in storage or mix
      // them into a different draft. Verify a text transfer before releasing its source.
      transfer: function (next, useExisting, files) {
        var text = fields.text.value;
        if (next === key) return "ok";
        if (!key || elsewhere()) return "blocked";
        var existing = read(next);
        if (files && existing?.v.text) return "files";
        if (!text.trim() && !files) {
          api.switchTo(next);
          return "ok";
        }
        if (existing?.v.text && existing.v.text !== text) {
          save();
          if (read(key)?.v.text !== text) return "blocked";
          if (!useExisting) return "conflict";
          api.switchTo(next);
          return "ok";
        }
        if (text.trim()) {
          write(next, { text: text });
          if (read(next)?.v.text !== text) return "blocked";
        }
        api.rekey(next);
        return "ok";
      },
      // The conversation got its id: the text typed so far follows it.
      rekey: function (next) {
        if (next === key) return;
        clearTimeout(timer); timer = 0;
        if (key && !elsewhere()) remove(key);
        key = next; sent = false;
        original = read(next)?.v.text || "";
        later();
      },
      // The conversation was deleted: its draft goes with it.
      drop: function () {
        clearTimeout(timer); timer = 0;
        if (key && !elsewhere()) remove(key);
        original = "";
        hideNote();
        put(empty());
      },
      discard: discard,
      save: save,
      // A submit: keep the text marked "submitted" until the next page says whether it worked.
      submit: function (event) {
        if (!key) return;
        clearTimeout(timer); timer = 0;
        write(key, values(), true);
        sent = true;
        setTimeout(function () {     // another handler stopped the submit: the form is still ours
          if (event.defaultPrevented) { sent = false; later(); }
        }, 0);
      }
    };
    live.push(api);
    if (options.key) api.switchTo(options.key);
    return api;
  }

  function flushAll() { live.forEach(function (d) { d.save(); }); }
  window.addEventListener("pagehide", flushAll);
  document.addEventListener("visibilitychange", function () { if (document.hidden) flushAll(); });

  var forms = Array.prototype.slice.call(document.querySelectorAll("form[data-draft]"));
  sweep(forms.filter(function (f) { return f.hasAttribute("data-draft-failed"); })
    .map(function (f) { return "form:" + f.dataset.draft; }));
  forms.forEach(function (form) {
    var fields = {};
    Array.prototype.forEach.call(form.elements, function (el) {
      var text = el instanceof HTMLTextAreaElement || (el instanceof HTMLInputElement && (el.type === "text" || el.type === "search"));
      if (text && el.name && !el.disabled && !el.hasAttribute("data-draft-skip")) fields[el.name] = el;
    });
    var names = Object.keys(fields);
    if (!names.length || form.hasAttribute("data-draft-skip")) return;
    // Anything the server filled in is somebody's choice: leave the form alone.
    if (names.some(function (n) { return fields[n].defaultValue.trim() !== ""; })) return;
    var draft = create(fields, { key: "form:" + form.dataset.draft });
    form.addEventListener("submit", draft.submit);
  });

  window.BatonDrafts = {
    // Leaves `value` as the draft of the chat composer under `key` ("chat:<agent>:new"), for the
    // page that opens next (the usage-limit card's "Switch to", GN-116).
    stash: function (key, value) { write(key, { text: String(value || "") }); },
    // HX-58: whether something is written there, for the list of conversations.
    has: function (key) { var rec = read(key); return !!rec && String(rec.v.text || "").trim() !== ""; },
    // HX-118: these words went while he was already in another conversation. Others written there since stay.
    forget: function (key, value) { var rec = read(key); if (rec && String(rec.v.text || "").trim() === String(value || "").trim()) remove(key); },
    // Keeps one chat textarea; call switchTo("chat:<agent>:<thread or new>") to start.
    field: function (el, options) {
      options = options || {};
      return create({ text: el }, { before: options.before, watch: true });
    }
  };
})();
