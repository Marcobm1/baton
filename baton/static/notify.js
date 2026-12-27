// Toasts and one copy helper for every page (GN-146, TL-12).
//
//   BatonNotify.toast(text, { kind: "ok" | "bad" | "info", action: { label, onClick }, ms })
//   BatonNotify.undo(text, onUndo)    -> a toast with "Undo" (TL-12)
//   BatonNotify.copy(text)            -> Promise<boolean>   (secure API first, then a fallback)
//   BatonNotify.copyAndTell(text)     -> Promise<boolean>   (copies, then toasts "Copied" or "Could not copy")
//
// Errors use role="alert", have a close button and last 8 s; the rest use role="status"
// and last 4.5 s. TL-12: up to three stay stacked (the oldest goes first), the same text
// replaces itself. A toast counts down only on a visible, focused page, while the
// pointer is outside the stack and the toast does not have keyboard focus.
// Any element with data-copy-text="..." (or data-copy-from="<selector>") is a Copy button
// that reports the outcome; the `notice` macro uses it for long errors.
(function () {
  var script = document.currentScript;
  var S = {
    copied: (script && script.dataset.copied) || "Copied",
    failed: (script && script.dataset.copyFailed) || "Could not copy",
    dismiss: (script && script.dataset.dismiss) || "Dismiss",
    undo: (script && script.dataset.undo) || "Undo"
  };
  var KINDS = { ok: 1, bad: 1, info: 1 };
  var MAX = 3;
  var shown = [];     // open toasts, oldest first
  var stack = null;

  function icon(name) { return window.HuoIcon ? window.HuoIcon.html(name) : ""; }

  function host() {
    if (!stack || !document.body.contains(stack)) {
      stack = document.createElement("div");
      stack.className = "notify-stack";
      // Expiring a neighbour would move the toast out from under a still pointer.
      stack.addEventListener("mouseenter", syncAll);
      stack.addEventListener("mouseleave", syncAll);
      document.body.appendChild(stack);
    }
    return stack;
  }

  // The window's focus as its own events say (hasFocus() can lag behind a blur).
  var focused = document.hasFocus();
  function counting() { return !document.hidden && focused && !stack.matches(":hover"); }
  function syncAll() { shown.slice().forEach(function (h) { h.sync(); }); }

  function toast(text, opts) {
    opts = opts || {};
    var kind = KINDS[opts.kind] ? opts.kind : "info";
    shown.slice().forEach(function (h) { if (h.text === String(text)) h.close(); });
    while (shown.length >= MAX) shown[0].close();
    var box = document.createElement("div");
    box.className = "notify notify-" + kind;
    box.setAttribute("role", kind === "bad" ? "alert" : "status");
    box.setAttribute("data-notify", "");
    var glyph = document.createElement("span");
    glyph.className = "notify-icon";
    glyph.innerHTML = icon(kind === "ok" ? "check" : kind === "bad" ? "warn" : "right");   // fixed markup
    box.appendChild(glyph);
    var msg = document.createElement("span");
    msg.className = "notify-text";
    msg.textContent = text;
    box.appendChild(msg);
    var left = opts.ms || (kind === "bad" ? 8000 : 4500);   // visible time still to go
    var since = 0, timer = null, inside = false, closed = false;
    var handle = {
      text: String(text),
      // Starts or pauses the countdown to match the page and the pointer.
      sync: function () {
        if (closed) return;
        var run = counting() && !inside;
        if (run && !timer) {
          since = Date.now();
          timer = setTimeout(handle.close, Math.max(0, left));
        } else if (!run && timer) {
          clearTimeout(timer);
          timer = null;
          left -= Date.now() - since;
        }
      },
      close: function () {
        if (closed) return;
        closed = true;
        clearTimeout(timer);
        box.remove();
        var i = shown.indexOf(handle);
        if (i >= 0) shown.splice(i, 1);
      }
    };
    box.addEventListener("focusin", function () { inside = true; handle.sync(); });
    box.addEventListener("focusout", function (ev) {
      inside = !!(ev.relatedTarget && box.contains(ev.relatedTarget));
      handle.sync();
    });
    if (opts.action) {
      var act = document.createElement("button");
      act.type = "button";
      act.className = "notify-action";
      act.textContent = opts.action.label;
      act.addEventListener("click", function () {
        handle.close();
        if (opts.action.onClick) opts.action.onClick();
      });
      box.appendChild(act);
    }
    if (kind === "bad") {
      var x = document.createElement("button");
      x.type = "button";
      x.className = "notify-close";
      x.setAttribute("aria-label", S.dismiss);
      x.innerHTML = icon("x");
      x.addEventListener("click", handle.close);
      box.appendChild(x);
    }
    host().appendChild(box);
    shown.push(handle);
    handle.sync();
    return handle;
  }

  // TL-12: "Put off · Undo", "Marked as seen · Undo": the change is already made; Undo puts it back.
  function undo(text, onUndo) {
    return toast(text, { kind: "info", ms: 8000, action: { label: S.undo, onClick: onUndo } });
  }

  document.addEventListener("visibilitychange", syncAll);
  window.addEventListener("focus", function () { focused = true; syncAll(); });
  window.addEventListener("blur", function () { focused = false; syncAll(); });

  function fallbackCopy(value) {
    var area = document.createElement("textarea");   // plain http (a phone on the LAN)
    area.value = value;
    area.setAttribute("readonly", "");
    area.style.cssText = "position:fixed;opacity:0";
    var before = document.activeElement;
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    area.remove();
    if (before && before.focus) { try { before.focus({ preventScroll: true }); } catch (e) { /* silent: focus is cosmetic */ } }
    return ok;
  }

  function copy(value) {
    value = String(value == null ? "" : value);
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(value).then(function () { return true; }, function () {
        return fallbackCopy(value);
      });
    }
    return Promise.resolve(fallbackCopy(value));
  }

  function copyAndTell(value) {
    return copy(value).then(function (ok) {
      toast(ok ? S.copied : S.failed, { kind: ok ? "ok" : "bad" });
      return ok;
    });
  }

  // Delegated Copy buttons: <button data-copy-text="..."> or data-copy-from="#id".
  document.addEventListener("click", function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest("[data-copy-text],[data-copy-from]") : null;
    if (!btn) return;
    var text = btn.getAttribute("data-copy-text");
    if (text == null) {
      var src = document.querySelector(btn.getAttribute("data-copy-from"));
      text = src ? src.textContent : "";
    }
    copyAndTell(text);
  });

  window.BatonNotify = { toast: toast, undo: undo, copy: copy, copyAndTell: copyAndTell, strings: S };
})();
