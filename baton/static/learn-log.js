// Learn: his readings (LE-26). While a reading or an answer is being written, ask how it goes and draw
// the page again when it is there. What he is typing is never lost: then a button appears instead.
(function () {
  "use strict";
  var EVERY_MS = 3000;
  var waits = Array.prototype.slice.call(document.querySelectorAll("[data-learn-log-state]"));
  if (!waits.length) return;

  function typing() {
    return Array.prototype.some.call(document.querySelectorAll("main textarea, main input[type=text], main input[type=file], main input[type=search]"),
      function (field) { return field.value !== field.defaultValue; });
  }

  function done(wait) {
    var asked = wait.hasAttribute("data-learn-log-ask");
    if (typing()) {
      var see = document.querySelector("[data-learn-log-done]");
      if (see) see.hidden = false;
      return;
    }
    if (asked) history.replaceState(null, "", "#ask-last");
    location.reload();
  }

  document.addEventListener("click", function (event) {
    // The address is the page's own with another "#": following it would not load anything.
    if (!event.target.closest("[data-learn-log-reload]")) return;
    event.preventDefault();
    history.replaceState(null, "", "#ask-last");
    location.reload();
  });

  waits.forEach(function (wait) {
    var asked = wait.hasAttribute("data-learn-log-ask");
    var stage = wait.querySelector("[data-learn-log-stage]");
    function tick() {
      if (document.hidden) { setTimeout(tick, EVERY_MS); return; }
      fetch(wait.getAttribute("data-learn-log-state"), {headers: {"Accept": "application/json"}, credentials: "same-origin", cache: "no-store"})
        .then(function (response) { return response.ok ? response.json() : null; })
        .then(function (data) {
          if (data && !(asked ? data.asking : data.busy)) { done(wait); return; }
          if (data && stage && data.stage && stage.textContent !== data.stage) stage.textContent = data.stage;
          setTimeout(tick, EVERY_MS);
        })
        .catch(function () { setTimeout(tick, EVERY_MS); });
    }
    setTimeout(tick, EVERY_MS);
  });
})();
