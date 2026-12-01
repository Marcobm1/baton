// Live countdowns on /quotas. Every element with data-resets-at (unix seconds)
// shows the time left until then; the provider card's big counter
// (data-seconds) also shows seconds. Times are counted on the server's clock:
// the page carries the server's "now", so a phone whose clock is off still
// shows the right time left.
(function () {
  "use strict";
  var page = document.querySelector(".quotas[data-now]");
  var els = Array.prototype.slice.call(document.querySelectorAll("[data-resets-at]"));
  if (!page || !els.length) return;
  var offset = Number(page.dataset.now) - Date.now() / 1000;
  var resetting = page.dataset.resetting || "…";
  var reloadAt = 0;

  function pad(n) { return (n < 10 ? "0" : "") + n; }

  // Same shape as the server's `dur` filter ("3d 4h", "2h 05m", "46m"), plus seconds when asked.
  function format(s, withSeconds) {
    var d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600);
    var m = Math.floor(s % 3600 / 60), sec = s % 60;
    if (d) return d + "d " + h + "h" + (withSeconds ? " " + pad(m) + "m" : "");
    if (h) return h + "h " + pad(m) + "m" + (withSeconds ? " " + pad(sec) + "s" : "");
    if (m) return m + "m" + (withSeconds ? " " + pad(sec) + "s" : "");
    return withSeconds ? sec + "s" : "<1m";
  }

  function update() {
    var now = Date.now() / 1000 + offset;
    els.forEach(function (el) {
      var left = Math.floor(Number(el.dataset.resetsAt) - now);
      if (left > 0) {
        el.textContent = format(left, el.hasAttribute("data-seconds"));
        return;
      }
      el.textContent = resetting;
      // A window just reset: reload once, a few seconds later, so the server
      // shows it full again (it marks a reading past its reset time as reset).
      if (!reloadAt) {
        reloadAt = Date.now() + 5000;
        setTimeout(function () { location.reload(); }, 5000);
      }
    });
  }

  // Only count down windows that had not reset yet when the page was built:
  // a reload must never lead to another reload.
  var startNow = Date.now() / 1000 + offset;
  els = els.filter(function (el) { return Number(el.dataset.resetsAt) > startNow; });
  update();
  setInterval(function () { if (!document.hidden) update(); }, 1000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) update(); });
})();
