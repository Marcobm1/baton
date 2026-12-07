// Updates the parts of a page marked data-live in place instead of reloading
// the whole page (GN-81), and drives the sidebar / phone top-bar connection
// indicator across fetches, EventSource streams and visibility changes (GN-82,
// docs/live-updates.md).
//
//   <div id="tasks-live" data-live="10"> ... </div>   refreshed every 10 seconds
//   {{ m.live_status() }}                              "Updated 2 min ago · Retry"
//   {{ conn_status('sidebar' | 'mobile') }}            green / amber / red dot
//
// Every few seconds on data-live pages the script fetches the same page again
// (or data-live-src), finds the element with the same id in the answer and
// swaps its contents, so nothing outside it (listeners, scroll, the form being
// typed) is touched. It waits while the person types, has changed a field,
// selects text or a page script holds it (BatonLive.hold), and it drops answers
// that arrive late. After a swap it fires "baton:live" on document so page
// scripts can rebind.
//
// GN-150: it also keeps still under the thumb. No swap lands while a finger is
// on the screen or within a second of a scroll; after a swap the first visible
// row (data-live-key) stays where it was on screen; and rows whose text changed,
// or that are new, get a short tint (.live-changed, 1.6 s). Parts of a row that
// change by themselves ("3 min ago") are left out of that comparison with
// <time> or data-live-ignore.
(function () {
  "use strict";
  var regions = Array.prototype.slice.call(document.querySelectorAll("[data-live][id]"));
  var connEls = Array.prototype.slice.call(document.querySelectorAll("[data-conn-status]"));
  var holds = [];
  var api = {
    // fn() returns true while the page must not change (a drag, a pending save).
    hold: function (fn) { holds.push(fn); },
    // Update now, even if held; resolves true when the page shows the server's state.
    refresh: function () { location.reload(); return Promise.resolve(true); },
    // Retry the connection (live refresh on data-live pages, /healthz elsewhere).
    retry: function () { return Promise.resolve(true); },
    // Current connection state: "connected", "reconnecting" or "error".
    connectionState: function () { return "connected"; },
  };
  window.BatonLive = api;
  if (!window.fetch) return;

  var rawFetch = window.fetch.bind(window);
  var hasLive = regions.length > 0 && Boolean(window.DOMParser);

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

  function isSameOrigin(input) {
    try {
      var raw = typeof input === "string"
        ? input
        : (input && typeof input.url === "string" ? input.url : String(input));
      return new URL(raw, location.href).origin === location.origin;
    } catch (e) {
      return false;
    }
  }

  // ------------------------------------------------ connection indicator (GN-82)
  var lastData = Date.now();     // page HTML was just rendered by Huo
  var lastContact = Date.now();  // last time Huo answered (including /healthz)
  var failures = 0;
  var failedStreams = new Set();
  var closedStreamError = false;
  var liveFailed = false;
  var retrying = false;
  var unloading = false;
  var offline = navigator.onLine === false;
  var wasHidden = false;
  var probeSeq = 0;
  var probeInflight = null;
  var probeTimer = 0;
  var PROBE_TIMEOUT = 8000;
  var PROBE_IDLE_MS = 30000;
  var PROBE_RETRY_MS = 10000;
  var liveRetryHandler = null;
  var onConnFailure = null;
  var renderLive = function () {};

  function connState() {
    if (offline) return "error";
    if (retrying && (failures > 0 || failedStreams.size > 0 || closedStreamError)) return "reconnecting";
    if (failures >= 2 || closedStreamError) return "error";
    if (failures >= 1 || failedStreams.size > 0) return "reconnecting";
    return "connected";
  }

  function renderConn() {
    if (!connEls.length) return;
    var state = connState();
    var degraded = state !== "connected";
    var age = ago(lastData);
    connEls.forEach(function (el) {
      var d = el.dataset;
      var label = state === "error" ? d.lost : state === "reconnecting" ? d.reconnecting : d.connected;
      var detail = d.lastData.replace("%s", age);
      if (d.state !== state) d.state = state;
      var textEl = el.querySelector("[data-conn-text]");
      if (textEl && textEl.textContent !== label) textEl.textContent = label;
      var detailEl = el.querySelector("[data-conn-detail]");
      if (detailEl) {
        detailEl.hidden = !degraded;
        if (degraded && detailEl.textContent !== detail) detailEl.textContent = detail;
      }
      var indicator = el.querySelector(".conn-indicator");
      var tip = label + " · " + detail;
      if (indicator && indicator.title !== tip) indicator.title = tip;
      var retryBtn = el.querySelector("[data-conn-retry]");
      if (retryBtn) retryBtn.hidden = !degraded;
      el.hidden = false;
    });
  }

  function recordSuccess(gotData, fromLive) {
    lastContact = Date.now();
    if (gotData) lastData = lastContact;
    if (fromLive) liveFailed = false;
    if (!liveFailed || fromLive) {
      failures = 0;
      closedStreamError = false;
      if (typeof window.EventSource === "function") {
        failedStreams.forEach(function (es) {
          if (es.readyState === window.EventSource.OPEN) failedStreams.delete(es);
        });
      }
    }
    retrying = false;
    renderConn();
    scheduleProbe();
  }

  function recordFailure(fromLive) {
    if (unloading) return;
    if (fromLive) liveFailed = true;
    failures += 1;
    retrying = false;
    renderConn();
    scheduleProbe();
    if (!fromLive && onConnFailure) onConnFailure();
  }

  function scheduleProbe() {
    clearTimeout(probeTimer);
    if (hasLive || document.hidden || offline || unloading) return;
    var degraded = failures > 0 || failedStreams.size > 0 || closedStreamError;
    var wait = degraded ? PROBE_RETRY_MS : Math.max(5000, PROBE_IDLE_MS - (Date.now() - lastContact));
    probeTimer = setTimeout(function () { probeHealth(false); }, wait);
  }

  function probeHealth(showRetrying) {
    if (unloading) return Promise.resolve(false);
    if (offline) {
      retrying = false;
      renderConn();
      return Promise.resolve(false);
    }
    var mine = ++probeSeq;
    if (probeInflight) probeInflight.abort();
    var controller = window.AbortController ? new AbortController() : null;
    probeInflight = controller;
    clearTimeout(probeTimer);
    if (showRetrying && (failures > 0 || failedStreams.size > 0 || closedStreamError)) {
      retrying = true;
      renderConn();
    }
    var stop = setTimeout(function () { if (controller) controller.abort(); }, PROBE_TIMEOUT);
    return rawFetch("/healthz", {
      credentials: "same-origin",
      cache: "no-store",
      signal: controller ? controller.signal : undefined,
    })
      .then(function (response) {
        if (!response.ok || new URL(response.url, location.href).pathname !== "/healthz") {
          throw new Error("HTTP " + response.status);
        }
        if (mine !== probeSeq) return false;
        recordSuccess(false, false);
        return true;
      })
      .catch(function () {
        if (mine !== probeSeq || unloading) return false;
        recordFailure(false);
        return false;
      })
      .then(function (ok) {
        clearTimeout(stop);
        if (mine === probeSeq) {
          probeInflight = null;
          retrying = false;
          renderConn();
          scheduleProbe();
        }
        return ok;
      });
  }

  function retryNow(showRetrying) {
    if (liveRetryHandler) return liveRetryHandler(showRetrying);
    return probeHealth(showRetrying);
  }

  // Observe same-origin fetches from page scripts (models, machines, chat, queue...).
  window.fetch = function (input, init) {
    var req = rawFetch(input, init);
    if (!isSameOrigin(input)) return req;
    req.then(function (response) {
      if (unloading) return;
      if (response.status >= 500) recordFailure(false);
      else recordSuccess(true, false);
    }, function (err) {
      if (unloading || (err && err.name === "AbortError")) return;
      recordFailure(false);
    });
    return req;
  };

  // Observe same-origin EventSource streams (task logs, agents chat, town hall, map...).
  if (typeof window.EventSource === "function") {
    var OrigEventSource = window.EventSource;
    function TrackedEventSource(url, init) {
      var es = init !== undefined ? new OrigEventSource(url, init) : new OrigEventSource(url);
      if (isSameOrigin(url)) {
        var closedByCaller = false;
        var streamErrors = 0;
        var origClose = es.close.bind(es);
        es.close = function () {
          closedByCaller = true;
          failedStreams.delete(es);
          renderConn();
          return origClose();
        };
        es.addEventListener("open", function () {
          if (closedByCaller || unloading) return;
          streamErrors = 0;
          failedStreams.delete(es);
          closedStreamError = false;
          recordSuccess(true, false);
        });
        es.addEventListener("message", function () {
          if (closedByCaller || unloading) return;
          lastData = lastContact = Date.now();
        });
        es.addEventListener("error", function () {
          if (closedByCaller || unloading) return;
          streamErrors += 1;
          if (es.readyState === OrigEventSource.CLOSED) {
            failedStreams.delete(es);
            closedStreamError = true;
            failures = Math.max(failures, 2);
          } else {
            failedStreams.add(es);
            failures = Math.max(failures, streamErrors >= 2 ? 2 : 1);
          }
          retrying = false;
          renderConn();
          scheduleProbe();
        });
      }
      return es;
    }
    TrackedEventSource.CONNECTING = OrigEventSource.CONNECTING;
    TrackedEventSource.OPEN = OrigEventSource.OPEN;
    TrackedEventSource.CLOSED = OrigEventSource.CLOSED;
    TrackedEventSource.prototype = OrigEventSource.prototype;
    window.EventSource = TrackedEventSource;
  }

  connEls.forEach(function (el) {
    var retryBtn = el.querySelector("[data-conn-retry]");
    if (retryBtn) {
      retryBtn.addEventListener("click", function (ev) {
        ev.stopPropagation();
        retryNow(true);
      });
    }
    el.addEventListener("click", function () {
      if (connState() !== "connected") retryNow(true);
    });
  });

  window.addEventListener("beforeunload", function () {
    unloading = true;
    clearTimeout(probeTimer);
  });
  window.addEventListener("pagehide", function () {
    unloading = true;
    clearTimeout(probeTimer);
  });
  window.addEventListener("offline", function () {
    offline = true;
    clearTimeout(probeTimer);
    renderConn();
  });
  window.addEventListener("online", function () {
    offline = false;
    retryNow(true);
  });

  api.retry = function () { return retryNow(true); };
  api.connectionState = connState;

  if (!hasLive) {
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        wasHidden = true;
        clearTimeout(probeTimer);
        return;
      }
      renderConn();
      wasHidden = false;
      if (!offline) probeHealth(true);
    });
    window.addEventListener("pageshow", function (event) {
      unloading = false;
      offline = navigator.onLine === false;
      if (event.persisted) probeHealth(true);
      else scheduleProbe();
    });
    setInterval(function () { if (!document.hidden) renderConn(); }, 15000);
    renderConn();
    scheduleProbe();
    return;
  }

  // ------------------------------------------------ in-place live updates (GN-81)
  var status = document.querySelector("[data-live-status]");
  var baseline = new Map(regions.map(function (r) { return [r, r.innerHTML]; }));
  var sigs = null;          // GN-150: row signatures as the server last sent them (filled below)
  var seq = 0;              // number of the newest request; older answers are dropped
  var inflight = null;      // AbortController of the request in flight
  var lastOk = lastData;    // the page was rendered by the server just now
  var lastTry = Date.now();
  var failed = false;
  var paused = false;
  var timer = 0;
  var TIMEOUT = 15000;
  var BUSY_RETRY = 2000;    // look again soon after the person stops
  var STILL_AFTER = 1000;   // GN-150: wait this long after the last scroll
  var TINT_MS = 1600;       // GN-150: how long a changed row stays tinted
  var FAILED_RETRY = 10000; // retry sooner after a drop so recovery shows up quickly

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

  // GN-150: a finger on the screen or a scroll in the last second. Not a reason
  // to say "Paused": the swap just waits a moment, the status line stays calm.
  var touching = 0;
  var lastScroll = 0;
  function onTouches(event) { touching = event.touches ? event.touches.length : 0; }
  ["touchstart", "touchend", "touchcancel"].forEach(function (name) {
    document.addEventListener(name, onTouches, {capture: true, passive: true});
  });
  document.addEventListener("scroll", function () { lastScroll = Date.now(); },
                            {capture: true, passive: true});

  function stillIn() {
    if (touching > 0) return STILL_AFTER;
    return Math.max(0, lastScroll + STILL_AFTER - Date.now());
  }

  // Resolves once the person has let go and stopped scrolling.
  function untilStill() {
    return new Promise(function (resolve) {
      (function look() {
        var wait = stillIn();
        if (!wait) resolve();
        else setTimeout(look, Math.max(100, Math.min(wait, 250)));
      })();
    });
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

  // ------------------------------------------------- GN-150: rows by their key
  function keyed(root) {
    return Array.prototype.slice.call(root.querySelectorAll("[data-live-key]"));
  }

  // What a row says, without the parts that change by themselves.
  function signature(row) {
    var copy = row.cloneNode(true);
    Array.prototype.forEach.call(copy.querySelectorAll("time, [data-live-ignore]"), function (el) {
      el.remove();
    });
    return (copy.getAttribute("data-live-sig") || "") + "|" +
      copy.textContent.replace(/\s+/g, " ").trim();
  }

  function signatures(root) {
    var map = new Map();
    keyed(root).forEach(function (row) { map.set(row.getAttribute("data-live-key"), signature(row)); });
    return map;
  }

  // The rows the person is looking at: the first few keyed rows still on
  // screen, with their distance from the top of the window. None while the page
  // is scrolled to the very top, so new rows there come into view.
  function anchors() {
    var top = (document.scrollingElement || document.documentElement).scrollTop;
    if (top <= 0) return [];
    var list = [];
    regions.some(function (region) {
      return keyed(region).some(function (row) {
        var box = row.getBoundingClientRect();
        if (box.height && box.bottom > 0 && box.top < innerHeight) {
          list.push({key: row.getAttribute("data-live-key"), top: box.top});
        }
        return list.length >= 3;
      });
    });
    return list;
  }

  function findKey(key) {
    for (var i = 0; i < regions.length; i++) {
      var rows = keyed(regions[i]);
      for (var j = 0; j < rows.length; j++) {
        if (rows[j].getAttribute("data-live-key") === key) return rows[j];
      }
    }
    return null;
  }

  // Scroll by however far the first anchor that is still there moved.
  function keepAnchor(list) {
    for (var i = 0; i < list.length; i++) {
      var row = findKey(list[i].key);
      if (!row) continue;
      var moved = row.getBoundingClientRect().top - list[i].top;
      if (Math.abs(moved) >= 1) window.scrollBy(0, moved);
      return;
    }
  }

  function tint(row) {
    row.classList.add("live-changed");
    setTimeout(function () { row.classList.remove("live-changed"); }, TINT_MS);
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
    var before = sigs.get(region);
    var after = signatures(fresh);
    sigs.set(region, after);
    if (!force && html === baseline.get(region)) return;  // nothing changed on the server
    baseline.set(region, html);
    // Keep what the person opened or focused, when the same element is still there.
    var open = Array.prototype.map.call(region.querySelectorAll("details"), function (d) { return d.open; });
    var reachable = focusables(region);
    var focused = reachable.indexOf(document.activeElement);
    var tag = focused >= 0 ? reachable[focused].tagName : "";
    region.innerHTML = html;
    var details = region.querySelectorAll("details");
    if (details.length === open.length) open.forEach(function (o, i) { details[i].open = o; });
    if (focused >= 0) {
      var again = focusables(region)[focused];
      if (again && again.tagName === tag) again.focus({preventScroll: true});
    }
    // A forced update follows the person's own action; they know what changed.
    if (!force) {
      keyed(region).forEach(function (row) {
        var key = row.getAttribute("data-live-key");
        if (before.get(key) !== after.get(key)) tint(row);
      });
    }
    document.dispatchEvent(new CustomEvent("baton:live", {detail: {region: region}}));
  }

  function refresh(force, showRetrying) {
    var mine = ++seq;
    if (inflight) inflight.abort();  // its answer would be older than this one
    var controller = window.AbortController ? new AbortController() : null;
    inflight = controller;
    clearTimeout(timer);
    lastTry = Date.now();
    if (showRetrying && (failed || failures > 0)) {
      retrying = true;
      renderConn();
    }
    var stop = setTimeout(function () { if (controller) controller.abort(); }, TIMEOUT);
    var url = new URL(source(), location.href);
    var next = every();
    return rawFetch(url.href, {credentials: "same-origin", cache: "no-store",
                               signal: controller ? controller.signal : undefined})
      .then(function (response) {
        // A redirect elsewhere (the sign-in page) is not this page.
        if (!response.ok || new URL(response.url, location.href).pathname !== url.pathname) {
          throw new Error("HTTP " + response.status);
        }
        return response.text();
      })
      .then(function (text) {
        if (mine !== seq) return false;  // a newer request was sent meanwhile
        // GN-150: a finger is down or the page is still scrolling: land after.
        return force ? text : untilStill().then(function () { return text; });
      })
      .then(function (text) {
        if (text === false) return false;
        if (mine !== seq) return false;  // a newer request was sent meanwhile
        if (!force && busy()) {          // the person started typing meanwhile
          paused = true;
          next = BUSY_RETRY;
          return false;
        }
        var doc = new DOMParser().parseFromString(text, "text/html");
        var fresh = regions.map(function (r) { return doc.getElementById(r.id); });
        if (fresh.some(function (f) { return !f; })) throw new Error("live part missing");
        var held = anchors();
        fresh.forEach(function (f, i) { swap(regions[i], f, force); });
        keepAnchor(held);
        lastOk = Date.now();
        failed = paused = false;
        recordSuccess(true, true);
        next = every();
        return true;
      })
      .catch(function (err) {
        if (mine !== seq || unloading) return false;
        console.warn("Live update failed:", err && (err.name === "AbortError" ? "timeout" : err.message));
        failed = true;
        recordFailure(true);
        next = Math.min(every(), FAILED_RETRY);
        return false;
      })
      .then(function (ok) {
        clearTimeout(stop);
        if (mine === seq) {
          inflight = null;
          retrying = false;
          render();
          renderConn();
          schedule(next);
        }
        return ok;
      });
  }

  function tick(showRetrying) {
    if (document.hidden || unloading) return;  // visibilitychange starts it again
    if (busy()) {
      paused = true;
      render();
      schedule(BUSY_RETRY);
      return Promise.resolve(false);
    }
    var wait = stillIn();
    if (wait) {                                 // GN-150: quietly, a moment later
      schedule(wait);
      return Promise.resolve(false);
    }
    return refresh(false, showRetrying);
  }

  function schedule(ms) {
    clearTimeout(timer);
    if (document.hidden || unloading) return;
    timer = setTimeout(function () { tick(false); }, ms);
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
  renderLive = render;

  liveRetryHandler = function (showRetrying) {
    if (busy()) {
      paused = true;
      render();
      return probeHealth(showRetrying);
    }
    return refresh(false, showRetrying);
  };
  onConnFailure = function () {
    if (!inflight) schedule(Math.min(every(), FAILED_RETRY));
  };

  if (status) {
    status.querySelector("[data-live-retry]").addEventListener("click", function () {
      if (busy()) {
        paused = true;
        render();
        return;
      }
      refresh(false, true);
    });
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      wasHidden = true;
      clearTimeout(timer);
      return;
    }
    render();
    renderConn();
    var returning = wasHidden;
    wasHidden = false;
    if (offline) return;
    if (failed || connState() !== "connected" || Date.now() - lastTry >= every()) {
      tick(true);
    } else {
      schedule(every() - (Date.now() - lastTry));
      if (returning) probeHealth(false);
    }
  });
  window.addEventListener("beforeunload", function () { clearTimeout(timer); });
  window.addEventListener("pagehide", function () { clearTimeout(timer); });
  window.addEventListener("pageshow", function (event) {
    unloading = false;
    offline = navigator.onLine === false;
    if (event.persisted) tick(true);
  });
  setInterval(function () {
    if (!document.hidden) {
      render();
      renderConn();
    }
  }, 15000);

  // Row signatures of the page as loaded. Text only, so a script that showed
  // or hid something since (the "New" marks) does not count as a change.
  sigs = new Map(regions.map(function (r) {
    var doc = new DOMParser().parseFromString("<div>" + baseline.get(r) + "</div>", "text/html");
    return [r, signatures(doc.body)];
  }));

  api.refresh = function () { return refresh(true, true); };
  render();
  renderConn();
  schedule(every());
})();
