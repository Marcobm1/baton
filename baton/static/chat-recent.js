// HX-58: the last conversations he had open, from the keyboard. Alt and the key to the left of 1
// (º or `): held, each press goes to the next one; letting go of Alt opens it. Shift goes back.
(function () {
  "use strict";
  var root = document.querySelector("[data-chat-root]"), box = null, at = 0, list = [];
  if (!root) return;
  var T = {};
  try { T = JSON.parse(document.getElementById("keys-strings").textContent) || {}; } catch (_e) { T = {}; } // silent: English words
  function recent() {
    try { return JSON.parse(localStorage.getItem("huo-recent-chats") || "[]").filter(function (t) { return t && t.id && t.agent; }).slice(0, 9); }
    catch (_e) { return []; } // silent: no storage, nothing to switch to
  }
  function href(t) { return "/chat?agent=" + encodeURIComponent(t.agent) + "&thread=" + encodeURIComponent(t.id); }
  function draw() {
    Array.from(box.children).forEach(function (row, i) { row.setAttribute("aria-selected", String(i === at)); });
  }
  function start() {
    list = recent();
    if (list.length < 2) return false;
    var now = new URLSearchParams(location.search).get("thread");
    at = list[0].id === now ? 0 : -1;
    box = document.createElement("div");
    box.className = "recent-chats";
    box.setAttribute("popover", "manual");
    box.setAttribute("role", "listbox");
    box.setAttribute("aria-label", T.recent || "Recent conversations");
    list.forEach(function (t, i) {
      var row = document.createElement("button"), name = document.createElement("span"), where = document.createElement("small");
      row.type = "button";
      row.setAttribute("role", "option");
      name.textContent = t.title || "…";
      where.textContent = t.where || "";
      row.append(name, where);
      row.addEventListener("click", function () { at = i; end(true); });
      box.appendChild(row);
    });
    document.body.appendChild(box);
    box.showPopover();
    return true;
  }
  function end(go) {
    if (!box) return;
    var t = list[at];
    box.remove();
    box = null;
    if (!go || !t || t.id === new URLSearchParams(location.search).get("thread")) return;
    // The same agent's chats open without loading the page: the list's own link does it.
    var link = document.querySelector('.thread-item[data-thread-id="' + CSS.escape(t.id) + '"]:not([hidden]) .thread-link');
    if (link) link.click(); else location.href = href(t);
  }
  document.addEventListener("keydown", function (ev) {
    // Shift goes the other way, so it is left out when the press is compared.
    if (window.HuoKey.is(ev, "recent") || ev.shiftKey && window.HuoKey.is({ code: ev.code, key: ev.key, altKey: ev.altKey, ctrlKey: ev.ctrlKey, metaKey: ev.metaKey }, "recent")) {
      ev.preventDefault();
      if (!box && !start()) return;
      at = (at + (ev.shiftKey ? list.length - 1 : 1)) % list.length;
      draw();
    } else if (box && ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(false); }
  }, true);
  document.addEventListener("keyup", function (ev) { if (/^(Alt|Control|Meta)$/.test(ev.key) && box) { ev.preventDefault(); end(true); } });
  window.addEventListener("blur", function () { end(false); });

  // The width of the list, dragged or with the arrows. It holds on this device.
  var shell = document.querySelector("[data-chat-shell]"), grip = document.querySelector("[data-side-grip]"), KEY = "huo-side-width";
  if (!shell || !grip) return;
  function width(px) {
    px = Math.round(Math.max(220, Math.min(px, 460)));
    shell.style.setProperty("--side-width", px + "px");
    grip.setAttribute("aria-valuenow", px);
    return px;
  }
  var now = 0;
  try { now = Number(localStorage.getItem(KEY)) || 0; } catch (_e) { now = 0; } // silent: the usual width
  if (now) now = width(now); else grip.setAttribute("aria-valuenow", Math.round(real()));
  function keep() { try { localStorage.setItem(KEY, now); } catch (_e) { /* silent: this page only */ } }
  function real() { return grip.parentElement.getBoundingClientRect().width; }
  grip.addEventListener("pointerdown", function (ev) {
    ev.preventDefault();
    grip.setPointerCapture(ev.pointerId);
    var from = ev.clientX, was = real(), move = function (e) { now = width(was + e.clientX - from); };
    shell.classList.add("wb-dragging");
    grip.addEventListener("pointermove", move);
    grip.addEventListener("lostpointercapture", function () { grip.removeEventListener("pointermove", move); shell.classList.remove("wb-dragging"); if (now) keep(); }, { once: true });
  });
  grip.addEventListener("dblclick", function () { now = 0; shell.style.removeProperty("--side-width"); grip.setAttribute("aria-valuenow", Math.round(real())); try { localStorage.removeItem(KEY); } catch (_e) { /* silent */ } });
  grip.addEventListener("keydown", function (ev) {
    var by = { ArrowLeft: -16, ArrowRight: 16 }[ev.key];
    if (by) { ev.preventDefault(); now = width(real() + by); keep(); }
  });
})();
