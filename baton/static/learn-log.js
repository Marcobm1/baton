// Learn: his readings (LE-26). While a reading is being explained, ask how it goes and draw the page
// again when it is there. What he is typing is never lost: then a button appears instead.
// (An answer of the helper goes in its panel: static/learn-help.js.)
(function () {
  "use strict";
  var EVERY_MS = 3000;
  var wait = document.querySelector("[data-learn-log-state]");
  if (!wait) return;
  var stage = wait.querySelector("[data-learn-log-stage]");

  function typing() {
    return Array.prototype.some.call(document.querySelectorAll("main textarea, main input[type=text], main input[type=file], main input[type=search]"),
      function (field) { return field.value !== field.defaultValue; });
  }

  function done() {
    if (!typing()) { location.reload(); return; }
    var see = document.querySelector("[data-learn-log-done]");
    if (see) see.hidden = false;
  }

  function tick() {
    if (document.hidden) { setTimeout(tick, EVERY_MS); return; }
    fetch(wait.getAttribute("data-learn-log-state"), {headers: {"Accept": "application/json"}, credentials: "same-origin", cache: "no-store"})
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (data) {
        if (data && !data.busy) { done(); return; }
        if (data && stage && data.stage && stage.textContent !== data.stage) stage.textContent = data.stage;
        setTimeout(tick, EVERY_MS);
      })
      .catch(function () { setTimeout(tick, EVERY_MS); });
  }
  setTimeout(tick, EVERY_MS);
})();
