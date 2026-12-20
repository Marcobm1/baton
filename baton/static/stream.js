// TL-07: one helper for every live stream (docs/live-updates.md#one-stream-helper-tl-07-2026-12-20).
//
//   var s = BatonStream("/api/x/events", {events: ["update"], onEvent: fn, resumeParam: "after"});
//   s.close();   // for good (the page is done with it)
//   s.reopen();  // now, with the cursor
//
// It remembers the last event id and reopens with it (`?<resumeParam>=<cursor>`),
// backs off after a failed open (1 s, 2 s, 4 s … 30 s), and watches for silence: the
// servers send `event: ping` every 15 s, so 40 s without any frame means the socket
// is dead even if it still says "open" (a phone that slept, a Wi-Fi that changed).
// Coming back to the page or the network after 20 s of silence reopens at once, and
// `hiddenClose` closes the stream of a page hidden for 20 s (the chat: only a page
// someone can see counts as watching, chat_notify.watched).
(function () {
  "use strict";
  if (typeof window.EventSource !== "function") return;

  var SILENCE_MS = 40000;   // no frame for this long: close and reopen
  var STALE_MS = 20000;     // visible or online again after this much silence: reopen now
  var HIDDEN_MS = 20000;    // hiddenClose: a page hidden this long lets its stream go
  var FIRST_DELAY = 1000;
  var MAX_DELAY = 30000;

  function BatonStream(url, opts) {
    if (!(this instanceof BatonStream)) return new BatonStream(url, opts);
    opts = opts || {};
    var self = this;
    var es = null, lastId = null, lastFrame = 0;
    var firstDelay = opts.firstDelay || FIRST_DELAY, maxDelay = opts.maxDelay || MAX_DELAY;
    var delay = firstDelay;
    var stopped = false, paused = false, listening = false;
    var watchTimer = null, retryTimer = null, hiddenTimer = null;
    var names = ["message", "ping"].concat(opts.events || []);
    var hiddenMs = opts.hiddenClose === true ? HIDDEN_MS : (opts.hiddenClose || 0);

    // The address of the next open: the page's own (a function may add `?hidden=1`)
    // with the cursor, when there is one, in `resumeParam`.
    function target() {
      var base = typeof url === "function" ? url() : url;
      var cursor = typeof opts.cursor === "function" ? opts.cursor(lastId) : lastId;
      if (!opts.resumeParam || cursor === null || cursor === undefined || cursor === "") return base;
      var u;
      try { u = new URL(base, location.href); } catch (e) {     // silent: no base to resolve against
        return base + (base.indexOf("?") >= 0 ? "&" : "?") + opts.resumeParam + "=" + encodeURIComponent(String(cursor));
      }
      u.searchParams.set(opts.resumeParam, String(cursor));
      return u.origin === location.origin ? u.pathname + u.search : u.href;
    }
    function frame() { lastFrame = Date.now(); }
    function clear() {
      clearTimeout(watchTimer); watchTimer = null;
      clearTimeout(retryTimer); retryTimer = null;
    }
    function drop() {
      if (es) { var old = es; es = null; old.close(); }
      self.source = null;
    }

    function onFrame(e) {
      if (e.target !== es) return;
      frame();
      if (e.lastEventId) lastId = e.lastEventId;
      if (e.type !== "ping" && opts.onEvent) opts.onEvent(e, self);
    }
    function onError(e) {
      var source = e.target;
      if (source !== es) return;
      if (opts.onError) opts.onError(e, self);
      if (stopped || source !== es) return;            // the page closed it in onError
      // The browser retries a dropped connection by itself (live.js shows it); a
      // refused one (CLOSED) is ours to retry. closeOnError makes every retry ours.
      if (opts.closeOnError || source.readyState === window.EventSource.CLOSED) {
        drop();
        retry();
      }
    }
    function retry() {
      if (retryTimer || stopped || paused) return;
      var wait = delay;
      delay = Math.min(delay * 2, maxDelay);
      clearTimeout(watchTimer); watchTimer = null;
      retryTimer = setTimeout(function () {
        retryTimer = null;
        if (stopped || paused) return;
        if (opts.beforeReopen) opts.beforeReopen(open); else open();
      }, wait);
    }

    function open() {
      if (stopped) return;
      clear();
      drop();
      paused = false;
      listen(true);
      var source = es = new window.EventSource(target());
      self.source = source;
      names.forEach(function (name) { source.addEventListener(name, onFrame); });
      source.addEventListener("open", function () {
        if (source !== es) return;
        frame();
        delay = firstDelay;
        if (opts.onOpen) opts.onOpen(self);
      });
      source.addEventListener("error", onError);
      frame();
      watchTimer = setTimeout(check, SILENCE_MS);
    }
    // The watchdog: one timer, moved to the end of the silence each time it fires.
    function check() {
      watchTimer = null;
      if (stopped || paused || !es) return;
      var quiet = Date.now() - lastFrame;
      if (quiet >= SILENCE_MS) open();
      else watchTimer = setTimeout(check, SILENCE_MS - quiet);
    }
    function pause() {
      hiddenTimer = null;
      if (stopped || paused) return;
      paused = true;
      clear();
      drop();
    }

    function onVisibility() {
      if (stopped) return;
      if (document.hidden) {
        if (opts.reopenOnVisibility && !paused) open();
        if (hiddenMs && !hiddenTimer) hiddenTimer = setTimeout(pause, hiddenMs);
        return;
      }
      clearTimeout(hiddenTimer); hiddenTimer = null;
      if (paused || opts.reopenOnVisibility || Date.now() - lastFrame >= STALE_MS) open();
    }
    function onOnline() {
      if (!stopped && !paused && Date.now() - lastFrame >= STALE_MS) open();
    }
    // Leaving the page lets it go (and keeps the back-forward cache usable);
    // coming back to it from that cache opens again.
    function onPageHide() { if (!stopped) pause(); }
    function onPageShow(e) { if (e.persisted && paused && !stopped) open(); }
    function listen(on) {
      if (on === listening) return;
      listening = on;
      var how = on ? "addEventListener" : "removeEventListener";
      document[how]("visibilitychange", onVisibility);
      window[how]("online", onOnline);
      window[how]("pagehide", onPageHide);
      window[how]("pageshow", onPageShow);
    }

    self.source = null;
    self.close = function () {
      stopped = true;
      clear();
      clearTimeout(hiddenTimer); hiddenTimer = null;
      drop();
      listen(false);
    };
    self.reopen = function () { stopped = false; open(); };
    self.lastId = function () { return lastId; };
    self.paused = function () { return paused; };
    if (opts.lastId !== undefined && opts.lastId !== null) lastId = String(opts.lastId);
    open();
    if (hiddenMs && document.hidden) hiddenTimer = setTimeout(pause, hiddenMs);
  }
  BatonStream.SILENCE_MS = SILENCE_MS;
  BatonStream.STALE_MS = STALE_MS;
  BatonStream.HIDDEN_MS = HIDDEN_MS;
  window.BatonStream = BatonStream;
})();
