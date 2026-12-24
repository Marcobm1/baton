// The "Filters" button on /tasks (GN-109) and on the team's history (HX-133: [data-filters-box]). On a phone the search bar is pinned above the
// tab bar and the filter chips open above it; on desktop with active filters the chips show and
// the button is hidden by CSS. Without scripts the chips simply show (html:not(.js)).
//
// The open state is a class on <html> (html.filters-open), not on the bar: static/live.js
// replaces the page parts every few seconds, and the class survives that. After each
// swap ("baton:live") aria-expanded is written again.
(function () {
  "use strict";
  var root = document.documentElement;

  function sync() {
    var open = root.classList.contains("filters-open");
    Array.prototype.forEach.call(document.querySelectorAll("[data-filters-toggle]"), function (button) {
      button.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // GN-152: Android Back closes the chips (static/back.js).
  var back = window.BatonBack ? window.BatonBack.follow(function () { setOpen(false, true); }) : function () {};

  function setOpen(open, refocus) {
    root.classList.toggle("filters-open", open);
    back(open);
    sync();
    if (!open && refocus) {
      var button = document.querySelector("[data-filters-toggle]");
      if (button) button.focus();
    }
  }

  document.addEventListener("click", function (event) {
    var target = event.target;
    if (!(target instanceof Element)) return;
    if (target.closest("[data-filters-toggle]")) {
      setOpen(!root.classList.contains("filters-open"), false);
    } else if (root.classList.contains("filters-open") && !target.closest("#task-search-bar, [data-filters-box]")) {
      setOpen(false, false);           // a tap anywhere else closes the chips
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && root.classList.contains("filters-open")) setOpen(false, true);
  });

  document.addEventListener("baton:live", sync);
  sync();
})();
