// HX-55: one small menu for the scripts: under the button that opens it (above when there is no
// room), arrows and Escape, and the focus back on the button.
//   HuoMenu.open(button, "label", [{text, icon, run, danger, on, hint}, null for a line, ...])
(function () {
  "use strict";
  var box = null, from = null;
  function build() {
    box = document.createElement("div");
    box.className = "row-menu huo-menu";
    box.id = "row-menu";
    box.setAttribute("popover", "auto");
    box.setAttribute("role", "menu");
    document.body.appendChild(box);
    box.addEventListener("toggle", function (ev) {
      if (ev.newState !== "open") settle();
    });
    box.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {      // only the menu closes, not the drawer behind it
        ev.preventDefault();
        ev.stopPropagation();
        box.hidePopover();
        return;
      }
      var rows = Array.from(box.querySelectorAll("button")), at = rows.indexOf(document.activeElement);
      var to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: rows.length - 1 }[ev.key];
      if (to === undefined) return;
      ev.preventDefault();
      rows[(to + rows.length) % rows.length].focus();
    });
  }
  // The focus goes back to the button, unless what was chosen has taken it somewhere.
  function settle() {
    if (!from) return;
    var back = from;
    from = null;
    setTimeout(function () { if (!from) document.dispatchEvent(new Event("huo:menu-closed")); });      // after what was chosen has run
    back.setAttribute("aria-expanded", "false");
    if (back.isConnected && (document.activeElement === document.body || box.contains(document.activeElement))) back.focus({ preventScroll: true });
  }
  function open(button, label, items) {
    if (!box) build();
    if (from === button && box.matches(":popover-open")) { box.hidePopover(); return; }
    box.setAttribute("aria-label", label);
    box.replaceChildren.apply(box, items.map(function (it) {
      if (!it) { var line = document.createElement("hr"); line.className = "huo-menu-line"; return line; }
      var b = document.createElement("button");
      b.type = "button";
      b.tabIndex = -1;
      b.setAttribute("role", it.on === undefined ? "menuitem" : "menuitemcheckbox");
      if (it.on !== undefined) b.setAttribute("aria-checked", String(!!it.on));
      if (it.danger) b.className = "danger";
      if (window.HuoIcon && it.icon) b.appendChild(window.HuoIcon.el(it.icon));
      b.appendChild(document.createTextNode(it.text));
      if (it.hint) { var hint = document.createElement("small"); hint.textContent = it.hint; b.appendChild(hint); }
      if (it.on) b.appendChild(window.HuoIcon.el("check"));
      if (it.items) { b.setAttribute("aria-haspopup", "menu"); b.appendChild(window.HuoIcon.el("right")); }
      b.addEventListener("click", function () {
        var to = from;
        if (it.items) { from = null; box.hidePopover(); open(to, it.text, it.items); return; }
        box.hidePopover();
        settle();
        it.run();
      });
      return b;
    }));
    from = button;
    box.showPopover();
    button.setAttribute("aria-expanded", "true");
    var r = button.getBoundingClientRect(), h = box.offsetHeight, w = box.offsetWidth;
    var top = r.bottom + 4 + h > window.innerHeight - 8 ? r.top - h - 4 : r.bottom + 4;
    box.style.top = Math.max(8, top) + "px";
    box.style.left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + "px";
    var first = box.querySelector("button");
    if (first) first.focus({ preventScroll: true });
  }
  window.HuoMenu = { open: open, of: function (place) { return !!from && place.contains(from); }, isOpen: function () { return !!box && box.matches(":popover-open"); }, close: function () { if (box && box.matches(":popover-open")) box.hidePopover(); } };
})();
