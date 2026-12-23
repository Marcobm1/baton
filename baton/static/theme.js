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
    dress();
    paint();
  }
  document.querySelectorAll("[data-theme-choice]").forEach(function (b) {
    b.addEventListener("click", function () { apply(b.dataset.themeChoice); });
  });
  document.querySelectorAll("[data-theme-cycle]").forEach(function (b) {
    b.addEventListener("click", function () { apply(order[(order.indexOf(current()) + 1) % order.length]); });
  });
  // HX-30: Huo's colours, or black and white. Like the mode, a choice of this device. HX-93: two more sets,
  // and another one by night if he wants ("huo" is Huo's own there, and nothing is "the same as by day").
  var LOOKS = ["", "mono", "mist", "plum"], dusk = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)");
  function isDark() { var theme = current(); return theme === "dark" || (theme === "auto" && !!dusk && dusk.matches); }
  var worn = {};
  function kept(key) {
    if (worn[key] === undefined) {
      try { worn[key] = localStorage.getItem(key) || ""; } catch (e) { worn[key] = ""; /* silent: no storage, the usual ones */ }
      if (LOOKS.indexOf(worn[key]) < 0 && worn[key] !== "huo") worn[key] = "";
    }
    return worn[key];
  }
  function keep(key, name) { worn[key] = name; try { localStorage.setItem(key, name); } catch (e) { /* silent: this page only */ } }
  function wear() {
    var name = isDark() && kept("baton-look-dark") || kept("baton-look");
    if (name && name !== "huo") d.dataset.look = name; else delete d.dataset.look;
  }
  function paintLook() {
    document.querySelectorAll("[data-look-toggle]").forEach(function (b) {
      var now = d.dataset.look || "huo", label = b.dataset.labelPrefix + ": " + b.dataset["label" + now.charAt(0).toUpperCase() + now.slice(1)];
      b.setAttribute("aria-label", label);
      b.title = label;
      var text = b.querySelector("[data-look-label]");
      if (text) text.textContent = label;
    });
    document.querySelectorAll("[data-look-choice]").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.lookChoice === kept(b.dataset.lookNight === undefined ? "baton-look" : "baton-look-dark")));
    });
  }
  function dress() { wear(); paintLook(); paintThemeColor(current()); }
  // Without a word of when, it changes what he has in front: the ones of the night only if he told them apart.
  function applyLook(look, night) {
    if (night === undefined) night = isDark() && !!kept("baton-look-dark");
    keep(night ? "baton-look-dark" : "baton-look", look || (night ? "huo" : ""));
    dress();
  }
  document.querySelectorAll("[data-look-toggle]").forEach(function (b) {
    b.addEventListener("click", function () { applyLook(LOOKS[(LOOKS.indexOf(d.dataset.look || "") + 1) % LOOKS.length]); });
  });
  document.querySelectorAll("[data-look-choice]").forEach(function (b) {
    b.addEventListener("click", function () {
      if (b.dataset.lookNight === undefined) return applyLook(b.dataset.lookChoice, false);
      keep("baton-look-dark", b.dataset.lookChoice);
      dress();
    });
  });
  // HX-75: sizes, widths and letters of this device, as data-type-<key> on <html> (style.css). Each
  // one that is not the usual is in "baton-type"; base.html puts them there before the first paint.
  var TYPE = ["ui", "chat", "code", "wide", "lines", "font", "mono", "diff", "still", "contrast", "awake", "buzz"];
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
  if (dusk) dusk.addEventListener("change", dress);
  paint();
  paintLook();
  paintType();
  paintThemeColor(current());
  // TL-08: the Ctrl+K palette (static/workspace-jump.js) switches Paper and Night through this.
  window.HuoTheme = {
    apply: apply,
    look: function () { return d.dataset.look || ""; },
    applyLook: applyLook,
    LOOKS: LOOKS,
    dark: isDark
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
  // A press outside only closes it, as in any phone: it does not open what was under the finger. The other tabs do go.
  document.addEventListener("click", function (ev) {
    if (!more.open || more.contains(ev.target)) return;
    close(false);
    if (!ev.target.closest || !ev.target.closest(".tab-bar")) { ev.preventDefault(); ev.stopPropagation(); }
  }, true);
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
