// Learn section (LE-24, docs/learning.md#the-helper-le-24-2026-12-22): the helper on a part's page,
// and on a reading's (LE-29).
//
// The panel is a <dialog> the server draws open, at the end of the page, so it works
// without scripts. Here it becomes a panel beside the text on a PC (not modal: he reads
// and asks at once) and a bottom sheet on a phone (modal: the focus stays in it; Escape
// and Android Back close it). A question goes in the background with the section he is
// reading (named above the buttons), the text he had selected in the part and, from "I
// still don't see it", the question he missed. The server answers with the exchanges it drew; nothing he
// or the model wrote is put in the page as HTML here. A quote scrolls to its sentence.
//
// A reading's (data-learn-help-stay) is open from the start where there is room beside the text,
// unless he closed it, and takes what he selects while it is open. Its answers take longer: the
// server says where to ask ("wait") and the panel goes on by itself, also after a reload.
(function () {
  "use strict";

  var panel = document.getElementById("learn-help");
  var form = panel && panel.querySelector("[data-learn-help-form]");
  var article = document.querySelector(".learn-part, [data-learn-help-text]");
  if (!form || !article || typeof panel.showModal !== "function") return;

  var PHONE = window.matchMedia("(max-width: 899.98px)"), ROOM = window.matchMedia("(min-width: 1176px)");
  var stay = panel.hasAttribute("data-learn-help-stay"), CLOSED = "baton-learn-help-closed";
  var log = panel.querySelector("[data-learn-help-log]");
  var lead = panel.querySelector(".learn-help-lead");
  var status = panel.querySelector(".learn-help-status[role=status]");     // a reading's questions have one of their own
  var about = panel.querySelector("[data-learn-help-about]");
  var drop = about.querySelector("button");
  var here = panel.querySelector("[data-learn-help-where]");
  var area = form.elements.question, check = form.elements.check || {value: ""};
  var picked = "", selected = "", selectedIn = null, asked = null, opener = null, waiting = false;

  panel.removeAttribute("open");
  panel.classList.add("is-live");

  function csrf() {
    var meta = document.querySelector('meta[name="huo-csrf"]');
    return meta ? meta.getAttribute("content") : "";
  }

  // The section a question is about: the one with the text or the check it comes with, or the
  // one in the middle of the screen (a short last section never reaches the top).
  function sectionOf(node) {
    var heads = article.querySelectorAll("h2[id]"), last = null;
    for (var i = 0; i < heads.length; i++) {
      if (heads[i].compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING) last = heads[i];
    }
    return last ? last.id : "";
  }
  function section() {
    if (asked) return sectionOf(asked);
    return window.LearnReading ? window.LearnReading.where(window.innerHeight * 0.4).section : "";
  }
  function name() {
    if (!here) return;
    var id = section(), row = id && document.querySelector('.learn-stop-back a[href="#' + id + '"]');
    var text = row ? row.textContent.trim() : "";
    here.hidden = !text;
    here.querySelector("b").textContent = text;
  }
  var naming = false;
  window.addEventListener("scroll", function () {
    if (naming || !here || !panel.open || PHONE.matches) return;
    naming = true;
    window.requestAnimationFrame(function () { naming = false; name(); });
  }, {passive: true});

  // What the question is about: the text he selected, or the check he missed.
  function attach(what) {
    picked = what.picked || "";
    check.value = what.check || "";
    asked = (picked && what.node) || (check.value && document.getElementById("check-" + check.value)) || null;
    if (asked && !article.contains(asked)) asked = null;
    var text = "";
    if (picked) {
      var short = picked.length > 90 ? picked.slice(0, 90).trim() + "…" : picked;
      text = (panel.getAttribute("data-msg-picked") || "%s").replace("%s", function () { return short; });
    } else if (check.value) {
      text = drop.getAttribute("data-msg-check");
    }
    about.querySelector("span").textContent = text;
    about.hidden = !text;
    name();
  }
  drop.addEventListener("click", function () { attach({}); area.focus(); });

  // Pressing a button clears the selection on a phone, so the last one inside the part is kept.
  document.addEventListener("selectionchange", function () {
    if (panel.contains(document.activeElement) || /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName)) return;
    var now = window.getSelection();
    if (!now || !now.rangeCount) return;
    if (now.isCollapsed) { window.setTimeout(function () { if (!panel.open) selected = ""; }, 400); return; }
    var range = now.getRangeAt(0);
    if (!article.contains(range.commonAncestorContainer)) return;
    selected = now.toString().trim().slice(0, 800);
    selectedIn = range.startContainer;
    if (!stay || !panel.open || PHONE.matches) return;
    window.clearTimeout(taking);                        // once he has stopped selecting
    taking = window.setTimeout(function () { if (selected) attach({picked: selected, node: selectedIn}); selected = ""; }, 300);
  });
  var taking = 0;

  function toEnd() {
    var box = panel.querySelector(".learn-help-scroll");
    var last = log.lastElementChild;
    if (last) box.scrollTop += last.getBoundingClientRect().top - box.getBoundingClientRect().top - 8;
  }

  function open(from, what) {
    opener = from || document.activeElement;
    if (what && (what.check || what.picked)) attach(what);
    if (!panel.open) {
      if (PHONE.matches) panel.showModal();
      else panel.show();
    }
    if (stay) remember(false);
    document.documentElement.classList.add("learn-helping");
    name();
    toEnd();
    // On a phone the keyboard would cover the text: the title takes the focus instead.
    if (PHONE.matches) document.getElementById("learn-help-title").focus({preventScroll: true});
    else area.focus({preventScroll: true});
  }
  function close() {
    if (!panel.open) return;
    if (stay && ROOM.matches) remember(true);
    panel.close();
  }
  function remember(closed) {
    try {
      if (closed) localStorage.setItem(CLOSED, "1");
      else localStorage.removeItem(CLOSED);
    } catch (e) { /* storage is off: it opens again on the next page */ }
  }
  function wasClosed() {
    try { return localStorage.getItem(CLOSED) === "1"; } catch (e) { return false; }
  }
  // A reading's, with room beside the text: there without asking, unless he closed it.
  function stand() {
    if (!stay || panel.open || !ROOM.matches || wasClosed()) return;
    panel.setAttribute("open", "");                     // not show(): that takes the focus
    document.documentElement.classList.add("learn-helping");
    toEnd();
  }
  panel.addEventListener("close", function () {
    if (panel.open) return;                             // the window went narrow and wide again
    document.documentElement.classList.remove("learn-helping");
    if (opener && opener.isConnected) opener.focus({preventScroll: true});
    opener = null;
  });
  panel.querySelector("[data-learn-help-close]").addEventListener("click", close);
  panel.addEventListener("click", function (event) { if (event.target === panel && PHONE.matches) close(); });
  panel.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !PHONE.matches) { event.preventDefault(); event.stopPropagation(); close(); }
  });
  PHONE.addEventListener("change", function () { if (panel.open) panel.close(); stand(); });
  ROOM.addEventListener("change", stand);

  document.addEventListener("click", function (event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    var from = event.target.closest && event.target.closest("[data-learn-help-open], [data-learn-help-check], [data-learn-help-quote]");
    if (!from) return;
    if (from.hasAttribute("data-learn-help-quote")) {
      if (toQuote(from)) event.preventDefault();
      return;
    }
    event.preventDefault();
    var missed = from.getAttribute("data-learn-help-check");
    if (!missed && panel.open) {
      if (from.getAttribute("data-learn-help-open") === "write") area.focus({preventScroll: true});
      else close();
      return;
    }
    open(from, missed ? {check: missed} : {picked: selected, node: selectedIn});
    selected = "";
  });

  // A quote: to the block of the part that has it, marked for a moment. Else the link's own section.
  function fold(text) {
    return String(text || "").replace(/[“”«»]/g, '"').replace(/[‘’]/g, "'").replace(/…/g, "...").replace(/[*`]/g, "")
      .replace(/\s+/g, " ").trim().toLowerCase();
  }
  function toQuote(link) {
    var wanted = fold(link.textContent).replace(/^[ ."']+|[ ."']+$/g, "");
    var blocks = article.querySelectorAll("p, li, td, th, figcaption");
    for (var i = 0; i < blocks.length; i++) {
      if (fold(blocks[i].textContent).indexOf(wanted) < 0) continue;
      var block = blocks[i];
      if (PHONE.matches) { opener = null; close(); }
      block.scrollIntoView({block: "center"});
      block.classList.add("learn-help-found");
      window.setTimeout(function () { block.classList.remove("learn-help-found"); }, 2600);
      return true;
    }
    if (PHONE.matches) { opener = null; close(); }
    return false;
  }

  function busy(on) {
    waiting = on;
    panel.classList.toggle("is-waiting", on);
    Array.prototype.forEach.call(form.querySelectorAll('button[type="submit"]'), function (b) { b.disabled = on; });
    if (on) status.textContent = panel.getAttribute("data-msg-wait");
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (waiting) return;
    var quick = event.submitter && event.submitter.name === "quick" ? event.submitter.value : "";
    var text = area.value.trim();
    if (!quick && !text && !check.value) { area.focus(); return; }
    send({question: quick ? "" : text, quick: quick, section: section(), picked: picked, check: check.value}, !quick);
  });
  // One that got no answer, sent again (a reading's).
  log.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!waiting && event.submitter) send({again: event.submitter.value}, false);
  });

  function draw(data) {
    log.innerHTML = data.html;                 // drawn and escaped by the server
    lead.hidden = true;
    if (window.LearnTerms && data.terms) {
      window.LearnTerms.add(data.terms);
      window.LearnTerms.bind(log);
    }
  }

  function send(body, typed) {
    busy(true);
    fetch(form.action, {
      method: "POST", credentials: "same-origin",
      headers: {"Content-Type": "application/json", "X-Baton-CSRF": csrf(), "Accept": "application/json"},
      body: JSON.stringify(body)
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok || !data.html) throw new Error(data.error || "");
        return data;
      });
    }).then(function (data) {
      status.textContent = "";
      draw(data);
      if (typed) area.value = "";
      attach({});
      toEnd();
      if (data.wait) { later(data.wait); return; }
      busy(false);
      if (panel.open && log.lastElementChild) log.lastElementChild.focus({preventScroll: true});
    }).catch(function (err) {
      console.warn("Learn: the helper did not answer", err && err.name);
      busy(false);
      status.textContent = (err && err.message) || panel.getAttribute("data-msg-failed");
    });
  }

  // The answer is being written: ask for it until it is here. Where he is reading, or typing, stays as it is.
  function later(url) {
    window.setTimeout(function () {
      if (document.hidden) { later(url); return; }
      fetch(url, {headers: {"Accept": "application/json"}, credentials: "same-origin", cache: "no-store"})
        .then(function (response) { return response.ok ? response.json() : {wait: url}; })
        .then(function (data) {
          if (data.wait) { later(url); return; }
          busy(false);
          draw(data);
          toEnd();
          if (panel.contains(document.activeElement) && !area.value && log.lastElementChild) log.lastElementChild.focus({preventScroll: true});
        })
        .catch(function () { later(url); });
    }, 2500);
  }

  // Enter sends; Shift+Enter is a new line. On a phone's keyboard Enter stays a new line.
  area.addEventListener("keydown", function (event) {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || PHONE.matches) return;
    event.preventDefault();
    if (!waiting) form.requestSubmit();
  });

  // "?help=<check>#learn-help": the link under a missed check, followed without this script.
  if (location.hash === "#learn-help") open(null, check.value ? {check: check.value} : null);
  else stand();
  if (panel.getAttribute("data-learn-help-wait")) {
    busy(true);
    status.textContent = "";                            // the question itself says it is being answered
    later(panel.getAttribute("data-learn-help-wait"));
  }
})();
