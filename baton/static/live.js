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
//
// GN-151: a slow link says so, calmly. One missed answer no longer turns the
// dot amber: it waits GRACE_MS (15 s) of failing first, unless the device
// itself says it is offline. Tapping the dot opens "Why can't I reach Huo?"
// (#conn-sheet): device online, a fresh /healthz with its time, last contact,
// the refresh pace, what to try, Copy. While answers are slow (or time out),
// the live refresh slows down step by step up to 60 s, with jitter so a phone
// and a PC do not ask at the same moment; it speeds up again as answers get
// quick. Repeated failures back off the same way.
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
  var GRACE_MS = 15000;          // GN-151: failing this long before the dot changes
  var ERROR_AFTER = 45000;       // GN-151: failing this long (and twice) before it turns red
  var MAX_EVERY = 60000;         // GN-151: the slowest refresh or retry
  var failingSince = 0;          // when the current run of failures began (0: none)
  var graceTimer = 0;
  var refreshInfo = function () { return null; };  // the live part fills it in
  var liveRetryHandler = null;
  var onConnFailure = null;
  var renderLive = function () {};

  function degradedNow() {
    return failures > 0 || failedStreams.size > 0 || closedStreamError;
  }

  // GN-151: remember when failing began and look again once the grace is over.
  function markFailing() {
    if (failingSince) return;
    failingSince = Date.now();
    clearTimeout(graceTimer);
    graceTimer = setTimeout(function () { renderConn(); renderLive(); }, GRACE_MS + 50);
  }

  // Up to MAX_EVERY, give or take a fifth, so devices do not ask in step.
  function jitter(ms) {
    return Math.min(MAX_EVERY, Math.round(ms * (0.8 + Math.random() * 0.4)));
  }

  // 10 s, then 20, 40, 60 s while the failures go on.
  function backoff(base, streak) {
    if (streak <= 1) return base;
    return jitter(Math.min(MAX_EVERY, base * Math.pow(2, Math.min(streak - 1, 3))));
  }

  function inGrace() {
    return Boolean(failingSince) && Date.now() - failingSince < GRACE_MS;
  }

  function connState() {
    if (offline) return "error";
    if (!degradedNow()) return "connected";
    if (inGrace()) return "connected";  // GN-151: grace
    if (retrying && (failures > 0 || failedStreams.size > 0 || closedStreamError)) return "reconnecting";
    // GN-151: red once it has failed again and for a while, not on the second miss.
    if (closedStreamError || (failures >= 2 && Date.now() - failingSince >= ERROR_AFTER)) return "error";
    if (failures >= 1 || failedStreams.size > 0) return "reconnecting";
    return "connected";
  }

  function renderConn() {
    if (!degradedNow()) {
      failingSince = 0;
      clearTimeout(graceTimer);
    }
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
      var openBtn = el.querySelector("[data-conn-open]");   // GN-151: laid over the indicator
      if (openBtn && openBtn.title !== tip) openBtn.title = tip;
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
    markFailing();
    retrying = false;
    renderConn();
    scheduleProbe();
    if (!fromLive && onConnFailure) onConnFailure();
  }

  function scheduleProbe() {
    clearTimeout(probeTimer);
    if (hasLive || document.hidden || offline || unloading) return;
    var wait = degradedNow() ? backoff(PROBE_RETRY_MS, failures)
      : Math.max(5000, PROBE_IDLE_MS - (Date.now() - lastContact));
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
        noteBuild(response);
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

  // ------------------------------------------- TL-03: build id, "New version"
  // Every Huo answer carries X-Huo-Build (<commit7>-<css_v>) and the page was
  // rendered with the same id in <meta name="huo-build">. After a self-update the
  // two differ: this page runs old JavaScript against the new server, so the
  // stale pill turns into "New version · Reload". It never reloads by itself;
  // reloadOnce() (used when a late script fails to load) reloads at most once per
  // build, and not while a field has unsent text or a page script holds the page.
  var buildMeta = document.querySelector('meta[name="huo-build"]');
  var pageBuild = buildMeta ? buildMeta.content : "";
  var serverBuild = "";
  var RELOADED_KEY = "huo-reloaded-build";

  function unsentText() {
    var fields = document.querySelectorAll("input, textarea, select");
    // How he has his list of conversations is not something he was writing.
    if (Array.prototype.some.call(fields, function (el) { return !el.closest(".chat-sidebar") && changed(el); })) return true;
    return holds.some(function (fn) {
      try { return Boolean(fn()); } catch (err) { console.error("Live hold failed", err); return false; }
    });
  }

  function showNewVersion() {
    if (!buildMeta) return;
    // HX-95: the round button of the list says it, where there is one in sight (update.js).
    if (!document.dispatchEvent(new CustomEvent("huo:build", { cancelable: true }))) return;
    var pill = document.querySelector(".stale-code");
    if (!pill) {
      pill = document.createElement("a");
      pill.className = "stale-code";
      pill.href = location.href;
      (document.querySelector("main") || document.body).insertAdjacentElement("beforebegin", pill);
    }
    if (pill.hasAttribute("data-new-build")) return;
    pill.setAttribute("data-new-build", serverBuild);
    pill.textContent = buildMeta.getAttribute("data-label") || "New version · Reload";
    pill.title = buildMeta.getAttribute("data-title") || "";
    pill.setAttribute("role", "button");
    pill.addEventListener("click", function (event) {
      event.preventDefault();
      location.reload();   // the person chose it: drafts.js keeps typed text
    });
  }

  function noteBuild(response) {
    var build = response && response.headers && response.headers.get("X-Huo-Build");
    if (!build || !pageBuild || build === pageBuild) return;
    serverBuild = build;
    showNewVersion();
  }

  function reloadOnce() {
    var target = serverBuild || "unknown";
    if (unsentText()) { showNewVersion(); return false; }
    try {
      if (sessionStorage.getItem(RELOADED_KEY) === target) { showNewVersion(); return false; }
      sessionStorage.setItem(RELOADED_KEY, target);
    } catch (err) {
      console.warn("Reload guard unavailable:", err && err.name);
      showNewVersion();
      return false;   // without the guard a reload could loop
    }
    location.reload();
    return true;
  }

  api.build = {
    page: function () { return pageBuild; },
    server: function () { return serverBuild; },
    // True once an answer came from another build than the one that drew this page.
    outdated: function () { return Boolean(serverBuild) && serverBuild !== pageBuild; },
    reloadOnce: reloadOnce,
  };

  // Observe same-origin fetches from page scripts (models, machines, chat, queue...).
  window.fetch = function (input, init) {
    var req = rawFetch(input, init);
    if (!isSameOrigin(input)) return req;
    req.then(function (response) {
      if (unloading) return;
      noteBuild(response);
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
          markFailing();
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
    var openBtn = el.querySelector("[data-conn-open]");
    if (openBtn) openBtn.addEventListener("click", function () { openSheet(openBtn); });
  });

  // --------------------------------------- "Why can't I reach Huo?" (GN-151)
  var sheet = document.getElementById("conn-sheet");
  var sheetSeq = 0;

  function fact(name, text, tone) {
    var dd = sheet.querySelector('[data-why="' + name + '"]');
    if (!dd) return;
    if (dd.textContent !== text) dd.textContent = text;
    if (tone) dd.setAttribute("data-tone", tone);
    else dd.removeAttribute("data-tone");
  }

  function fillSheet() {
    if (!sheet) return;
    var d = sheet.dataset;
    var online = navigator.onLine !== false;
    fact("device", online ? d.yes : d.no, online ? "" : "bad");
    fact("contact", ago(lastContact) + " · " + new Date(lastContact).toLocaleTimeString());
    var info = refreshInfo();
    fact("refresh", !info ? d.off
      : (info.slowed ? d.slowed : d.every).replace("%s", String(Math.round(info.ms / 1000))));
  }

  // A fresh /healthz with its time; what it finds also counts for the dot.
  function checkHealth() {
    if (!sheet) return Promise.resolve(false);
    var d = sheet.dataset;
    var mine = ++sheetSeq;
    fact("health", d.checking);
    var controller = window.AbortController ? new AbortController() : null;
    var stop = setTimeout(function () { if (controller) controller.abort(); }, PROBE_TIMEOUT);
    var started = Date.now();
    return rawFetch("/healthz", {credentials: "same-origin", cache: "no-store",
                                 signal: controller ? controller.signal : undefined})
      .then(function (response) {
        if (mine !== sheetSeq) return false;
        if (!response.ok || new URL(response.url, location.href).pathname !== "/healthz") {
          fact("health", d.http.replace("%s", String(response.status)), "bad");
          recordFailure(false);
          return false;
        }
        fact("health", d.ok.replace("%s", String(Date.now() - started)), "ok");
        recordSuccess(false, false);
        return true;
      })
      .catch(function (err) {
        if (mine !== sheetSeq || unloading) return false;
        fact("health", err && err.name === "AbortError"
          ? d.timeout.replace("%s", String(PROBE_TIMEOUT / 1000)) : d.failed, "bad");
        recordFailure(false);
        return false;
      })
      .then(function (ok) {
        clearTimeout(stop);
        if (mine === sheetSeq) fillSheet();
        return ok;
      });
  }

  function sheetText() {
    var lines = [sheet.querySelector("h2").textContent.trim(), new Date().toISOString(),
                 location.pathname];
    Array.prototype.forEach.call(sheet.querySelectorAll(".conn-facts div"), function (row) {
      lines.push(row.querySelector("dt").textContent.trim() + ": " + row.querySelector("dd").textContent.trim());
    });
    return lines.join("\n");
  }

  function openSheet(from) {
    if (!sheet || typeof sheet.showModal !== "function") {
      if (connState() !== "connected") retryNow(true);  // the old behaviour
      return;
    }
    fillSheet();
    if (!sheet.open) sheet.showModal();
    checkHealth().then(function (ok) { if (ok && liveFailed) retryNow(false); });
    sheet.returnFocusTo = from;
  }

  if (sheet) {
    sheet.querySelector("[data-why-close]").addEventListener("click", function () { sheet.close(); });
    sheet.querySelector("[data-why-retry]").addEventListener("click", function () {
      checkHealth().then(function () { return retryNow(true); }).then(fillSheet);
    });
    sheet.querySelector("[data-why-copy]").addEventListener("click", function () {
      if (window.BatonNotify) window.BatonNotify.copyAndTell(sheetText());
    });
    // A tap on the backdrop (outside the sheet's box) closes it.
    sheet.addEventListener("click", function (event) {
      if (event.target === sheet) {
        var box = sheet.getBoundingClientRect();
        var inside = event.clientX >= box.left && event.clientX <= box.right &&
          event.clientY >= box.top && event.clientY <= box.bottom;
        if (!inside) sheet.close();
      }
    });
    sheet.addEventListener("close", function () {
      sheetSeq += 1;   // a check still on its way no longer writes into the sheet
      var back = sheet.returnFocusTo;
      if (back && back.focus && document.contains(back)) back.focus({preventScroll: true});
    });
    setInterval(function () { if (sheet.open) fillSheet(); }, 5000);
  }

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
  var SLOW_ANSWER = 4000;   // GN-151: an answer slower than this slows the refresh down
  var slowLevel = 0;        // 0: the page's own pace; each step doubles it, up to MAX_EVERY
  var failStreak = 0;       // failed refreshes in a row

  function every() {
    var seconds = regions.map(function (r) { return parseInt(r.getAttribute("data-live"), 10) || 30; });
    return Math.max(5, Math.min.apply(null, seconds)) * 1000;
  }

  // GN-151: the page's pace, doubled per slow step, with jitter once slowed.
  var streaming = false, changeQueued = false;
  function pace() {
    if (streaming && !failed) return every() < 60000 ? 45000 : 240000;
    if (!slowLevel) return every();
    return jitter(Math.min(MAX_EVERY, every() * Math.pow(2, slowLevel)));
  }

  // How long to wait for an answer: 15 s, plus 5 s per slow step.
  function timeoutMs() {
    return TIMEOUT + 5000 * slowLevel;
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
    // A project may change groups, disappear or move when the hub refreshes.
    var projectIds = new Set(Array.from(region.querySelectorAll("details[data-project-id][open]"),
      function (d) { return d.dataset.projectId; }));
    var activeProject = document.activeElement && document.activeElement.closest("details[data-project-id]");
    var localIndex = activeProject ? focusables(activeProject).indexOf(document.activeElement) : -1;
    var reachable = focusables(region);
    var focused = reachable.indexOf(document.activeElement);
    var tag = focused >= 0 ? reachable[focused].tagName : "";
    region.innerHTML = html;
    var details = region.querySelectorAll("details");
    if (details.length === open.length) open.forEach(function (o, i) { details[i].open = o; });
    var sameProject;
    region.querySelectorAll("details[data-project-id]").forEach(function (d) {
      d.open = projectIds.has(d.dataset.projectId);
      if (activeProject && activeProject.dataset.projectId === d.dataset.projectId) sameProject = d;
    });
    if (focused >= 0 && activeProject) {
      var target = sameProject && focusables(sameProject)[localIndex];
      if (target && target.tagName === tag) target.focus({preventScroll: true});
    } else if (focused >= 0) {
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

  // Only acknowledge the exact fragment that was successfully applied.
  var appliedTag = null;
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
    var stop = setTimeout(function () { if (controller) controller.abort(); }, timeoutMs());
    var url = new URL(source(), location.href);
    var next = pace();
    var started = Date.now();
    var headers = {"X-Huo-Live": "1"};
    if (appliedTag && !force) headers["If-None-Match"] = appliedTag;
    var candidate = null;
    return rawFetch(url.href, {credentials: "same-origin", cache: "no-store", headers: headers,
                               signal: controller ? controller.signal : undefined})
      .then(function (response) {
        noteBuild(response);
        // A redirect elsewhere (the sign-in page) is not this page.
        if (response.status === 304 && headers["If-None-Match"] &&
            new URL(response.url, location.href).pathname === url.pathname) return null;
        if (!response.ok || new URL(response.url, location.href).pathname !== url.pathname) {
          throw new Error("HTTP " + response.status);
        }
        candidate = response.headers && response.headers.get("ETag");
        return response.text();
      })
      .then(function (text) {
        if (mine !== seq) return false;  // a newer request was sent meanwhile
        // GN-151: slow answers slow the refresh down; quick ones bring it back.
        var took = Date.now() - started;
        if (took > SLOW_ANSWER) slowLevel = Math.min(slowLevel + 1, 3);
        else if (took < SLOW_ANSWER / 2) slowLevel = Math.max(slowLevel - 1, 0);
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
        if (text !== null) {
          var doc = new DOMParser().parseFromString(text, "text/html");
          var fresh = regions.map(function (r) { return doc.getElementById(r.id); });
          if (fresh.some(function (f) { return !f; })) throw new Error("live part missing");
          var held = anchors();
          fresh.forEach(function (f, i) { swap(regions[i], f, force); });
          keepAnchor(held);
          appliedTag = candidate;
        }
        lastOk = Date.now();
        failed = paused = false;
        failStreak = 0;
        recordSuccess(true, true);
        next = pace();
        return true;
      })
      .catch(function (err) {
        if (mine !== seq || unloading) return false;
        console.warn("Live update failed:", err && (err.name === "AbortError" ? "timeout" : err.message));
        failed = true;
        failStreak += 1;
        // A timeout means the link is slow, not gone: slow down too.
        if (err && err.name === "AbortError") slowLevel = Math.min(slowLevel + 1, 3);
        recordFailure(true);
        next = backoff(Math.min(every(), FAILED_RETRY), failStreak);
        return false;
      })
      .then(function (ok) {
        clearTimeout(stop);
        if (mine === seq) {
          inflight = null;
          retrying = false;
          render();
          renderConn();
          schedule(changeQueued ? 120 : next);
          changeQueued = false;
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
    // GN-151: a failure shows once the grace is over (or the device is offline).
    var shown = failed && (offline || !inGrace());
    var text = shown ? d.failed + (old ? " · " + updated : "") : paused ? d.paused : updated;
    var label = status.querySelector("[data-live-text]");
    if (label.textContent !== text) label.textContent = text;
    status.classList.toggle("is-failed", shown);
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
    if (failed || degradedNow() || Date.now() - lastTry >= pace()) {
      tick(true);
    } else {
      schedule(pace() - (Date.now() - lastTry));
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

  refreshInfo = function () { return {ms: slowLevel ? Math.min(MAX_EVERY, every() * Math.pow(2, slowLevel)) : every(),
                                      slowed: slowLevel > 0}; };
  api.refresh = function () { return refresh(true, true); };
  document.addEventListener("huo:change", function (event) {
    if (event.detail === "down") {
      streaming = false;
      if (!inflight) schedule(every());
      return;
    }
    streaming = true;
    // What he saw, on another device too, is only of the inbox (HX-127); what waits for a permission, of the projects as well.
    var inbox = document.getElementById("inbox-live");
    if ((event.detail === "connected" && !inbox) || event.detail === "pulse" || (event.detail === "marks" && !inbox) || (event.detail === "approvals" && !inbox && !document.getElementById("projects-live"))) return;
    if (inflight) changeQueued = true;
    else schedule(100);
  });
  render();
  renderConn();
  schedule(every());
})();
