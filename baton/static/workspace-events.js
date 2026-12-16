// One visible dashboard tab owns the stream. Other tabs receive only invalidations.
(() => {
  "use strict";
  if (!window.EventSource || !document.querySelector("#tasks-live, #projects-live")) return;
  const shared = window.BroadcastChannel && navigator.locks;
  const channel = shared ? new BroadcastChannel("huo-workspace-v1") : null;
  let abort, release, lastPulse = 0, healthy = false, everHealthy = false;
  function receive(name) {
    if (document.hidden || !["ready", "tasks", "marks", "approvals", "pulse", "down"].includes(name)) return;
    if (name !== "down") lastPulse = Date.now();
    const previous = healthy;
    healthy = name !== "down";
    if (name === "pulse" && previous) return;
    let detail = name;
    if (healthy && !previous) {
      detail = everHealthy ? "ready" : "connected";
      everHealthy = true;
    }
    document.dispatchEvent(new CustomEvent("huo:change", {detail}));
  }
  function announce(name) {
    receive(name);
    if (channel) channel.postMessage(name);
  }
  if (channel) channel.onmessage = event => receive(event.data);
  function listen() {
    if (document.hidden) return;
    return new Promise(resolve => {
      const source = new EventSource("/api/workspace/events");
      source.onmessage = event => announce(event.data);
      source.onerror = () => {
        announce("down");
        if (source.readyState === EventSource.CLOSED) {
          release?.();
          setTimeout(start, 30000);
        }
      };
      release = () => {
        source.onmessage = source.onerror = null;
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
