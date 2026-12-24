// One visible dashboard tab owns the stream. Other tabs receive only invalidations.
(() => {
  "use strict";
  if (!window.BatonStream || !document.querySelector("#tasks-live, #projects-live, [data-thread-list]")) return;
  const shared = window.BroadcastChannel && navigator.locks;
  const channel = shared ? new BroadcastChannel("huo-workspace-v1") : null;
  let abort, release, lastPulse = 0, healthy = false, everHealthy = false;
  function receive(name) {
    if (document.hidden || !["ready", "tasks", "marks", "approvals", "chats", "pulse", "down"].includes(name)) return;
    if (name !== "down") lastPulse = Date.now();
    const previous = healthy;
    healthy = name !== "down";
    const say = detail => document.dispatchEvent(new CustomEvent("huo:change", {detail}));
    if (healthy && !previous) {
      say(everHealthy ? "ready" : "connected");
      everHealthy = true;
      // GN-237: the first thing another tab passes on may be a change itself; it is not only "connected".
      if (name === "ready") return;
    }
    if (name !== "pulse") say(name);
  }
  function announce(name) {
    receive(name);
    if (channel) channel.postMessage(name);
  }
  if (channel) channel.onmessage = event => receive(event.data);
  function listen() {
    if (document.hidden) return;
    return new Promise(resolve => {
      // TL-07: BatonStream retries a refused stream (1 s doubling to 30 s) while this
      // tab keeps the lock, and reopens one that went silent; the server's "pulse"
      // every 12 s is the frame its watchdog waits for.
      const source = new BatonStream("/api/workspace/events", {
        maxDelay: 30000,
        onEvent: event => announce(event.data),
        onError: () => announce("down"),
      });
      release = () => {
        source.close();
        release = null;
        abort = null;
        resolve();
      };
    });
  }
  function start() {
    if (document.hidden || abort || release) return;
    abort = new AbortController();
    if (shared) {
      navigator.locks.request("huo-workspace-v1", {signal: abort.signal}, listen)
        .catch(error => { if (error.name !== "AbortError") listen(); });
    } else listen();
  }
  function stop() {
    abort?.abort();
    abort = null;
    release?.();
    healthy = false;
    document.dispatchEvent(new CustomEvent("huo:change", {detail: "down"}));
  }
  document.addEventListener("visibilitychange", () => document.hidden ? stop() : start());
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", start);
  setInterval(() => {
    if (healthy && Date.now() - lastPulse > 27000) receive("down");
  }, 5000);
  start();
})();
