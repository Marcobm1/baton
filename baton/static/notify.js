// One toast and one copy helper for every page (GN-146).
//
//   BatonNotify.toast(text, { kind: "ok" | "bad" | "info", action: { label, onClick }, ms })
//   BatonNotify.copy(text)            -> Promise<boolean>   (secure API first, then a fallback)
//   BatonNotify.copyAndTell(text)     -> Promise<boolean>   (copies, then toasts "Copied" or "Could not copy")
//
// Errors use role="alert" and stay until dismissed or 8 s; the rest use role="status".
// Any element with data-copy-text="..." (or data-copy-from="<selector>") is a Copy button
// that reports the outcome; the `notice` macro uses it for long errors.
(function () {
  var script = document.currentScript;
  var S = {
    copied: (script && script.dataset.copied) || "Copied",
    failed: (script && script.dataset.copyFailed) || "Could not copy",
    dismiss: (script && script.dataset.dismiss) || "Dismiss"
  };
  var current = null;

  function icon(name) { return window.HuoIcon ? window.HuoIcon.html(name) : ""; }

  function toast(text, opts) {
    opts = opts || {};
    var kind = opts.kind || "info";
    if (current) current.close();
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
    var timer = null;
    var handle = {
      close: function () {
        clearTimeout(timer);
        box.remove();
        if (current === handle) current = null;
      }
    };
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
    document.body.appendChild(box);
    current = handle;
    timer = setTimeout(handle.close, opts.ms || (kind === "bad" ? 8000 : 4500));
    return handle;
  }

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

  window.BatonNotify = { toast: toast, copy: copy, copyAndTell: copyAndTell, strings: S };
})();
