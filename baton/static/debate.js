// TC-13: a debate read as a conversation (/townhall/{id}): who speaks, in which part of it,
// with their Markdown drawn by the chat's renderer. A finished debate and one still going
// are the same page; townhall.js hands the new turns over (window.HuoDebate).
(function () {
  "use strict";
  var downloads = document.querySelector(".th-download");
  if (downloads) {
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && downloads.open) {
        event.preventDefault();
        downloads.open = false;
        downloads.querySelector("summary").focus();
      }
    });
    document.addEventListener("click", function (event) {
      if (!downloads.contains(event.target) || event.target.closest("a")) downloads.open = false;
    });
    downloads.addEventListener("focusout", function (event) {
      if (event.relatedTarget && !downloads.contains(event.relatedTarget)) downloads.open = false;
    });
  }
  var root = document.getElementById("th-transcript");
  if (!root) return;
  var S = {};
  try { S = JSON.parse((document.getElementById("th-talk-i18n") || {}).textContent || "{}"); } catch (_err) { /* silent: it keeps the ids */ }
  var people = S.people || {}, only = "", tools = root.querySelector(".th-tools"), waiting = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function face(id, name) {
    var mark = (S.marks || {})[id], node = el("span", mark ? "th-face is-mark" : "th-face", mark ? "" : (name || "?").trim().charAt(0).toUpperCase());
    if (mark) node.appendChild(el("i", "agent-mark")).dataset.mark = mark;      // its logo, as everywhere else
    node.dataset.tone = people[id] || 0;
    node.setAttribute("aria-hidden", "true");
    return node;
  }
  // "independent" and "synthesis" are one part each; a debate has rounds; on an open floor
  // the round is only the place in the line.
  function part(phase, round) { return phase === "debate" ? phase + " " + round : phase; }
  function partName(phase, round) { return (S["phase_" + phase] || phase).replace("%s", round); }

  function draw(article) {
    var body = article.querySelector(".th-turn-body");
    if (!body || body.dataset.drawn) return;
    body.dataset.drawn = "1";
    var text = body.dataset.text = body.textContent;
    if (window.BatonChat && !article.classList.contains("is-failed")) {
      body.innerHTML = window.BatonChat.md(text);
      body.classList.add("msg-body");
    }
  }
  // What a turn is (a heading of its part first, if it opens one).
  function build(p) {
    var last = root.querySelector(".th-talk").lastElementChild, out = [], here = part(p.phase, p.round_num);
    while (last && !last.dataset.part) last = last.previousElementSibling;
    if (!last || last.dataset.part !== here) {
      var title = el("h3", "th-part", partName(p.phase, p.round_num));
      title.dataset.part = here;
      out.push(title);
    }
    var article = el("article", "th-turn" + (p.error ? " is-failed" : "")), head = el("header", "th-turn-head");
    article.dataset.turn = JSON.stringify([p.phase, p.round_num, p.participant_id, p.model]);
    article.dataset.who = p.participant_id;
    article.dataset.part = here;
    head.append(face(p.participant_id, p.participant_name), el("strong", "", p.participant_name));
    var facts = [p.model];
    if (p.duration_seconds >= 1) facts.push(Math.round(p.duration_seconds) + " s");
    head.append(el("span", "th-turn-meta", facts.filter(Boolean).join(" · ")));
    article.append(head, el("div", "th-turn-body", p.error ? "Error: " + p.error : p.content));
    out.push(article);
    return out;
  }
  function arm(article) {
    draw(article);
    var head = article.querySelector(".th-turn-head"), body = article.querySelector(".th-turn-body");
    if (!head || head.querySelector("button")) return;
    var open = el("button", "th-open", S.whole || "Read it all"), copy = el("button", "th-copy", S.copy || "Copy");
    open.type = copy.type = "button";
    open.setAttribute("aria-expanded", "false");
    open.addEventListener("click", function () {
      var on = article.classList.toggle("is-open");
      open.textContent = on ? S.less || "Less" : S.whole || "Read it all";
      open.setAttribute("aria-expanded", String(on));
    });
    copy.addEventListener("click", function () { window.BatonNotify.copy(body.dataset.text || ""); });
    head.append(open, copy);
  }

  // --- who, and how much of each
  function show() {
    var parts = {};
    root.querySelectorAll(".th-turn").forEach(function (turn) {
      turn.hidden = Boolean(only) && turn.dataset.who !== only;
      if (!turn.hidden) parts[turn.dataset.part] = true;
    });
    root.querySelectorAll(".th-part").forEach(function (title) { title.hidden = !parts[title.dataset.part]; });
  }
  if (tools) {
    tools.hidden = false;
    tools.addEventListener("click", function (event) {
      var who = event.target.closest("[data-who]"), brief = event.target.closest("[data-brief]");
      if (who) {
        only = who.dataset.who;
        tools.querySelectorAll("[data-who]").forEach(function (b) { b.setAttribute("aria-pressed", String(b === who)); });
        show();
      } else if (brief) {
        var on = root.classList.toggle("is-brief");
        brief.setAttribute("aria-pressed", String(on));
      }
    });
  }

  // --- who is thinking now, at the end of the conversation
  function thinking(list) {
    if (!list.length) { if (waiting) waiting.remove(); waiting = null; return; }
    if (!waiting) {
      waiting = el("div", "th-waiting");
      waiting.setAttribute("role", "status");
      root.append(waiting);
    }
    var names = list.map(function (one) { return one.id; }).join(" ");
    if (waiting.dataset.names !== names) {
      waiting.dataset.names = names;
      waiting.replaceChildren.apply(waiting, list.map(function (one) {
        var row = el("p");
        row.append(face(one.id, one.name), el("strong", "", one.name), el("span", "th-turn-meta"));
        return row;
      }));
    }
    list.forEach(function (one, n) {
      var meta = waiting.children[n].querySelector(".th-turn-meta"), text = (S.thinking || "Thinking") + " · " + one.seconds + " s";
      if (meta.textContent !== text) meta.textContent = text;
    });
  }

  window.HuoDebate = {
    // Returns the new turn, or null if it is there already.
    add: function (p) {
      var key = JSON.stringify([p.phase, p.round_num, p.participant_id, p.model]), talk = root.querySelector(".th-talk");
      if (!talk) { talk = el("div", "th-talk"); root.append(talk); if (waiting) root.append(waiting); }
      if (window.HuoDebate.seen.has(key)) return null;
      window.HuoDebate.seen.add(key);
      var empty = document.getElementById("th-empty-transcript");
      if (empty) empty.remove();
      var made = build(p), article = made[made.length - 1];
      talk.append.apply(talk, made);
      arm(article);
      if (only) show();
      return article;
    },
    thinking: thinking,
    seen: new Set()
  };
  root.querySelectorAll(".th-turn").forEach(function (turn) {
    window.HuoDebate.seen.add(JSON.stringify(JSON.parse(turn.dataset.turn)));
    arm(turn);
  });
  document.querySelectorAll("[data-md]").forEach(function (node) {
    if (window.BatonChat) { node.innerHTML = window.BatonChat.md(node.textContent); node.classList.add("msg-body"); }
  });
})();
