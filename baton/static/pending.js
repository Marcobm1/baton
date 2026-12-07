// A tap says it was heard (GN-151, docs/live-updates.md).
//
// Following a link or sending a form shows a 2 px bar at the top of the page
// until the next page arrives. A form that sends the page away (not one a page
// script handles with fetch) has its submit buttons disabled while it waits,
// so a second tap cannot post twice. After 8 s a toast says "Still waiting for
// Huo… Retry":
//   - a link or a GET form: Retry asks for the page again;
//   - a POST: Retry stops waiting and gives the buttons back. It never sends
//     again by itself, because the first post may still have arrived.
//
// Skipped: new tabs and windows, modifier keys, downloads, links within the
// page, other sites, and anything marked data-no-pending. Back from the
// browser's cache (pageshow persisted) clears it all.
(function () {
  "use strict";
  var script = document.currentScript;
  var S = {
    waiting: (script && script.dataset.waiting) || "Still waiting for Huo…",
    retry: (script && script.dataset.retry) || "Retry",
    stopped: (script && script.dataset.stopped) || "Stopped waiting.",
  };
  var SLOW_MS = 8000;
  var bar = null;
  var slowTimer = 0;
  var toast = null;
  var disabled = [];      // buttons this script disabled
  var posting = null;     // the form whose post is on its way

  function startBar() {
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "nav-progress";
      bar.setAttribute("aria-hidden", "true");
      bar.setAttribute("data-nav-progress", "");
      document.body.appendChild(bar);
    }
    bar.classList.remove("is-on");
    void bar.offsetWidth;   // restart the animation on a second tap
    bar.classList.add("is-on");
  }

  function reset() {
    clearTimeout(slowTimer);
    if (bar) bar.classList.remove("is-on");
    if (toast) toast.close();
    toast = null;
    disabled.forEach(function (b) { b.disabled = false; });
    disabled = [];
    if (posting) posting.removeAttribute("aria-busy");
    posting = null;
  }

  function start(retry) {
    reset();
    startBar();
    slowTimer = setTimeout(function () {
      if (!window.BatonNotify) return;
      toast = window.BatonNotify.toast(S.waiting, {
        kind: "info", ms: 120000, action: {label: S.retry, onClick: retry},
      });
    }, SLOW_MS);
  }

  function skipped(el) {
    return Boolean(el.closest && el.closest("[data-no-pending]"));
  }

  // ------------------------------------------------------------------- links
  function followsAway(a, event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return false;
    if (a.hasAttribute("download") || skipped(a)) return false;
    var target = a.getAttribute("target");
    if (target && target !== "_self") return false;
    var url;
    try { url = new URL(a.href, location.href); } catch (e) { return false; }
    if (url.origin !== location.origin || !/^https?:$/.test(url.protocol)) return false;
    // Only the #part changes: the page stays.
    if (url.hash && url.pathname === location.pathname && url.search === location.search) return false;
    return true;
  }

  document.addEventListener("click", function (event) {
    var a = event.target && event.target.closest ? event.target.closest("a[href]") : null;
    if (!a || !followsAway(a, event)) return;
    // Page scripts may still cancel the click; look once they have run.
    setTimeout(function () {
      if (event.defaultPrevented) return;
      var href = a.href;
      start(function () { location.assign(href); });
    }, 0);
  });

  // ------------------------------------------------------------------- forms
  function submitButtons(form) {
    return Array.prototype.filter.call(form.elements, function (el) {
      return (el.tagName === "BUTTON" && (el.type || "submit") === "submit") ||
        (el.tagName === "INPUT" && /^(submit|image)$/i.test(el.type));
    });
  }

  // A second submit while the first post is on its way is a double tap.
  document.addEventListener("submit", function (event) {
    if (posting && event.target === posting) event.preventDefault();
  }, true);

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.tagName !== "FORM" || skipped(form)) return;
    var target = form.getAttribute("target");
    if (target && target !== "_self") return;
    var method = (event.submitter && event.submitter.getAttribute("formmethod")) || form.method || "get";
    method = method.toLowerCase();
    if (method === "dialog") return;
    var submitter = event.submitter || null;
    // After the event: the submitter's name and value are already in the post,
    // and a page script that took the form over (fetch) has called preventDefault.
    setTimeout(function () {
      if (event.defaultPrevented) return;
      var retry = method === "post"
        ? function () {
            window.stop();     // the post may already be on the PC: never send it again here
            reset();
            if (submitter && submitter.focus) submitter.focus();
            if (window.BatonNotify) window.BatonNotify.toast(S.stopped, {kind: "info", ms: 8000});
          }
        : function () {
            reset();
            if (form.requestSubmit) form.requestSubmit(submitter || undefined);
            else form.submit();
          };
      start(retry);
      posting = form;
      form.setAttribute("aria-busy", "true");
      submitButtons(form).forEach(function (b) {
        if (!b.disabled) {
          b.disabled = true;
          disabled.push(b);
        }
      });
    }, 0);
  });

  // Back from the browser's page cache: the page is live again.
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) reset();
  });
})();
