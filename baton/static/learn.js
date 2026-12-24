// Learn section (LE-03, docs/learning.md): glossary popovers and the library filter.
//
// Glossary popovers. A term in the text ([[id]]) is a link to its library page, so it
// works without scripts. Here it becomes a button that opens one popover: the name in
// the course's language, the other name, the definition and the related terms. On a
// wide screen the popover sits next to the term; below 900 px it is a bottom sheet.
// One at a time; Escape (and Android Back, through BatonBack) closes it and gives the
// focus back to the term. The page sends only its own terms, as JSON in
// #learn-terms; every text goes in with textContent, never as HTML.
//
// Checks (LE-04). A check is a form that works without scripts (the server answers
// with the part again, this check graded). Here it is sent in the background as
// JSON with the X-Baton-CSRF header, and the block the server graded replaces the
// form: the answer and the explanation only exist after he answers. That block is
// the same HTML the no-script page shows, escaped by the server's renderer, so it
// goes in as HTML; its glossary terms come with it and get popovers. "Try again"
// brings the empty form back.
//
// Library filter. The list's GET form works without scripts. Here it filters as you
// type: every word must be in the row's data-search (already lower case without
// accents, made by learn_pages.search_text) and each select must match its data-f-*.
//
// Widgets (LE-05, docs/learning.md#security). A widget is an <iframe
// sandbox="allow-scripts"> without allow-same-origin: it runs with an opaque origin
// and its file's CSP blocks every request, so its one way out is postMessage. The
// page accepts one shape, {type: "learn-widget-height", height}, only from one of
// its own widget frames, and clamps the number. The frame gets ?theme=light|dark,
// the theme the page shows; a change of theme loads it again in the new one.
//
// Answers (LE-08). Sending an answer is a plain form; the server stores it and
// starts the correction. While an attempt is being corrected its block asks the
// server every few seconds and, once the correction is there (or it waits again),
// is drawn again from the HTML the server renders. Without scripts, reloading the
// page shows the same.
//
// Reading (LE-14, docs/learn-redesign.md). On a phone a term opens as a bottom sheet
// that keeps the focus (Tab goes round it; Escape, a tap outside and Android Back close
// it and give the focus back to the term); on a wide reading screen its card opens in
// the side rail, else next to the term. The card links to the glossary and adds the
// term to the review queue. Code blocks copy their code. On a part: the 3 px read line
// follows the scroll; the position inside the part is sent while he reads (only after
// his own scrolling) and, when he comes back, offered, never jumped to; focus mode
// leaves only the text and the line; his notes are sent in the background.
//
// Runnable blocks (LE-07, docs/learning.md). A python run block names itself by its
// position and the hash of its code; the code is never sent. The page asks once whether
// the sandbox is ready: if it is, Run shows; if not, the reason shows and Copy stays
// (and, when the image is missing or out of date, a button builds it: only on a press).
// One run at a time. The result is the block the server drew, with the output escaped
// there; every message from the server goes in with textContent.
(function () {
  "use strict";

  var PHONE = window.matchMedia("(max-width: 899.98px)");
  var RAIL = window.matchMedia("(min-width: 1200px)");     // LE-14: the reading screen's side rail is beside the text

  function csrf() {
    var meta = document.querySelector('meta[name="huo-csrf"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function fold(text) {
    return String(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  // --- glossary popovers --------------------------------------------------------

  function setupTerms() {
    var source = document.getElementById("learn-terms");
    var data = {};
    if (source) {
      try {
        data = JSON.parse(source.textContent);
      } catch (err) {
        console.warn("Learn: glossary data unreadable", err && err.name);
      }
    }
    var terms = data.terms || {};
    var t = data.t || {};
    var langs = data.lang || ["", ""];
    var addUrl = data.add || "";
    var added = {};                      // terms added to review while this page is open
    // LE-14: on a wide reading screen the card opens in the side rail, under the terms.
    var slot = document.querySelector("[data-learn-term-slot]");

    var pop = document.createElement("div");
    pop.className = "learn-pop";
    pop.id = "learn-pop";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-labelledby", "learn-pop-title");
    pop.tabIndex = -1;
    pop.hidden = true;
    document.body.appendChild(pop);

    var opener = null;
    var shown = "";
    var back = window.BatonBack ? window.BatonBack.follow(function () { close(true); }) : function () {};

    function el(tag, className, text) {
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text) node.textContent = text;
      return node;
    }

    function mode() {
      if (PHONE.matches) return "sheet";
      var covered = document.documentElement.classList.contains("learn-helping");      // LE-24: the helper is on the rail
      if (slot && RAIL.matches && !covered && slot.getClientRects().length) return "docked";
      return "pop";
    }

    function addButton(id) {
      if (added[id]) return el("span", "learn-pop-added", t.added || "In your review");
      var button = el("button", "learn-pop-add", t.add || "Add to review");
      button.type = "button";
      button.addEventListener("click", function () {
        button.disabled = true;
        fetch(addUrl, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf(), "Accept": "application/json" },
          body: JSON.stringify({ term: id })
        }).then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          added[id] = true;
          // LE-15: the card keeps a quiet state; the short notice (learn-shell.js) says it happened.
          var done = el("span", "learn-pop-added", t.added || "In your review");
          button.replaceWith(done);
          if (window.LearnNotice && t.notice) window.LearnNotice.show(t.notice.replace("%s", (terms[id] || {}).name || id));
          if (pop.contains(document.activeElement) || document.activeElement === document.body) pop.focus({preventScroll: true});
        }).catch(function (err) {
          console.warn("Learn: term not added to review", err && err.message);
          button.disabled = false;
          button.textContent = t.failed || "Try again";
        });
      });
      return button;
    }

    function fill(term, id) {
      pop.textContent = "";
      var head = el("div", "learn-pop-head");
      var names = el("div", "learn-pop-names");
      var title = el("p", "learn-pop-title", term.name);
      title.id = "learn-pop-title";
      if (langs[0]) title.lang = langs[0];
      names.appendChild(title);
      if (term.other) {
        var other = el("p", "learn-pop-other", term.other);
        if (langs[1]) other.lang = langs[1];
        names.appendChild(other);
      }
      var shut = el("button", "learn-pop-close");
      shut.type = "button";
      shut.setAttribute("aria-label", t.close || "Close");
      if (window.HuoIcon) shut.appendChild(window.HuoIcon.el("x"));
      else shut.textContent = t.close || "Close";
      shut.addEventListener("click", function () { close(true); });
      head.appendChild(names);
      head.appendChild(shut);
      pop.appendChild(head);
      if (term.def) pop.appendChild(el("p", "learn-pop-def", term.def));
      if (term.see && term.see.length) {
        var related = el("p", "learn-pop-see");
        related.appendChild(el("span", "learn-pop-label", (t.related || "Related") + ": "));
        term.see.forEach(function (item, i) {
          if (i) related.appendChild(document.createTextNode(", "));
          var link = el("a", "", item.name);
          link.href = item.url;
          related.appendChild(link);
        });
        pop.appendChild(related);
      }
      var links = el("p", "learn-pop-links");
      var more = el("a", "learn-pop-more", t.open || "See in the glossary");
      more.href = term.url;
      links.appendChild(more);
      if (addUrl) links.appendChild(addButton(id));
      pop.appendChild(links);
    }

    function place(term) {
      pop.style.left = pop.style.top = "";
      if (shown !== "pop") return;             // the sheet is placed by learn.css, the docked card by the rail
      var r = term.getBoundingClientRect();
      var w = pop.offsetWidth, h = pop.offsetHeight, gap = 6, edge = 8;
      var left = Math.min(Math.max(edge, r.left), window.innerWidth - w - edge);
      var top = r.bottom + gap;
      if (top + h > window.innerHeight - edge && r.top - gap - h >= edge) top = r.top - gap - h;
      pop.style.left = Math.round(left + window.scrollX) + "px";
      pop.style.top = Math.round(top + window.scrollY) + "px";
    }

    // Where the card is drawn: a sheet on a phone (modal: the focus stays in it), in the
    // rail on a wide reading screen, else next to the term.
    function present(term) {
      shown = mode();
      // LE-24: a term in the helper's reply, on a phone: the sheet opens inside its modal panel.
      var home = shown === "docked" ? slot : (shown === "sheet" && term.closest("dialog[open]")) || document.body;
      if (pop.parentNode !== home) home.appendChild(pop);
      pop.classList.toggle("is-sheet", shown === "sheet");
      pop.classList.toggle("is-docked", shown === "docked");
      if (shown === "sheet") pop.setAttribute("aria-modal", "true");
      else pop.removeAttribute("aria-modal");
      place(term);
    }

    function open(term) {
      var id = term.getAttribute("data-term");
      var entry = terms[id];
      if (!entry) return false;
      if (opener && opener !== term) opener.setAttribute("aria-expanded", "false");
      opener = term;
      fill(entry, id);
      pop.hidden = false;
      present(term);
      if (shown === "sheet") {
        // The sheet must not hide the term it explains: scroll it up above the sheet.
        var covered = term.getBoundingClientRect().bottom - (window.innerHeight - pop.offsetHeight) + 12;
        if (covered > 0) window.scrollBy(0, covered);
      }
      term.setAttribute("aria-expanded", "true");
      pop.focus({preventScroll: true});
      back(true);
      return true;
    }

    function close(returnFocus) {
      if (pop.hidden) return;
      pop.hidden = true;
      back(false);
      var was = opener;
      opener = null;
      if (was) {
        was.setAttribute("aria-expanded", "false");
        if (returnFocus) was.focus({preventScroll: shown !== "pop"});
      }
    }

    function bind(root) {
      var links = root.querySelectorAll("a.learn-ref-term[data-term]");
      Array.prototype.forEach.call(links, bindTerm);
    }

    // Terms that arrive later (a graded check's explanation): {lang, terms, t}.
    function add(more) {
      if (!more) return;
      Object.keys(more.terms || {}).forEach(function (id) { terms[id] = more.terms[id]; });
      if (more.t && !t.close) t = more.t;
      if (more.lang && !langs[0]) langs = more.lang;
      if (more.add && !addUrl) addUrl = more.add;
    }

    window.LearnTerms = { add: add, bind: bind, close: close, isOpen: function () { return !pop.hidden; } };

    function bindTerm(term) {
      if (term.hasAttribute("aria-haspopup")) return;         // already a button
      if (!terms[term.getAttribute("data-term")]) return;    // no data: stays a plain link
      term.setAttribute("role", "button");
      term.setAttribute("aria-haspopup", "dialog");
      term.setAttribute("aria-expanded", "false");
      term.setAttribute("aria-controls", "learn-pop");
      term.addEventListener("click", function (event) {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;   // a new tab: the library page
        event.preventDefault();
        if (opener === term) close(false);
        else open(term);
      });
      // A link answers Enter by itself; a button also answers Space.
      term.addEventListener("keydown", function (event) {
        if (event.key === " " || event.key === "Spacebar") {
          event.preventDefault();
          if (opener === term) close(true);
          else open(term);
        }
      });
    }

    bind(document);

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !pop.hidden) {
        event.preventDefault();
        close(true);
      }
    });
    // The sheet keeps the focus: Tab and Shift+Tab go round its own controls.
    pop.addEventListener("keydown", function (event) {
      if (event.key !== "Tab" || shown !== "sheet") return;
      var items = Array.prototype.filter.call(pop.querySelectorAll("a[href], button:not([disabled])"),
                                              function (node) { return node.getClientRects().length; });
      if (!items.length) { event.preventDefault(); return; }
      var first = items[0], last = items[items.length - 1], now = document.activeElement;
      if (event.shiftKey && (now === first || now === pop)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && now === last) { event.preventDefault(); first.focus(); }
    });
    // A tap or click anywhere else closes it (the sheet gives the focus back to its term);
    // so does the focus leaving the popover or the rail card by Tab.
    document.addEventListener("pointerdown", function (event) {
      if (pop.hidden || pop.contains(event.target) || (opener && opener.contains(event.target))) return;
      var was = opener, sheet = shown === "sheet";
      close(sheet);
      if (!sheet || !was) return;
      // The tap's own click comes after this and moves the focus to what was tapped (the
      // page itself, for plain text): give it back to the term, unless the tap opened
      // something else or landed on a control.
      var refocus = function () {
        var now = document.activeElement;
        var control = "a[href], button, input, select, textarea, summary, iframe, [contenteditable]";
        if (pop.hidden && (!now || !now.matches(control))) was.focus({preventScroll: true});
      };
      document.addEventListener("click", function once() {
        document.removeEventListener("click", once, true);
        setTimeout(refocus, 0);
      }, true);
    });
    pop.addEventListener("focusout", function (event) {
      var next = event.relatedTarget;
      if (!next || pop.contains(next) || next === opener) return;
      if (shown === "sheet") { pop.focus({preventScroll: true}); return; }
      close(false);
    });
    window.addEventListener("resize", function () {
      if (pop.hidden || !opener) return;
      present(opener);
    });
  }

  // --- today's session (LE-20) -----------------------------------------------------------

  // Keys while the focus is inside the question: 1 to 9 choose an option, Enter checks it
  // (the form's own behaviour) and, once graded, goes on. On a term, Enter turns the card
  // over and 1 or 2 marks it. Without scripts it is a plain form.
  function setupSession() {
    var page = document.querySelector("[data-learn-session]");
    var card = page && page.querySelector(".learn-check");
    if (!card) return;
    var back = card.querySelector("details");
    var options = card.querySelectorAll('input[name="choice"], .learn-card-marks button');
    var next = card.querySelector("[data-learn-next]");
    var verdict = card.querySelector(".learn-verdict");
    if (options.length) page.classList.add("has-keys");
    if (verdict) {
      verdict.focus({ preventScroll: true });
      var box = verdict.getBoundingClientRect();
      if (box.bottom > window.innerHeight * 0.75) verdict.scrollIntoView({ block: "center" });
    } else {
      card.setAttribute("tabindex", "-1");
      card.focus({ preventScroll: true });
    }
    card.addEventListener("keydown", function (event) {
      if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
      if (/^[1-9]$/.test(event.key) && options[event.key - 1] && (!back || back.open)) {
        event.preventDefault();
        options[event.key - 1].focus();
        options[event.key - 1].click();
      } else if (event.key === "Enter" && !event.target.closest("a, button, summary, input")) {
        if (next) next.click();
        else if (back) back.open = true;
      }
    });
  }

  // --- checks (LE-04) ------------------------------------------------------------------

  function setupChecks() {
    var meta = document.querySelector('meta[name="huo-csrf"]');
    var csrf = meta ? meta.getAttribute("content") : "";

    function fail(form, text) {
      var error = form.querySelector(".learn-check-error");
      if (!error) return;
      error.textContent = text || "";
      error.hidden = !text;
    }

    function attach(form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var chosen = Array.prototype.map.call(form.querySelectorAll('input[name="choice"]:checked'),
                                              function (input) { return Number(input.value); });
        if (!chosen.length) {
          fail(form, form.getAttribute("data-msg-choose"));
          return;
        }
        fail(form, "");
        var button = form.querySelector('button[type="submit"]');
        if (button) button.disabled = true;
        fetch(form.action, {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-Baton-CSRF": csrf, "Accept": "application/json" },
          body: JSON.stringify({ chosen: chosen })
        }).then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        }).then(function (data) {
          var section = form.closest(".learn-check");
          var holder = document.createElement("div");
          holder.innerHTML = data.html;
          var graded = holder.firstElementChild;
          if (!section || !graded) throw new Error("no graded block");
          section.replaceWith(graded);
          if (window.LearnTerms) {
            window.LearnTerms.add(data.terms);
            window.LearnTerms.bind(graded);
          }
          var again = graded.querySelector("[data-learn-again]");
          if (again) {
            again.setAttribute("role", "button");
            again.addEventListener("click", function (ev) {
              if (ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button) return;
              ev.preventDefault();
              form.reset();
              if (button) button.disabled = false;
              graded.replaceWith(section);
              var first = section.querySelector('input[name="choice"]');
              if (first) first.focus();
            });
          }
          var verdict = graded.querySelector(".learn-verdict");
          if (verdict) verdict.focus({ preventScroll: true });
        }).catch(function (err) {
          console.warn("Learn: check not sent", err && err.message);
          if (button) button.disabled = false;
          fail(form, form.getAttribute("data-msg-failed"));
        });
      });
    }

    Array.prototype.forEach.call(document.querySelectorAll("form[data-learn-check]"), attach);
  }

  // --- library filter -------------------------------------------------------------

  function setupFilter() {
    var form = document.querySelector("[data-learn-filter]");
    if (!form) return;
    var rawRows = Array.prototype.slice.call(document.querySelectorAll(".learn-lib-row"));
    var count = document.querySelector("[data-learn-count]");
    var none = document.querySelector("[data-learn-none]");
    var input = form.querySelector('input[name="q"]');
    var selects = Array.prototype.slice.call(form.querySelectorAll("select"));
    var submit = form.querySelector("[data-learn-filter-submit]");
    if (submit) submit.hidden = true;
    var selectNames = selects.map(function (s) { return s.name; });
    var groups = Array.prototype.slice.call(document.querySelectorAll("[data-learn-group]")).map(function (el) {
      var isDetails = el.tagName === "DETAILS";
      var hasActiveInitial = !!(input.value.trim() || selects.some(function (s) { return !!s.value; }));
      var group = {
        el: el,
        isDetails: isDetails,
        countEl: el.querySelector("[data-learn-group-count]"),
        userOpened: isDetails ? (el.open && !hasActiveInitial) : true
      };
      if (isDetails) {
        el.addEventListener("toggle", function () {
          var active = !!(input.value.trim() || selects.some(function (s) { return !!s.value; }));
          if (!active) group.userOpened = el.open;
        });
      }
      return group;
    });
    var rows = rawRows.map(function (row) {
      var facets = {};
      for (var j = 0; j < selectNames.length; j++) {
        facets[selectNames[j]] = row.getAttribute("data-f-" + selectNames[j]) || "";
      }
      var groupEl = row.closest("[data-learn-group]");
      var groupIdx = -1;
      for (var g = 0; g < groups.length; g++) {
        if (groups[g].el === groupEl) { groupIdx = g; break; }
      }
      return { el: row, search: row.getAttribute("data-search") || "", facets: facets, groupIdx: groupIdx };
    });
    var countText = count ? (count.getAttribute("data-text") || "%s / %s") : "";
    var action = form.getAttribute("action") || "";
    var lastUrl = location.pathname + location.search;

    function keeps(item, words) {
      var haystack = item.search;
      for (var i = 0; i < words.length; i++) {
        if (haystack.indexOf(words[i]) < 0) return false;
      }
      for (var j = 0; j < selects.length; j++) {
        var wanted = selects[j].value;
        if (!wanted) continue;
        var name = selectNames[j];
        var have = item.facets[name];
        if (name === "challenge_day" && wanted === "yes") {
          if (!have) return false;
        } else if (have !== wanted) {
          return false;
        }
      }
      return true;
    }

    function apply() {
      var words = fold(input.value).split(/\s+/).filter(Boolean);
      var active = words.length > 0 || selects.some(function (s) { return !!s.value; });
      var shown = 0;
      var groupShown = groups.map(function () { return 0; });
      for (var i = 0; i < rows.length; i++) {
        var item = rows[i];
        var keep = keeps(item, words);
        if (item.el.hidden === keep) item.el.hidden = !keep;
        if (keep) {
          shown += 1;
          if (item.groupIdx >= 0) groupShown[item.groupIdx] += 1;
        }
      }
      for (var g = 0; g < groups.length; g++) {
        var grp = groups[g];
        var n = groupShown[g];
        grp.el.hidden = n === 0;
        if (grp.countEl) grp.countEl.textContent = String(n);
        if (grp.isDetails) {
          grp.el.open = active ? n > 0 : grp.userOpened;
        }
      }
      if (count) count.textContent = countText.replace("%s", shown).replace("%s", rows.length);
      if (none) none.hidden = shown > 0;
      // The address keeps the filter, so Back and a reload show the same list.
      var params = new URLSearchParams();
      if (input.value.trim()) params.set("q", input.value.trim());
      selects.forEach(function (select) { if (select.value) params.set(select.name, select.value); });
      var query = params.toString();
      var nextUrl = action + (query ? "?" + query : "");
      if (nextUrl !== lastUrl) {
        lastUrl = nextUrl;
        history.replaceState(history.state, "", nextUrl);
      }
    }

    input.addEventListener("input", apply);
    selects.forEach(function (select) { select.addEventListener("change", apply); });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      apply();
    });
  }

  // --- widgets (LE-05) --------------------------------------------------------------

  // Same numbers as learn_widgets.MIN_HEIGHT and MAX_HEIGHT (a browser test holds them).
  var WIDGET_MIN = 80;
  var WIDGET_MAX = 3000;

  function pageTheme() {
    var chosen = document.documentElement.dataset.theme;
    if (chosen === "light" || chosen === "dark") return chosen;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  // The height in a well-formed message, clamped; null for anything else.
  function widgetHeight(data) {
    if (!data || typeof data !== "object" || Array.isArray(data)) return null;
    var keys = Object.keys(data);
    if (keys.length !== 2 || data.type !== "learn-widget-height" || keys.indexOf("height") < 0) return null;
    if (typeof data.height !== "number" || !isFinite(data.height)) return null;
    return Math.min(WIDGET_MAX, Math.max(WIDGET_MIN, Math.ceil(data.height)));
  }

  function setupWidgets() {
    var frames = Array.prototype.slice.call(document.querySelectorAll("iframe[data-learn-widget]"));
    if (!frames.length) return;
    var theme = "";
    function load() {
      var now = pageTheme();
      if (now === theme) return;
      theme = now;
      frames.forEach(function (frame) {
        frame.src = frame.getAttribute("data-src") + "?theme=" + now;
      });
    }
    load();
    // The theme button sets data-theme on <html>; "auto" follows the system.
    new MutationObserver(load).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
    var system = window.matchMedia("(prefers-color-scheme: dark)");
    if (system.addEventListener) system.addEventListener("change", load);

    window.addEventListener("message", function (event) {
      var frame = null;
      for (var i = 0; i < frames.length; i++) {
        if (event.source && frames[i].contentWindow === event.source) { frame = frames[i]; break; }
      }
      // A sandboxed frame's origin is opaque: the browser writes it as "null".
      if (!frame || event.origin !== "null") return;
      var height = widgetHeight(event.data);
      if (height !== null) frame.style.height = height + "px";
    });
  }

  // --- answers being corrected (LE-08) ------------------------------------------------

  var ANSWER_POLL_MS = 5000;
  var ANSWER_POLL_FOR_MS = 15 * 60 * 1000;

  function setupAnswers() {
    var started = Date.now();
    function watch(block) {
      var url = block.getAttribute("data-learn-answers");
      function tick() {
        if (!document.body.contains(block) || Date.now() - started > ANSWER_POLL_FOR_MS) return;
        if (document.hidden) { setTimeout(tick, ANSWER_POLL_MS); return; }
        fetch(url, {headers: {"Accept": "application/json"}, credentials: "same-origin", cache: "no-store"})
          .then(function (response) { return response.ok ? response.json() : null; })
          .then(function (data) {
            if (!data || data.correcting || typeof data.html !== "string") { setTimeout(tick, ANSWER_POLL_MS); return; }
            var holder = document.createElement("div");
            holder.innerHTML = data.html;       // rendered and escaped by the server, like a graded check
            var fresh = holder.querySelector("section.learn-answers");
            if (fresh) block.replaceWith(fresh);
          })
          .catch(function () { setTimeout(tick, ANSWER_POLL_MS); });
      }
      setTimeout(tick, ANSWER_POLL_MS);
    }
    Array.prototype.forEach.call(document.querySelectorAll("section.learn-answers[data-learn-correcting]"), watch);
  }

  // --- code blocks (LE-14): Copy -----------------------------------------------------

  function setupCopy() {
    document.addEventListener("click", function (event) {
      var button = event.target.closest ? event.target.closest("[data-learn-copy]") : null;
      if (!button) return;
      var box = button.closest(".learn-codeblock");
      var code = box ? box.querySelector("pre code") : null;
      if (!code) return;
      if (window.BatonNotify) window.BatonNotify.copyAndTell(code.textContent);
      else if (navigator.clipboard) navigator.clipboard.writeText(code.textContent).catch(function (err) {
        console.warn("Learn: code not copied", err && err.name);
      });
    });
  }

  // --- runnable blocks (LE-07) ---------------------------------------------------------

  function setupRuns() {
    var blocks = Array.prototype.slice.call(document.querySelectorAll("[data-learn-run]"));
    if (!blocks.length) return;
    var statusUrl = blocks[0].getAttribute("data-run-status");
    var running = false;
    var buildUrl = statusUrl.replace(/\/status$/, "/build");

    function post(url, body) {
      return fetch(url, {
        method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf(), "Accept": "application/json"},
        body: JSON.stringify(body || {})
      }).then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          return {ok: response.ok, status: response.status, data: data};
        });
      });
    }

    function note(block, text, build) {
      var box = block.querySelector("[data-learn-run-note]");
      if (!box) return;
      box.textContent = text || "";
      if (build) {
        var button = document.createElement("button");
        button.type = "button";
        button.className = "learn-run-build";
        button.textContent = block.getAttribute("data-msg-build");
        button.addEventListener("click", startBuild);
        box.appendChild(document.createTextNode(" "));
        box.appendChild(button);
      }
      box.hidden = !text;
    }

    function show(state) {
      blocks.forEach(function (block) {
        var go = block.querySelector("[data-learn-run-go]");
        if (go) {
          go.hidden = !state.ready;
          go.disabled = running;
        }
        note(block, state.ready ? "" : state.message, !state.ready && state.can_build);
      });
      if (state.building) setTimeout(ask, 5000);
    }

    function ask() {
      fetch(statusUrl, {credentials: "same-origin", headers: {"Accept": "application/json"}})
        .then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          return response.json();
        })
        .then(show)
        .catch(function (err) { console.warn("Learn: run status not read", err && err.message); });
    }

    function startBuild(event) {
      event.target.disabled = true;
      post(buildUrl).then(function (reply) {
        if (reply.ok) show(reply.data);
        else show({ready: false, message: reply.data.error || "", can_build: false});
      }).catch(function (err) {
        console.warn("Learn: build not started", err && err.message);
        event.target.disabled = false;
      });
    }

    function setRunning(on) {
      running = on;
      blocks.forEach(function (block) {
        var go = block.querySelector("[data-learn-run-go]");
        if (go) go.disabled = on;
      });
    }

    function run(block) {
      if (running) return;
      var out = block.querySelector("[data-learn-run-out]");
      var go = block.querySelector("[data-learn-run-go]");
      setRunning(true);
      block.setAttribute("aria-busy", "true");
      out.textContent = "";
      var wait = document.createElement("p");
      wait.className = "learn-run-status is-running";
      wait.textContent = block.getAttribute("data-msg-running");
      out.appendChild(wait);
      var body = {sha: block.getAttribute("data-run-sha")};
      var box = block.querySelector("[data-learn-try-code]");      // LE-22: a block where he writes sends what he wrote
      if (box) body.code = box.value;
      post(block.getAttribute("data-run-url"), body).then(function (reply) {
        out.textContent = "";
        if (reply.ok && typeof reply.data.html === "string") {
          out.innerHTML = reply.data.html;      // drawn by the server, output escaped there
          block.dispatchEvent(new CustomEvent("learn:ran", {detail: reply.data}));
          return;
        }
        var error = document.createElement("p");
        error.className = "learn-run-status is-error";
        error.setAttribute("role", "alert");
        error.textContent = reply.data.error || block.getAttribute("data-msg-failed");
        out.appendChild(error);
        if (reply.status === 503) ask();       // the sandbox stopped being ready: say why
      }).catch(function (err) {
        console.warn("Learn: block not run", err && err.message);
        out.textContent = "";
        var error = document.createElement("p");
        error.className = "learn-run-status is-error";
        error.setAttribute("role", "alert");
        error.textContent = block.getAttribute("data-msg-failed");
        out.appendChild(error);
      }).then(function () {
        block.removeAttribute("aria-busy");
        setRunning(false);
        if (go) go.focus({preventScroll: true});
      });
    }

    blocks.forEach(function (block) {
      var go = block.querySelector("[data-learn-run-go]");
      if (go) go.addEventListener("click", function () { run(block); });
    });
    ask();
  }

  // --- the reading screen (LE-14) ------------------------------------------------------

  var SAVE_AFTER_MS = 1500;     // quiet time after scrolling before the position is sent
  var INPUT_MS = 1000;          // a scroll this soon after his own input is his (not the browser's)
  var LEAVE_MS = 3000;          // what "Leave it here" waits for the place to be saved
  var AWAY_MS = 180000;         // no key, scroll or touch for this long: he is not reading (LE-21)

  function setupReading() {
    var root = document.querySelector(".learn-reading");
    var article = root && root.querySelector(".learn-part");
    if (!article) return;
    var stop = root.querySelector(".learn-stop");
    var top = document.querySelector(".learn-top");
    var line = document.querySelector(".learn-readline");
    var fill = line ? line.querySelector("span") : null;
    var heads = Array.prototype.slice.call(article.querySelectorAll("h2[id]"));
    var html = document.documentElement;

    function docTop(node) { return node.getBoundingClientRect().top + window.scrollY; }
    function barBottom() { return top ? Math.max(0, top.getBoundingClientRect().bottom) : 0; }

    // The read line: how much of the part (the text and its stop) has come into view.
    var drawing = false;
    function draw() {
      drawing = false;
      if (!fill) return;
      var start = docTop(article);
      var end = stop ? docTop(stop) + stop.offsetHeight : start + article.offsetHeight;
      var share = (window.scrollY + window.innerHeight - start) / Math.max(1, end - start);
      share = Math.max(0, Math.min(1, share));
      fill.style.width = (share * 100).toFixed(1) + "%";
      line.setAttribute("aria-valuenow", String(Math.round(share * 100)));
    }
    function schedule() {
      if (drawing) return;
      drawing = true;
      window.requestAnimationFrame(draw);
    }
    window.addEventListener("scroll", schedule, {passive: true});
    window.addEventListener("resize", schedule);
    draw();

    // Where he is: the section at the top of the screen ("" before the first) and how far into it.
    function span(head) {
      var from = head ? docTop(head) : docTop(article);
      var next = head ? heads[heads.indexOf(head) + 1] : heads[0];
      var to = next ? docTop(next) : docTop(article) + article.offsetHeight;
      return [from, Math.max(1, to - from)];
    }
    function where(down) {
      var y = window.scrollY + barBottom() + 8 + (down || 0);
      var current = null;
      for (var i = 0; i < heads.length && docTop(heads[i]) <= y; i++) current = heads[i];
      var range = span(current);
      var ratio = Math.max(0, Math.min(1, (y - range[0]) / range[1]));
      return {section: current ? current.id : "", ratio: Math.round(ratio * 10000) / 10000};
    }
    window.LearnReading = {where: where};        // LE-24: the helper sends the section he is in
    function spot(at) {
      var head = at.section ? document.getElementById(at.section) : null;
      if (at.section && (!head || heads.indexOf(head) < 0)) return null;     // the section left the part
      var range = span(head);
      return Math.max(0, range[0] + at.ratio * range[1] - barBottom() - 8);
    }

    // Keep it: only scrolls that follow his own input count, so a link to a section, or
    // opening the page and leaving it, never overwrites where he was.
    var url = root.getAttribute("data-position-url");
    var lastInput = 0, moved = false, timer = null, sent = "";
    ["wheel", "touchstart", "touchmove", "keydown", "pointerdown"].forEach(function (name) {
      window.addEventListener(name, function () { lastInput = Date.now(); }, {passive: true, capture: true});
    });
    function save(keepalive, at) {
      if (!url || (!moved && !at)) return;
      at = at || where();
      var news = Object.keys(unsent);
      var key = at.section + ":" + at.ratio;
      if (key === sent && !news.length) return;
      sent = key;
      unsent = {};
      function failed(err) {
        sent = "";
        news.forEach(function (id) { unsent[id] = true; });     // they go with the next one
        console.warn("Learn: position not saved", err && err.message);
      }
      try {
        return fetch(url, {
          method: "POST", keepalive: !!keepalive, credentials: "same-origin",
          headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf()},
          body: JSON.stringify({section: at.section, ratio: at.ratio, read: news})
        }).then(function (response) { if (!response.ok) failed(new Error("HTTP " + response.status)); }).catch(failed);
      } catch (err) {
        failed(err);
      }
    }

    // LE-21: the part by its sections. One is read when its end has been on the screen and he spent some time in it, so
    // that running through the page marks nothing. It is a mark of place: no ring and no part read comes from it.
    var unsent = {}, rows = {}, spent = {};
    var list = root.querySelector("[data-learn-sections]");
    if (list) Array.prototype.forEach.call(list.children, function (row) {
      var link = row.querySelector("a");
      rows[link.getAttribute("href").slice(1)] = {row: row, link: link, minutes: Number(link.getAttribute("data-minutes")) || 1};
    });
    function markRead(id) {
      var one = rows[id];
      if (!one || one.row.classList.contains("is-read")) return false;
      one.row.classList.add("is-read");
      var said = document.createElement("span");
      said.className = "learn-sr";
      said.textContent = " · " + list.getAttribute("data-msg-read");
      one.link.appendChild(said);
      unsent[id] = true;
      return true;
    }
    function here() {
      var id = where(window.innerHeight / 3).section;
      Object.keys(rows).forEach(function (one) {
        if (one === id) rows[one].link.setAttribute("aria-current", "location");
        else rows[one].link.removeAttribute("aria-current");
      });
      return id;
    }
    function second() {
      if (document.visibilityState !== "visible") return;
      var id = here(), one = rows[id];
      if (!one || Date.now() - lastInput > AWAY_MS) return;
      spent[id] = (spent[id] || 0) + 1;
      var range = span(document.getElementById(id));
      if (range[0] + range[1] > window.scrollY + window.innerHeight) return;        // its end has not come yet
      if (spent[id] >= Math.max(5, Math.min(20, one.minutes * 6)) && markRead(id)) save(false);
    }
    if (list) {
      here();
      window.setInterval(second, 1000);
      article.addEventListener("click", function (event) {
        var link = event.target.closest ? event.target.closest("[data-learn-leave]") : null;
        if (!link) return;
        markRead(link.getAttribute("data-learn-left"));
        moved = false;                          // and leaving the page does not write where the screen was over it
        var saved = save(true, {section: link.getAttribute("data-learn-leave"), ratio: 0});
        if (event.ctrlKey || event.metaKey || event.shiftKey) return;       // another tab: the link goes by itself
        // Home says where he goes on: asked for at the same time, it could come with the place of before. With no network he goes too.
        event.preventDefault();
        var gone = false;
        function go() {
          if (gone) return;
          gone = true;
          window.location.assign(link.href);
        }
        window.setTimeout(go, LEAVE_MS);
        if (saved) saved.then(go); else go();
      });
    }
    window.addEventListener("scroll", function () {
      if (Date.now() - lastInput > INPUT_MS) return;
      moved = true;
      clearTimeout(timer);
      timer = setTimeout(save, SAVE_AFTER_MS);
    }, {passive: true});
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "hidden") save(true); });
    window.addEventListener("pagehide", function () { save(true); });

    // Offer to go back to where he was; never jump by itself.
    function offer() {
      if (!root.hasAttribute("data-position-section")) return;
      var at = {section: root.getAttribute("data-position-section") || "",
                ratio: Number(root.getAttribute("data-position-ratio")) || 0};
      if (!at.section && at.ratio < 0.02) return;
      var y = spot(at);
      if (y === null || Math.abs(y - window.scrollY) < window.innerHeight / 2) return;
      var head = at.section ? document.getElementById(at.section) : null;
      var box = document.createElement("div");
      box.className = "learn-resume";
      box.setAttribute("role", "status");
      var text = document.createElement("p");
      text.textContent = head ? (root.getAttribute("data-msg-resume-at") || "%s").replace("%s", head.textContent)
                              : root.getAttribute("data-msg-resume-here");
      var go = document.createElement("button");
      go.type = "button";
      go.className = "btn small";
      go.textContent = root.getAttribute("data-msg-resume-go");
      var shut = document.createElement("button");
      shut.type = "button";
      shut.className = "learn-resume-close";
      shut.setAttribute("aria-label", root.getAttribute("data-msg-close") || "Close");
      if (window.HuoIcon) shut.appendChild(window.HuoIcon.el("x"));
      else shut.textContent = "×";
      box.appendChild(text);
      box.appendChild(go);
      box.appendChild(shut);
      root.appendChild(box);
      var startY = window.scrollY;
      function done() {
        window.removeEventListener("scroll", far);
        box.remove();
      }
      function far() {
        if (moved && Math.abs(window.scrollY - startY) > window.innerHeight) done();
      }
      go.addEventListener("click", function () {
        var target = spot(at);
        done();
        if (target === null) return;
        window.scrollTo(0, target);
        var landing = head || article;
        if (!landing.hasAttribute("tabindex")) landing.setAttribute("tabindex", "-1");
        landing.focus({preventScroll: true});
      });
      shut.addEventListener("click", done);
      window.addEventListener("scroll", far, {passive: true});
    }
    // After the browser's own jump to a #section and after the fonts set the lengths.
    function whenSettled(run) {
      var fonts = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
      var loaded = document.readyState === "complete" ? Promise.resolve()
        : new Promise(function (resolve) { window.addEventListener("load", resolve, {once: true}); });
      Promise.all([fonts, loaded]).then(function () { window.requestAnimationFrame(run); });
    }
    whenSettled(function () { draw(); offer(); });

    // Focus mode: only the text and the read line. The buttons toggle it; Escape, the
    // small exit button and Android Back leave it. Kept for this tab (sessionStorage),
    // so the next part opens the same way; base.html sets it before the first paint.
    var toggles = Array.prototype.slice.call(document.querySelectorAll("[data-learn-focus]"));
    var exit = document.querySelector("[data-learn-focus-exit]");
    var backSync = window.BatonBack ? window.BatonBack.follow(function () { setFocus(false, true); }) : function () {};
    function focused() { return html.classList.contains("learn-focus"); }
    function setFocus(on, fromBack) {
      var at = where();
      html.classList.toggle("learn-focus", on);
      try {
        if (on) sessionStorage.setItem("baton-learn-focus", "1");
        else sessionStorage.removeItem("baton-learn-focus");
      } catch (err) {
        console.warn("Learn: focus mode not kept", err && err.name);
      }
      toggles.forEach(function (b) { b.setAttribute("aria-pressed", on ? "true" : "false"); });
      if (!fromBack) backSync(on);
      var y = spot(at);                       // the columns changed: stay on the same line
      if (y !== null) window.scrollTo(0, y);
      draw();
      if (on && exit) exit.focus({preventScroll: true});
      if (!on) {
        var visible = toggles.filter(function (b) { return b.getClientRects().length; })[0]
          || document.querySelector(".learn-aa-button");
        if (visible) visible.focus({preventScroll: true});
      }
    }
    toggles.forEach(function (b) {
      b.addEventListener("click", function () { setFocus(!focused()); });
    });
    if (exit) exit.addEventListener("click", function () { setFocus(false); });
    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || event.defaultPrevented || !focused()) return;
      if (window.LearnTerms && window.LearnTerms.isOpen()) return;
      event.preventDefault();
      setFocus(false);
    });
    if (focused()) {
      toggles.forEach(function (b) { b.setAttribute("aria-pressed", "true"); });
      backSync(true);
    }

    // His notes: sent in the background a moment after he stops typing, when he leaves,
    // and with the button (the form also works without scripts).
    var notes = root.querySelector("form[data-learn-notes]");
    if (notes) {
      var area = notes.querySelector("textarea");
      var status = notes.querySelector(".learn-notes-status");
      // LE-15: "Notes saved" is a short notice (learn-shell.js), given when he presses the
      // button or leaves the field; the quiet save while he pauses typing only marks it as
      // owed, so a screen reader is not interrupted at every pause. A failure stays here.
      var kept = area.value, wait = null, owed = false;
      var saved = function () {
        owed = false;
        if (window.LearnNotice) window.LearnNotice.show(notes.getAttribute("data-msg-saved"));
      };
      var sendNotes = function (keepalive, tell) {
        clearTimeout(wait);
        var text = area.value;
        if (text === kept) {
          if (tell && owed) saved();
          return Promise.resolve(true);
        }
        return fetch(notes.action, {
          method: "POST", keepalive: !!keepalive, credentials: "same-origin",
          headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf(), "Accept": "application/json"},
          body: JSON.stringify({text: text})
        }).then(function (response) {
          if (!response.ok) throw new Error("HTTP " + response.status);
          kept = text;
          if (status) status.textContent = "";
          if (tell) saved(); else owed = true;
          return true;
        }).catch(function (err) {
          console.warn("Learn: notes not saved", err && err.message);
          if (status) status.textContent = notes.getAttribute("data-msg-failed");
          return false;
        });
      };
      notes.addEventListener("submit", function (event) {
        event.preventDefault();
        if (area.value === kept) { saved(); return; }
        sendNotes(false, true);
      });
      area.addEventListener("input", function () {
        if (status) status.textContent = "";
        clearTimeout(wait);
        wait = setTimeout(function () { sendNotes(false, false); }, SAVE_AFTER_MS);
      });
      area.addEventListener("blur", function () { sendNotes(false, true); });
      window.addEventListener("pagehide", function () { sendNotes(true); });
    }
  }

  setupTerms();
  setupChecks();
  setupSession();
  setupFilter();
  setupWidgets();
  setupAnswers();
  setupCopy();
  setupRuns();
  setupReading();
})();
