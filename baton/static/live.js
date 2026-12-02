// Updates the parts of a page marked data-live in place instead of reloading
// the whole page (GN-81, docs/live-updates.md).
//
//   <div id="tasks-live" data-live="10"> ... </div>   refreshed every 10 seconds
//   {{ m.live_status() }}                              "Updated 2 min ago · Retry"
//
// Every few seconds the script fetches the same page again (or data-live-src),
// finds the element with the same id in the answer and swaps its contents, so
// nothing outside it (listeners, scroll, the form being typed) is touched. It
// waits while the person types, has changed a field, selects text or a page
// script holds it (BatonLive.hold), and it drops answers that arrive late.
// After a swap it fires "baton:live" on document so page scripts can rebind.
(function () {
  "use strict";
  var regions = Array.prototype.slice.call(document.querySelectorAll("[data-live][id]"));
  var holds = [];
  var api = {
    // fn() returns true while the page must not change (a drag, a pending save).
    hold: function (fn) { holds.push(fn); },
    // Update now, even if held; resolves true when the page shows the server's state.
    refresh: function () { location.reload(); return Promise.resolve(true); },
  };
  window.BatonLive = api;
  if (!regions.length || !window.fetch || !window.DOMParser) return;

  var status = document.querySelector("[data-live-status]");
  var baseline = new Map(regions.map(function (r) { return [r, r.innerHTML]; }));
  var seq = 0;              // number of the newest request; older answers are dropped
  var inflight = null;      // AbortController of the request in flight
  var lastOk = Date.now();  // the page was rendered by the server just now
  var lastTry = Date.now();
  var failed = false;
  var paused = false;
  var timer = 0;
  var TIMEOUT = 15000;
  var BUSY_RETRY = 2000;    // look again soon after the person stops

  function every() {
    var seconds = regions.map(function (r) { return parseInt(r.getAttribute("data-live"), 10) || 30; });
    return Math.max(5, Math.min.apply(null, seconds)) * 1000;
  }

  function source() {
    return regions[0].getAttribute("data-live-src") || location.href;
  }

  // ------------------------------------------------------------- when to wait
  function typing(el) {
    if (!el || el === document.body) return false;
    if (el.isContentEditable || el.tagName === "TEXTAREA" || el.tagName === "SELECT") return true;
    return el.tagName === "INPUT" &&
      !/^(checkbox|radio|button|submit|reset|image|file|range|color|hidden)$/i.test(el.type);
  }

  function changed(field) {
    if (field.type === "checkbox" || field.type === "radio") return field.checked !== field.defaultChecked;
    if (field.tagName === "SELECT") {
      var first = -1;
      for (var i = 0; i < field.options.length; i++) {
        var o = field.options[i];
        if (field.multiple && o.selected !== o.defaultSelected) return true;
        if (o.defaultSelected && first < 0) first = i;
      }
      return !field.multiple && field.selectedIndex !== Math.max(first, 0);
    }
    if (field.type === "hidden" || field.type === "file") return false;
    return field.value !== field.defaultValue;
  }

  function selecting() {
    var s = window.getSelection ? window.getSelection() : null;
    if (!s || s.isCollapsed || !s.rangeCount) return false;
    var node = s.getRangeAt(0).commonAncestorContainer;
    return regions.some(function (r) { return r.contains(node) || node.contains(r); });
  }

  function busy() {
    if (typing(document.activeElement) || selecting()) return true;
    var edited = regions.some(function (r) {
      return Array.prototype.some.call(r.querySelectorAll("input, textarea, select"), changed);
    });
    return edited || holds.some(function (fn) {
      try { return Boolean(fn()); } catch (err) { console.error("Live hold failed", err); return false; }
    });
  }

  // ------------------------------------------------------------------ swapping
  function focusables(root) {
    return Array.prototype.slice.call(root.querySelectorAll(
      "a[href], button, input, select, textarea, summary, [tabindex]"));
  }

  function swap(region, fresh, force) {
    var html = fresh.innerHTML;
    ["data-live", "data-live-src"].forEach(function (name) {
      if (fresh.hasAttribute(name)) region.setAttribute(name, fresh.getAttribute(name));
    });
    if (!force && html === baseline.get(region)) return;  // nothing changed on the server
    baseline.set(region, html);
    // Keep what the person opened or focused, when the same element is still there.
    var open = Array.prototype.map.call(region.querySelectorAll("details"), function (d) { return d.open; });
    var before = focusables(region);
    var focused = before.indexOf(document.activeElement);
    var tag = focused >= 0 ? before[focused].tagName : "";
    region.innerHTML = html;
    var details = region.querySelectorAll("details");
    if (details.length === open.length) open.forEach(function (o, i) { details[i].open = o; });
    if (focused >= 0) {
      var again = focusables(region)[focused];
      if (again && again.tagName === tag) again.focus({preventScroll: true});
    }
    document.dispatchEvent(new CustomEvent("baton:live", {detail: {region: region}}));
  }

  function refresh(force) {
    var mine = ++seq;
    if (inflight) inflight.abort();  // its answer would be older than this one
    var controller = window.AbortController ? new AbortController() : null;
    inflight = controller;
    clearTimeout(timer);
    lastTry = Date.now();
    var stop = setTimeout(function () { if (controller) controller.abort(); }, TIMEOUT);
    var url = new URL(source(), location.href);
    var next = every();
    return fetch(url.href, {credentials: "same-origin", cache: "no-store",
                            signal: controller ? controller.signal : undefined})
      .then(function (response) {
        // A redirect elsewhere (the sign-in page) is not this page.
        if (!response.ok || new URL(response.url).pathname !== url.pathname) {
          throw new Error("HTTP " + response.status);
        }
        return response.text();
      })
      .then(function (text) {
        if (mine !== seq) return false;  // a newer request was sent meanwhile
        if (!force && busy()) {          // the person started typing meanwhile
          paused = true;
          next = BUSY_RETRY;
          return false;
        }
        var doc = new DOMParser().parseFromString(text, "text/html");
        var fresh = regions.map(function (r) { return doc.getElementById(r.id); });
        if (fresh.some(function (f) { return !f; })) throw new Error("live part missing");
        fresh.forEach(function (f, i) { swap(regions[i], f, force); });
        lastOk = Date.now();
        failed = paused = false;
        next = every();
        return true;
      })
      .catch(function (err) {
        if (mine !== seq) return false;
        console.warn("Live update failed:", err && (err.name === "AbortError" ? "timeout" : err.message));
        failed = true;
        return false;
      })
      .then(function (ok) {
        clearTimeout(stop);
        if (mine === seq) {
          inflight = null;
          render();
          schedule(next);
        }
        return ok;
      });
  }

  function tick() {
    if (document.hidden) return;  // visibilitychange starts it again
    if (busy()) {
      paused = true;
      render();
      schedule(BUSY_RETRY);
      return;
    }
    refresh(false);
  }

  function schedule(ms) {
    clearTimeout(timer);
    timer = setTimeout(tick, ms);
  }

  // ------------------------------------------------------- "Updated 2 min ago"
  var rtf = window.Intl && Intl.RelativeTimeFormat
    ? new Intl.RelativeTimeFormat(document.documentElement.lang || undefined, {numeric: "auto", style: "short"})
    : null;

  function ago(time) {
    var s = Math.max(0, Math.round((Date.now() - time) / 1000));
    if (!rtf) return new Date(time).toLocaleTimeString();
    if (s < 45) return rtf.format(0, "second");
    if (s < 3600) return rtf.format(-Math.max(1, Math.round(s / 60)), "minute");
    if (s < 86400) return rtf.format(-Math.round(s / 3600), "hour");
    return rtf.format(-Math.round(s / 86400), "day");
  }

  function render() {
    if (!status) return;
    var d = status.dataset;
    var updated = d.updated.replace("%s", ago(lastOk));
    // After a failure, say how old the data is once that matters ("Updated 3 min ago").
    var old = Date.now() - lastOk >= 45000;
    var text = failed ? d.failed + (old ? " · " + updated : "") : paused ? d.paused : updated;
    var label = status.querySelector("[data-live-text]");
    if (label.textContent !== text) label.textContent = text;
    status.classList.toggle("is-failed", failed);
    status.hidden = false;
  }

  if (status) {
    status.querySelector("[data-live-retry]").addEventListener("click", function () {
      if (busy()) {
        paused = true;
        render();
        return;
      }
      refresh(false);
    });
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { clearTimeout(timer); return; }
    render();
    if (Date.now() - lastTry >= every()) tick();
    else schedule(every() - (Date.now() - lastTry));
  });
  window.addEventListener("pageshow", function (event) { if (event.persisted) tick(); });
  window.addEventListener("online", tick);
  setInterval(function () { if (!document.hidden) render(); }, 15000);

  api.refresh = function () { return refresh(true); };
  render();
  schedule(every());
})();
