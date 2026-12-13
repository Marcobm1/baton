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
// Library filter. The list's GET form works without scripts. Here it filters as you
// type: every word must be in the row's data-search (already lower case without
// accents, made by learn_pages.search_text) and each select must match its data-f-*.
(function () {
  "use strict";

  var PHONE = window.matchMedia("(max-width: 899.98px)");

  function fold(text) {
    return String(text || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  // --- glossary popovers --------------------------------------------------------

  function setupTerms() {
    var source = document.getElementById("learn-terms");
    if (!source) return;
    var data;
    try {
      data = JSON.parse(source.textContent);
    } catch (err) {
      console.warn("Learn: glossary data unreadable", err && err.name);
      return;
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

    var links = document.querySelectorAll("a.learn-ref-term[data-term]");
    Array.prototype.forEach.call(links, function (term) {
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
    });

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

  setupTerms();
  setupFilter();
})();
