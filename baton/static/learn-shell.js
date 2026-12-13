// Learn's own shell (LE-12, docs/learn-redesign.md): the "Aa" panel and study time.
//
// "Aa" opens a small panel with the mode: Auto, Paper, Night. Its three buttons carry
// data-theme-choice, so theme.js keeps the choice (localStorage "baton-theme": light is
// Paper, dark is Night) and marks the pressed one; base.html applies it before the first
// paint. Here the panel only opens and closes: Escape, a tap outside and Android Back
// (BatonBack) close it and give the focus back to "Aa".
//
// LE-14: the panel also has the three reading sizes (data-reading-size s, m, l). The
// choice is kept in localStorage "baton-learn-size" (nothing kept for m, the default)
// and set on <html> as data-reading-size; base.html applies it before the first paint
// and learn.css turns it into the size of the reading text. A size keeps the panel
// open, so he sees the text change; a mode or focus mode closes it.
//
// Study time (learn_time.py). On a study page (a part, the reading check, the exercises,
// the quiz, the review: [data-learn-study]) a second counts while the page is visible
// and he did something on it in the last IDLE seconds, up to CAP per page view. The page
// sends its view's total (not an increment) every FLUSH seconds while it counts, and when
// it is hidden or left, with fetch keepalive so the last report survives the navigation.
// The server keeps the highest total per view, so a repeat changes nothing.
//
// LE-15: short notices ("Notes saved", "“term” added to review"). LearnNotice.show(text)
// writes into the one polite live region the shell has from the start
// ([data-learn-notice], role="status"): a screen reader reads it when it is free, the
// focus never moves, and the notice goes away by itself after NOTICE_MS. Failures are not
// notices: they stay next to what failed until he acts (learn.js).
(function () {
  "use strict";

  // --- short notices ----------------------------------------------------------------
  var NOTICE_MS = 3500;
  var noticeBox = document.querySelector("[data-learn-notice]");
  var noticeTimer = null, noticeFrame = null;
  window.LearnNotice = {
    show: function (text) {
      if (!noticeBox || !text) return;
      clearTimeout(noticeTimer);
      clearTimeout(noticeFrame);
      // Emptied first and filled a moment later, so the same words twice are read twice.
      noticeBox.textContent = "";
      noticeBox.classList.remove("is-shown");
      noticeFrame = setTimeout(function () {
        noticeBox.textContent = text;
        noticeBox.classList.add("is-shown");
        noticeTimer = setTimeout(function () {
          noticeBox.classList.remove("is-shown");
          noticeBox.textContent = "";
        }, NOTICE_MS);
      }, 60);
    }
  };

  // --- the "Aa" panel -------------------------------------------------------------
  var aa = document.querySelector("[data-learn-aa]");
  if (aa) {
    var button = aa.querySelector(".learn-aa-button");
    var panel = aa.querySelector(".learn-aa-panel");
    var back = window.BatonBack ? window.BatonBack.follow(function () { close(false); }) : function () {};
    function open() {
      panel.hidden = false;
      button.setAttribute("aria-expanded", "true");
      back(true);
      var pressed = panel.querySelector('[aria-pressed="true"]') || panel.querySelector("button");
      if (pressed) pressed.focus();
    }
    function close(returnFocus) {
      if (panel.hidden) return;
      panel.hidden = true;
      button.setAttribute("aria-expanded", "false");
      back(false);
      if (returnFocus) button.focus();
    }
    button.addEventListener("click", function () { if (panel.hidden) open(); else close(true); });
    panel.addEventListener("click", function (ev) {
      if (ev.target.closest("[data-theme-choice]")) close(true);
      else if (ev.target.closest("[data-learn-focus]")) close(false);     // learn.js moves the focus
    });

    var sizes = Array.prototype.slice.call(panel.querySelectorAll("[data-reading-size]"));
    var root = document.documentElement;
    function markSize() {
      var now = root.dataset.readingSize || "m";
      sizes.forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-reading-size") === now ? "true" : "false"); });
    }
    sizes.forEach(function (b) {
      b.addEventListener("click", function () {
        var size = b.getAttribute("data-reading-size");
        if (size === "m") delete root.dataset.readingSize;
        else root.dataset.readingSize = size;
        try {
          if (size === "m") localStorage.removeItem("baton-learn-size");
          else localStorage.setItem("baton-learn-size", size);
        } catch (err) {
          console.warn("Learn: reading size not kept", err && err.name);
        }
        markSize();
      });
    });
    markSize();
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !panel.hidden) { ev.preventDefault(); close(true); }
    });
    document.addEventListener("pointerdown", function (ev) {
      if (!panel.hidden && !aa.contains(ev.target)) close(false);
    });
  }

  // --- study time -------------------------------------------------------------------
  var study = document.querySelector("[data-learn-study]");
  if (!study) return;
  var IDLE = 120, CAP = 90 * 60, FLUSH = 60;           // seconds; the same as learn_time.py
  var url = study.getAttribute("data-learn-study");
  var meta = document.querySelector('meta[name="huo-csrf"]');
  var csrf = meta ? meta.getAttribute("content") : "";
  var view = "";
  try {
    var bytes = new Uint8Array(12);
    window.crypto.getRandomValues(bytes);
    view = Array.prototype.map.call(bytes, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
  } catch (err) {
    view = String(Date.now()) + "-" + String(Math.random()).slice(2, 12);
  }
  var seconds = 0, sent = 0, lastInput = Date.now(), lastTick = Date.now(), sinceFlush = 0;

  function active() { lastInput = Date.now(); }
  ["scroll", "keydown", "pointerdown", "pointermove", "wheel", "touchstart", "input"].forEach(function (name) {
    window.addEventListener(name, active, { passive: true, capture: true });
  });

  function send() {
    if (seconds <= sent) return;
    var total = seconds;
    sent = total;
    try {
      fetch(url, {
        method: "POST", keepalive: true, credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf },
        body: JSON.stringify({ view: view, seconds: total })
      }).catch(function (err) {
        sent = 0;                           // the next report sends the whole total again
        console.warn("Learn: study time not saved", err && err.name);
      });
    } catch (err) {
      console.warn("Learn: study time not saved", err && err.name);
    }
  }

  // A tick every second; a throttled background timer adds at most one second at a time.
  setInterval(function () {
    var now = Date.now();
    var step = Math.min(Math.round((now - lastTick) / 1000), 1);
    lastTick = now;
    if (step < 1 || document.visibilityState !== "visible" || seconds >= CAP) return;
    if (now - lastInput > IDLE * 1000) return;
    seconds = Math.min(seconds + step, CAP);
    sinceFlush += step;
    if (sinceFlush >= FLUSH) { sinceFlush = 0; send(); }
  }, 1000);

  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") send();
    else { active(); lastTick = Date.now(); }
  });
  window.addEventListener("pagehide", send);
})();
