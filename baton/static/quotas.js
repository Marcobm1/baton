// Live countdowns on /quotas. Every element with data-resets-at (unix seconds)
// shows the time left until then; the provider card's big counter
// (data-seconds) also shows seconds. Times are counted on the server's clock:
// the page carries the server's "now", so a phone whose clock is off still
// shows the right time left.
(function () {
  "use strict";
  var page = document.querySelector(".quotas[data-now]");
  // HX-08: a moment to come in his words ("tomorrow, 14:20"); the page has the date in case this fails.
  document.querySelectorAll("[data-moment]").forEach(function (el) {
    var at = new Date(Number(el.dataset.moment) * 1000), lang = document.documentElement.lang;
    var day = new Date(at.getFullYear(), at.getMonth(), at.getDate()), today = new Date();
    today.setHours(0, 0, 0, 0);
    var days = Math.round((day - today) / 86400000), clock = at.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
    el.title = el.textContent;
    el.textContent = (days >= 0 && days < 2 ? new Intl.RelativeTimeFormat(lang, { numeric: "auto" }).format(days, "day")
      : at.toLocaleDateString(lang, { weekday: "long", day: "numeric" })) + ", " + clock;
  });
  // HX-73: each limit as what is left (as it comes) or what is used, kept on this device ("huo-limits-as").
  var as = document.querySelector("[data-limits-as]");
  function limitsAs(how) {
    as.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.value === how)); });
    document.querySelectorAll(".q-row[data-left]").forEach(function (row) {
      var left = Number(row.dataset.left), pct = how === "used" ? 100 - left : left, word = row.querySelector("[data-limit-word]");
      if (!word.dataset.left) word.dataset.left = word.textContent;
      word.textContent = how === "used" ? word.dataset.used : word.dataset.left;
      row.querySelector("[data-limit-pct]").textContent = Math.round(pct) + "%";
      row.querySelector(".bar").setAttribute("aria-label", Math.round(pct) + "% " + word.textContent);
      row.querySelector(".fill").style.width = pct + "%";
      var even = row.querySelector(".q-even");
      if (even) even.style.left = (how === "used" ? 100 - Number(row.dataset.even) : Number(row.dataset.even)) + "%";
    });
  }
  if (as) {
    as.hidden = false;
    var kept = null;
    try { kept = localStorage.getItem("huo-limits-as"); } catch (e) { /* silent: with no storage it is what is left, as always */ }
    if (kept === "used") limitsAs("used");
    as.addEventListener("click", function (ev) {
      var b = ev.target.closest("button");
      if (!b) return;
      limitsAs(b.value);
      try { localStorage.setItem("huo-limits-as", b.value); } catch (e) { /* silent: it holds until he leaves the page */ }
    });
  }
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
