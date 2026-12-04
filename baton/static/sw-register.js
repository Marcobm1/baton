// Registers the service worker that shows the "Can't reach Huo" page (GN-118).
// Browsers only allow it on https or localhost (Tailscale Serve gives https).
(function () {
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function (err) {
      console.warn("Service worker not registered:", err && err.name);
    });
  });
})();
