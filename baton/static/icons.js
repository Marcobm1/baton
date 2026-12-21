// SVG icons for scripts, the same set as the icon() macro in base.html.
// Templates use the macro; scripts that build buttons on the fly use this, so
// no page mixes drawn icons with text symbols (✓ ✕ ☑ ↻ ...). A name used by
// both must keep the same paths: tests/test_design.py compares them.
//
//   HuoIcon.html("check")  -> '<svg class="icon inl" ...>...</svg>' (for innerHTML strings)
//   HuoIcon.el("x")        -> an <svg> element (for appendChild / replaceChildren)
(function () {
  var PATHS = {
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "more": '<circle cx="5.5" cy="12" r="1.3" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.3" fill="currentColor" stroke="none"/><circle cx="18.5" cy="12" r="1.3" fill="currentColor" stroke="none"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "warn": '<path d="M12 4l9 15.5H3z"/><path d="M12 10v4.5M12 17.2v.2"/>',
    "box": '<rect x="4.5" y="4.5" width="15" height="15" rx="3"/>',
    "box-on": '<rect x="4.5" y="4.5" width="15" height="15" rx="3"/><path d="M8 12.5l3 3 5-6"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "branch": '<circle cx="7" cy="5.5" r="2"/><circle cx="7" cy="18.5" r="2"/><circle cx="17" cy="8" r="2"/><path d="M7 7.5v9M17 10c0 4-10 2.5-10 6.5"/>',
    "sliders": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "left": '<path d="M15 6l-6 6 6 6"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c5 5 5 12 0 17M12 3.5c-5 5-5 12 0 17"/>',
    "camera": '<path d="M4 8h3.5L9 5.5h6L16.5 8H20v11H4z"/><circle cx="12" cy="13" r="3.3"/>',
    "keyboard": '<rect x="3" y="6.5" width="18" height="11" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M8.5 14h7"/>',
    "terminal": '<path d="M5 7l5 5-5 5M12.5 17H19"/>',
    "commit": '<circle cx="12" cy="12" r="3.5"/><path d="M2.5 12h6M15.5 12h6"/>',
    "push": '<path d="M12 20V9M7 13.5L12 8.5l5 5M5 4h14"/>',
    "pull": '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>',
    "pr": '<circle cx="6" cy="5.5" r="2"/><circle cx="6" cy="18.5" r="2"/><circle cx="18" cy="18.5" r="2"/><path d="M6 7.5v9M18 16.5V10a3.5 3.5 0 0 0-3.5-3.5H11M13.5 4L11 6.5 13.5 9"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    "reload": '<path d="M20 12a8 8 0 1 1-2.3-5.6"/><path d="M20 4v5h-5"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "up": '<path d="M6 14.5l6-6 6 6"/>',
    "right": '<path d="M9.5 6l6 6-6 6"/>',
    "clip": '<path d="M20 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.6-8.6a3.4 3.4 0 0 1 4.8 4.8l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/>',
    "compose": '<path d="M11.5 4.5H6a2 2 0 0 0-2 2V18a2 2 0 0 0 2 2h11.5a2 2 0 0 0 2-2v-5.5"/><path d="M18 3.7a1.8 1.8 0 0 1 2.4 2.4L12.5 14l-3.3.8.8-3.3z"/>',
    "filter": '<path d="M4 7h16M7 12h10M10 17h4"/>',
    "card": '<path d="M5.5 5h13a1.5 1.5 0 0 1 1.5 1.5v11a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5v-11A1.5 1.5 0 0 1 5.5 5z"/><path d="M8 9.5h8M8 12.5h8M8 15.5h4"/>',
    "drawer": '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M3.5 14.5h17"/>',
    "rightpanel": '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M14.5 4v16"/>',
    "send": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "pin": '<path d="M9 4h6l-1 6 3.5 3.5h-11L10 10z"/><path d="M12 13.5V20"/>',
    "archive": '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1"/><path d="M5 9v10h14V9M10 13h4"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5M10 10.5v5.5M14 10.5v5.5"/>',
    "unread": '<path d="M12.5 5.5H5a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1V13"/><circle cx="18.5" cy="6.5" r="2.5" fill="currentColor" stroke="none"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5v-2a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
    "quote": '<path d="M10 7H5v6h5zM10 13c0 2.5-1.5 4-4 4.5M19 7h-5v6h5zM19 13c0 2.5-1.5 4-4 4.5"/>',
    "person": '<circle cx="12" cy="8" r="3.5"/><path d="M5 19.5c.8-3.8 3.6-5.5 7-5.5s6.2 1.7 7 5.5"/>',
    "file": '<path d="M6 3.5h8l4 4v13H6z"/><path d="M14 3.5v4h4"/>',
    "folder": '<path d="M3.5 6.5a1 1 0 0 1 1-1h4.5l2 2.5h8.5a1 1 0 0 1 1 1v9.5a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/>',
    "lock": '<rect x="5.5" y="11" width="13" height="9" rx="1.5"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/>',
    "diff": '<path d="M6 3.5h8l4 4v13H6z"/><path d="M12 9v5M9.5 11.5h5M9.5 17h5"/>',
    "columns": '<rect x="3.5" y="5" width="17" height="14" rx="1.5"/><path d="M12 5v14"/>',
    "wrap": '<path d="M4 6h16M4 12h13a3 3 0 0 1 0 6h-4M4 18h5"/><path d="M15 16l-2 2 2 2"/>',
    "expand": '<path d="M7 9l5-5 5 5M7 15l5 5 5-5"/>',
    "maximize": '<path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5"/>',
    "at": '<circle cx="12" cy="12" r="3.5"/><path d="M15.5 12v1.5a2.5 2.5 0 0 0 5 0V12a8.5 8.5 0 1 0-3.5 6.9"/>',
    "panel": '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M14.5 5v14"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor" stroke="none"/>'
  };

  function html(name) {
    return '<svg class="icon inl" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none"' +
      ' stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' +
      (PATHS[name] || "") + "</svg>";
  }

  function el(name) {
    var box = document.createElement("span");
    box.innerHTML = html(name);   // fixed markup from PATHS above, never user text
    return box.firstChild;
  }

  window.HuoIcon = { html: html, el: el, names: Object.keys(PATHS) };
})();
