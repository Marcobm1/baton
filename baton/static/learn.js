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
(function () {
  "use strict";

  var PHONE = window.matchMedia("(max-width: 899.98px)");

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

    var pop = document.createElement("div");
    pop.className = "learn-pop";
    pop.id = "learn-pop";
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-labelledby", "learn-pop-title");
    pop.tabIndex = -1;
    pop.hidden = true;
    document.body.appendChild(pop);

    var opener = null;
    var back = window.BatonBack ? window.BatonBack.follow(function () { close(true); }) : function () {};

    function el(tag, className, text) {
      var node = document.createElement(tag);
      if (className) node.className = className;
      if (text) node.textContent = text;
      return node;
    }

    function fill(term) {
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
      var more = el("a", "learn-pop-more", t.open || "Open in the library");
      more.href = term.url;
      pop.appendChild(more);
    }

    function place(term) {
      pop.style.left = pop.style.top = "";
      if (PHONE.matches) return;               // the bottom sheet is placed by learn.css
      var r = term.getBoundingClientRect();
      var w = pop.offsetWidth, h = pop.offsetHeight, gap = 6, edge = 8;
      var left = Math.min(Math.max(edge, r.left), window.innerWidth - w - edge);
      var top = r.bottom + gap;
      if (top + h > window.innerHeight - edge && r.top - gap - h >= edge) top = r.top - gap - h;
      pop.style.left = Math.round(left + window.scrollX) + "px";
      pop.style.top = Math.round(top + window.scrollY) + "px";
    }

    function open(term) {
      var entry = terms[term.getAttribute("data-term")];
      if (!entry) return false;
      if (opener && opener !== term) opener.setAttribute("aria-expanded", "false");
      opener = term;
      fill(entry);
      pop.hidden = false;
      pop.classList.toggle("is-sheet", PHONE.matches);
      place(term);
      if (PHONE.matches) {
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
        if (returnFocus) was.focus({preventScroll: PHONE.matches});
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
    }

    window.LearnTerms = { add: add, bind: bind };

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
    // A tap or click anywhere else closes it; so does the focus leaving it by Tab.
    document.addEventListener("pointerdown", function (event) {
      if (pop.hidden || pop.contains(event.target) || (opener && opener.contains(event.target))) return;
      close(false);
    });
    pop.addEventListener("focusout", function (event) {
      var next = event.relatedTarget;
      if (!next || pop.contains(next) || next === opener) return;
      close(false);
    });
    window.addEventListener("resize", function () {
      if (pop.hidden || !opener) return;
      pop.classList.toggle("is-sheet", PHONE.matches);
      place(opener);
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
    var rows = Array.prototype.slice.call(document.querySelectorAll(".learn-lib-row"));
    var count = document.querySelector("[data-learn-count]");
    var none = document.querySelector("[data-learn-none]");
    var input = form.querySelector('input[name="q"]');
    var selects = Array.prototype.slice.call(form.querySelectorAll("select"));
    var submit = form.querySelector("[data-learn-filter-submit]");
    if (submit) submit.hidden = true;

    function keeps(row, words) {
      var haystack = row.getAttribute("data-search") || "";
      for (var i = 0; i < words.length; i++) {
        if (haystack.indexOf(words[i]) < 0) return false;
      }
      for (var j = 0; j < selects.length; j++) {
        var wanted = selects[j].value;
        if (!wanted) continue;
        var have = row.getAttribute("data-f-" + selects[j].name) || "";
        if (selects[j].name === "challenge_day" && wanted === "yes") {
          if (!have) return false;
        } else if (have !== wanted) {
          return false;
        }
      }
      return true;
    }

    function apply() {
      var words = fold(input.value).split(/\s+/).filter(Boolean);
      var shown = 0;
      rows.forEach(function (row) {
        var keep = keeps(row, words);
        row.hidden = !keep;
        if (keep) shown += 1;
      });
      if (count) {
        var text = count.getAttribute("data-text") || "%s / %s";
        count.textContent = text.replace("%s", shown).replace("%s", rows.length);
      }
      if (none) none.hidden = shown > 0;
      // The address keeps the filter, so Back and a reload show the same list.
      var params = new URLSearchParams();
      if (input.value.trim()) params.set("q", input.value.trim());
      selects.forEach(function (select) { if (select.value) params.set(select.name, select.value); });
      var query = params.toString();
      history.replaceState(history.state, "", form.getAttribute("action") + (query ? "?" + query : ""));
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

  setupTerms();
  setupChecks();
  setupFilter();
  setupWidgets();
  setupAnswers();
})();
