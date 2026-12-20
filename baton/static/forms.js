// A failed action stays in the app (TL-01, docs/live-updates.md, "Forms that stay").
//
//   <form method="post" action="/tasks/t1/cancel" data-async="Task cancelled."> ... </form>
//
// A POST form marked data-async is sent with fetch instead of leaving the page:
//   - refused (403, 409, 503, ...): the page stays as it was and a red toast says
//     why, with Reload; the buttons come back;
//   - no answer: a red toast says the action may still have happened, with Reload;
//     it is never sent again by itself;
//   - the answer is another page (Retry lands on the new task): it goes there, and
//     the toast follows it across the load;
//   - the answer is this same page: a hidden [data-async-result="ok|warn|bad"] in it
//     says what happened (Merge now). Otherwise the success text is the data-async
//     value, or "Done.". On success BatonLive refreshes the page's live parts, or
//     the page reloads when it has none.
// The form fires "baton:async-done" (detail.ok) when it is over, so page scripts
// can reset (the two-step buttons in task-live.js). Without scripts the form posts
// as before, and the server's error page (error.html) has Back and Reload.
//
// It also gives error.html's Back link the browser's own Back when there is one.
(function () {
  "use strict";
  var script = document.currentScript;
  var d = (script && script.dataset) || {};
  var S = {
    done: d.done || "Done.",
    failed: d.failed || "That did not work (error {code}).",
    unreached: d.unreached || "No answer: the action may still have happened. Reload to see.",
    reload: d.reload || "Reload",
  };
  var CARRY = "huo-toast";      // sessionStorage: a toast that waits for the next page
  var sending = [];             // forms whose post is on its way

  function toast(text, kind) {
    if (!window.BatonNotify) return;
    if (kind === "bad") {
      window.BatonNotify.toast(text, {kind: "bad", action: {label: S.reload, onClick: function () {
        location.reload();
      }}});
    } else {
      window.BatonNotify.toast(text, {kind: kind || "ok"});
    }
  }

  function carry(text, kind) {
    try {
      sessionStorage.setItem(CARRY, JSON.stringify({text: text, kind: kind, at: Date.now()}));
    } catch (e) { /* silent: private mode; the next page simply shows no toast */ }
  }

  // A toast carried over from the page that sent the form (at most 30 s old).
  try {
    var saved = sessionStorage.getItem(CARRY);
    if (saved) {
      sessionStorage.removeItem(CARRY);
      var note = JSON.parse(saved);
      if (note && note.text && Date.now() - note.at < 30000) toast(note.text, note.kind);
    }
  } catch (e) { /* silent: storage unreadable; nothing to show */ }

  function submitButtons(form) {
    return Array.prototype.filter.call(form.elements, function (el) {
      return (el.tagName === "BUTTON" && (el.type || "submit") === "submit") ||
        (el.tagName === "INPUT" && /^(submit|image)$/i.test(el.type));
    });
  }

  function hold(form) {
    sending.push(form);
    form.setAttribute("aria-busy", "true");
    var mine = [];
    submitButtons(form).forEach(function (b) {
      if (!b.disabled) {
        b.disabled = true;
        mine.push(b);
      }
    });
    return function release(ok) {
      sending = sending.filter(function (f) { return f !== form; });
      form.removeAttribute("aria-busy");
      mine.forEach(function (b) { b.disabled = false; });
      form.dispatchEvent(new CustomEvent("baton:async-done", {bubbles: true, detail: {ok: ok}}));
    };
  }

  // What a refusal says: FastAPI's {"detail": "..."} or error.html's message.
  function refusal(response) {
    var generic = S.failed.replace("{code}", String(response.status));
    var type = (response.headers.get("content-type") || "").toLowerCase();
    var read = type.indexOf("json") >= 0
      ? response.json().then(function (body) {
          return body && typeof body.detail === "string" && body.detail ? body.detail : generic;
        })
      : response.text().then(function (html) {
          var page = new DOMParser().parseFromString(html, "text/html");
          var el = page.querySelector("[data-error-message]");
          return (el && el.getAttribute("data-error-message")) || generic;
        });
    return read.catch(function () { return generic; });
  }

  function hasLiveParts() {
    return Boolean(document.querySelector("[data-live][id]"));
  }

  function landedHere(text, form, release) {
    var page = new DOMParser().parseFromString(text, "text/html");
    var result = page.querySelector("[data-async-result]");
    var kind = result ? result.getAttribute("data-async-result") : "ok";
    var message = (result && result.textContent.trim()) || form.getAttribute("data-async") || S.done;
    if (kind === "bad" || kind === "warn") {
      release(false);
      toast(message, "bad");
      return;
    }
    if (hasLiveParts() && window.BatonLive) {
      release(true);
      toast(message, "ok");
      window.BatonLive.refresh().then(function (ok) {
        if (!ok) location.reload();
      });
      return;
    }
    // No live parts (the task page): show the new state by loading it again.
    carry(message, "ok");
    location.reload();
  }

  function send(form, submitter) {
    var release = hold(form);
    var data = new FormData(form);
    if (submitter && submitter.name) data.append(submitter.name, submitter.value);
    var action = (submitter && submitter.getAttribute("formaction")) || form.getAttribute("action") || location.href;
    var url = new URL(action, location.href);
    var body = (form.enctype || "").toLowerCase() === "multipart/form-data" ? data : new URLSearchParams(data);
    fetch(url.href, {
      method: "POST", body: body, credentials: "same-origin",
      headers: {"Accept": "application/json", "X-Huo-Async": "1"},
    }).then(function (response) {
      if (!response.ok) {
        return refusal(response).then(function (message) {
          release(false);
          toast(message, "bad");
        });
      }
      var landed = new URL(response.url || url.href, location.href);
      if (landed.origin !== location.origin || landed.pathname !== location.pathname) {
        carry(form.getAttribute("data-async") || S.done, "ok");
        location.assign(landed.href);
        return;
      }
      return response.text().then(function (text) { landedHere(text, form, release); });
    }).catch(function (err) {
      console.warn("Form post failed:", err && err.message);
      release(false);
      toast(S.unreached, "bad");
    });
  }

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || form.tagName !== "FORM" || !form.hasAttribute("data-async")) return;
    // A page script kept it (the first tap of a two-step form), or a second tap.
    if (event.defaultPrevented) return;
    var method = ((event.submitter && event.submitter.getAttribute("formmethod")) || form.method || "get").toLowerCase();
    if (method !== "post" || !window.fetch || !window.FormData || !window.DOMParser) return;
    event.preventDefault();
    if (sending.indexOf(form) >= 0) return;
    send(form, event.submitter || null);
  });

  // error.html: Back is the browser's Back when this page came from one of Huo's.
  document.addEventListener("click", function (event) {
    var back = event.target && event.target.closest ? event.target.closest("a[data-history-back]") : null;
    if (!back || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var from;
    try { from = document.referrer ? new URL(document.referrer).origin : ""; } catch (e) { from = ""; }
    if (history.length > 1 && from === location.origin) {
      event.preventDefault();
      history.back();
    }
  });
})();
