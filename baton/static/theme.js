// Mode buttons (Auto / Paper / Night; "light" and "dark" in storage) and collapsible desktop sidebar rail.
// Choices are persisted in localStorage and applied before first paint in <head>.
(function () {
  var d = document.documentElement, order = ["auto", "light", "dark"];
  function current() { return d.dataset.theme || "auto"; }
  function themeName(btn, theme) {
    var key = "label" + theme.charAt(0).toUpperCase() + theme.slice(1);
    return btn.dataset[key] || theme;
  }
  function paint() {
    var theme = current();
    document.querySelectorAll("[data-theme-choice]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.themeChoice === theme));
    });
    document.querySelectorAll("[data-theme-cycle]").forEach(function (b) {
      b.dataset.current = theme;
      var prefix = b.dataset.labelPrefix || "Theme";
      var label = prefix + ": " + themeName(b, theme);
      b.setAttribute("aria-label", label);
      b.title = label;
      var text = b.querySelector("[data-theme-label]");
      if (text) text.textContent = label;
    });
  }
  // theme-color follows Huo's own choice, not just the system's (GN-147). The two
  // colours come from the page's own light and dark tags: Paper's and Night's bar (DS-02).
  var COLORS = {};
  document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) {
    var media = m.getAttribute("media") || "";
    if (/light/.test(media)) COLORS.light = m.getAttribute("content");
    else if (/dark/.test(media)) COLORS.dark = m.getAttribute("content");
  });
  function paintThemeColor(theme) {
    if (d.dataset.look) {      // the other colours: ask the page, which has them in one place
      var bar = getComputedStyle(d).getPropertyValue("--bar").trim();
      document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) {
        if (!m.dataset.media) m.dataset.media = m.getAttribute("media") || "";
        if (!m.dataset.color) m.dataset.color = m.getAttribute("content") || "";
        m.setAttribute("media", "all");
        m.setAttribute("content", bar);
      });
      return;
    }
    document.querySelectorAll('meta[name="theme-color"]').forEach(function (m) {
      if (!m.dataset.media) m.dataset.media = m.getAttribute("media") || "";
      if (!m.dataset.color) m.dataset.color = m.getAttribute("content") || "";
      if (COLORS[theme]) { m.setAttribute("media", "all"); m.setAttribute("content", COLORS[theme]); }
      else { m.setAttribute("media", m.dataset.media); m.setAttribute("content", m.dataset.color); }
    });
  }
  function apply(theme) {
    if (theme === "auto") delete d.dataset.theme; else d.dataset.theme = theme;
    try { localStorage.setItem("baton-theme", theme); } catch (e) {}
    paintThemeColor(theme);
    paint();
  }
  document.querySelectorAll("[data-theme-choice]").forEach(function (b) {
    b.addEventListener("click", function () { apply(b.dataset.themeChoice); });
  });
  document.querySelectorAll("[data-theme-cycle]").forEach(function (b) {
    b.addEventListener("click", function () { apply(order[(order.indexOf(current()) + 1) % order.length]); });
  });
  // HX-30: Huo's colours, or black and white. Like the mode, a choice of this device.
  function paintLook() {
    document.querySelectorAll("[data-look-toggle]").forEach(function (b) {
      var label = b.dataset.labelPrefix + ": " + (d.dataset.look ? b.dataset.labelMono : b.dataset.labelHuo);
      b.setAttribute("aria-label", label);
      b.title = label;
      var text = b.querySelector("[data-look-label]");
      if (text) text.textContent = label;
    });
    document.querySelectorAll("[data-look-choice]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.lookChoice === (d.dataset.look || "")));
    });
  }
  function applyLook(look) {
    if (look === "mono") d.dataset.look = "mono"; else delete d.dataset.look;
    try { localStorage.setItem("baton-look", look === "mono" ? "mono" : ""); } catch (e) { /* silent: this page only */ }
    paintLook();
    paintThemeColor(current());
  }
  document.querySelectorAll("[data-look-toggle]").forEach(function (b) {
    b.addEventListener("click", function () { applyLook(d.dataset.look ? "" : "mono"); });
  });
  document.querySelectorAll("[data-look-choice]").forEach(function (b) {
    b.addEventListener("click", function () { applyLook(b.dataset.lookChoice); });
  });
  // HX-75: sizes, widths and letters of this device, as data-type-<key> on <html> (style.css). Each
  // one that is not the usual is in "baton-type"; base.html puts them there before the first paint.
  var TYPE = ["ui", "chat", "code", "wide", "lines", "font", "mono", "diff", "still", "awake", "buzz"];
  function nameOf(key) { return "type" + key.charAt(0).toUpperCase() + key.slice(1); }
  function type() {
    var out = {};
    TYPE.forEach(function (key) { if (d.dataset[nameOf(key)]) out[key] = d.dataset[nameOf(key)]; });
    return out;
  }
  function paintType() {
    var now = type();
    document.querySelectorAll("[data-type-key]").forEach(function (b) {
      b.setAttribute("aria-pressed", String((now[b.dataset.typeKey] || "") === b.dataset.typeValue));
    });
    document.querySelectorAll("[data-type-reset]").forEach(function (b) { b.hidden = !Object.keys(now).length; });
  }
  function applyType(key, value) {
    if (key === null) TYPE.forEach(function (one) { delete d.dataset[nameOf(one)]; });
    else if (value) d.dataset[nameOf(key)] = value;
    else delete d.dataset[nameOf(key)];
    try { localStorage.setItem("baton-type", JSON.stringify(type())); } catch (e) { /* silent: this page only */ }
    paintType();
    window.dispatchEvent(new Event("resize"));      // what measures itself (the composer, a terminal) does it again
  }
  document.querySelectorAll("[data-type-key]").forEach(function (b) {
    b.addEventListener("click", function () { applyType(b.dataset.typeKey, b.dataset.typeValue); });
  });
  document.querySelectorAll("[data-type-reset]").forEach(function (b) { b.addEventListener("click", function () { applyType(null); }); });
  if (window.matchMedia) window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { paintThemeColor(current()); });
  paint();
  paintLook();
  paintType();
  paintThemeColor(current());
  // TL-08: the Ctrl+K palette (static/workspace-jump.js) switches Paper and Night through this.
  window.HuoTheme = {
    apply: apply,
    look: function () { return d.dataset.look || ""; },
    applyLook: applyLook,
    dark: function () {
      var theme = current();
      return theme === "dark" || (theme === "auto" && !!window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches);
    }
  };

  // Pulsing dots pause while the tab is hidden.
  function markHidden() { if (document.hidden) d.setAttribute("data-tab-hidden", ""); else d.removeAttribute("data-tab-hidden"); }
  document.addEventListener("visibilitychange", markHidden);
  markHidden();

  // Scope to the global navigation rail so /chat's history drawer toggle stays independent.
  var railToggles = Array.from(document.querySelectorAll(".sidebar [data-sidebar-toggle]"));
  function isCollapsed() { return d.dataset.sidebar === "collapsed"; }
  function paintSidebar() {
    var collapsed = isCollapsed();
    railToggles.forEach(function (b) {
      var label = collapsed ? (b.dataset.labelExpand || "Expand sidebar") : (b.dataset.labelCollapse || "Collapse sidebar");
      b.setAttribute("aria-expanded", String(!collapsed));
      b.setAttribute("aria-label", label);
      b.title = label;
    });
  }
  railToggles.forEach(function (b) {
    b.addEventListener("click", function () {
      var next = isCollapsed() ? "expanded" : "collapsed";
      d.dataset.sidebar = next;
      try { localStorage.setItem("baton-sidebar", next); } catch (e) {}
      paintSidebar();
    });
  });
  paintSidebar();

  var activeTab = document.querySelector('.tab-bar a[aria-current="page"]');
  if (activeTab && typeof activeTab.scrollIntoView === "function") {
    try { activeTab.scrollIntoView({ inline: "center", block: "nearest" }); } catch (e) {}
  }
})();

// Phone "More" menu: sync aria-expanded, keyboard arrow navigation, and return focus on Escape.
(function () {
  var more = document.querySelector("[data-tab-more]");
  if (!more) return;
  var summary = more.querySelector("summary");
  var sheet = more.querySelector(".tab-more-sheet");
  function items() {
    return sheet ? Array.from(sheet.querySelectorAll('a[href], button:not(:disabled)')) : [];
  }
  // GN-152: Android Back closes the sheet (static/back.js).
  var back = window.BatonBack ? window.BatonBack.follow(function () { close(false); }) : function () {};
  function sync() {
    if (summary) summary.setAttribute("aria-expanded", String(!!more.open));
    back(!!more.open);
  }
  function close(restoreFocus) {
    if (!more.open) return;
    more.open = false;
    sync();
    if (restoreFocus && summary) summary.focus();
  }
  more.addEventListener("toggle", sync);
  sync();
  if (summary) {
    summary.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        ev.stopPropagation();
        if (!more.open) { more.open = true; sync(); }
        var list = items();
        if (list.length) list[ev.key === "ArrowUp" ? list.length - 1 : 0].focus();
      }
    });
  }
  more.addEventListener("keydown", function (ev) {
    if (!more.open) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      ev.stopPropagation();
      close(true);
      return;
    }
    var list = items();
    if (!list.length) return;
    var idx = list.indexOf(document.activeElement);
    if (ev.key === "ArrowDown") {
      ev.preventDefault();
      list[(idx + 1) % list.length].focus();
    } else if (ev.key === "ArrowUp") {
      ev.preventDefault();
      list[(idx <= 0 ? list.length : idx) - 1].focus();
    } else if (ev.key === "Home") {
      ev.preventDefault();
      list[0].focus();
    } else if (ev.key === "End") {
      ev.preventDefault();
      list[list.length - 1].focus();
    }
  });
  document.addEventListener("click", function (ev) { if (more.open && !more.contains(ev.target)) close(false); });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && more.open && !ev.defaultPrevented) {
      ev.preventDefault();
      close(true);
    }
  });
})();


// Native status picker on small screens. Keep the links until this listener exists.
(function () {
  var filter = document.querySelector("#projects .project-filter");
  if (!filter) return;
  filter.addEventListener("change", function () {
    location.assign(filter.value === "all" ? "/" : "/?status=" + encodeURIComponent(filter.value));
  });
  filter.hidden = false;
})();
