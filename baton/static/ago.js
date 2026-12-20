// TL-12: "5m ago" that keeps up. <time data-ago="<age in seconds when drawn>"> is
// rewritten in the shape of task_card.relative_time ("just now", "5m ago", "3h ago",
// "2d ago") at the moment its text would change, not on a fixed tick. The age, not a
// timestamp, comes from the server, so a phone with a wrong clock still counts right.
// Past a week the server's date stays. Paused while the page is hidden.
(function () {
  "use strict";
  var script = document.currentScript;
  var NOW = (script && script.dataset.now) || "just now";
  var AGO = (script && script.dataset.ago) || "%s ago";
  var WEEK = 7 * 86400;
  var timer = null;

  function text(s) {
    if (s < 60) return NOW;
    var amount = s < 3600 ? Math.floor(s / 60) + "m" : s < 86400 ? Math.floor(s / 3600) + "h"
      : Math.floor(s / 86400) + "d";
    return AGO.replace("%s", amount);
  }

  // Seconds until the text of an age `s` changes.
  function wait(s) {
    if (s < 60) return 60 - s;
    if (s < 3600) return 60 - s % 60;
    if (s < 86400) return 3600 - s % 3600;
    return 86400 - s % 86400;
  }

  function paint() {
    clearTimeout(timer);
    timer = null;
    if (document.hidden) return;
    var now = Date.now(), next = Infinity;
    document.querySelectorAll("time[data-ago]").forEach(function (el) {
      // First sight of this element (a live swap brings new ones): fix when it was born.
      if (!el.agoBorn) el.agoBorn = now - (Number(el.dataset.ago) || 0) * 1000;
      var s = Math.floor((now - el.agoBorn) / 1000);
      if (s >= WEEK) return;
      var want = text(s);
      if (el.textContent !== want) el.textContent = want;
      next = Math.min(next, wait(s));
    });
    if (next !== Infinity) timer = setTimeout(paint, next * 1000 + 50);
  }

  document.addEventListener("visibilitychange", paint);
  document.addEventListener("baton:live", paint);
  window.HuoAgo = { paint: paint, text: text };
  paint();
})();
