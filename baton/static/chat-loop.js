// See the loop (CH-12). The local model's chat runs an agent loop: send the
// conversation, read the answer, run the tools it asked for, send again. With
// "Loop" on, the server describes each round as it happens (`trace` events,
// built in baton/harness_trace.py) and this file draws them, one fold per
// round: what was sent, what the model answered, what each tool gave back,
// and the tokens. It only draws; nothing here changes the turn.
(function () {
  var BC = window.BatonChat;
  if (!BC) return;
  var el = BC.el;

  var LANG;
  function num(n) { return Number(n || 0).toLocaleString(LANG); }
  function pre(text, cls) {
    var p = el("pre", "loop-pre" + (cls ? " " + cls : ""));
    p.textContent = text;
    return p;
  }
  function section(box, title) {
    var s = el("div", "loop-section");
    s.appendChild(el("div", "loop-section-title", title));
    box.appendChild(s);
    return s;
  }
  function roleLabel(T, m) {
    var label = T["loop_role_" + m.role] || m.role;
    return m.name ? label + " · " + m.name : label;
  }

  // Group the events of a turn by round, in the order they arrived.
  function rounds(events) {
    var out = [], by = {};
    events.forEach(function (ev) {
      var r = by[ev.round];
      if (!r) { r = by[ev.round] = { n: ev.round, sent: null, answer: null, tools: [] }; out.push(r); }
      if (ev.phase === "sent") r.sent = ev;
      else if (ev.phase === "answer") r.answer = ev;
      else if (ev.phase === "tool") r.tools.push(ev);
    });
    return out;
  }

  function summary(T, r) {
    var parts = [(T.loop_round || "Round {n}").replace("{n}", r.n)];
    if (r.sent) parts.push((T.loop_sent_count || "{total} messages sent (+{new})")
      .replace("{total}", r.sent.messages_total).replace("{new}", r.sent.new.length));
    if (r.answer) {
      parts.push(r.answer.calls.length
        ? (T.loop_asked || "asked for") + ": " + r.answer.calls.map(function (c) { return c.name; }).join(", ")
        : (T.loop_replied || "answered"));
      var t = r.answer.tokens || {};
      if (t.prompt_n != null || t.predicted_n != null) {
        parts.push((T.loop_tokens_short || "{in} in · {out} out").replace("{in}", num(t.prompt_n)).replace("{out}", num(t.predicted_n)));
      }
    } else {
      parts.push(T.loop_waiting || "waiting for the model");
    }
    return parts.join(" · ");
  }

  function body(T, r) {
    var box = el("div", "loop-body");
    if (r.sent) {
      var s = section(box, T.loop_sent || "Sent to the model");
      var notes = [];
      if (r.sent.earlier) notes.push((T.loop_earlier || "{n} earlier messages, shown in previous rounds, went again").replace("{n}", r.sent.earlier));
      if (r.sent.shortened) notes.push((T.loop_shortened || "{n} old tool results were shortened before sending").replace("{n}", r.sent.shortened));
      if (r.sent.synthesis) notes.push(T.loop_synthesis || "Last round: the model must answer without tools");
      notes.push((T.loop_tools || "Tools offered") + ": " + (r.sent.tools.length ? r.sent.tools.join(", ") : "—") +
        (r.sent.tool_choice ? " (tool_choice: " + r.sent.tool_choice + ")" : ""));
      notes.push((T.loop_size || "Request size") + ": " + num(r.sent.request_chars) + " " + (T.loop_chars || "characters"));
      notes.forEach(function (n) { s.appendChild(el("p", "loop-note", n)); });
      r.sent.new.forEach(function (m) {
        var row = el("div", "loop-msg is-" + m.role);
        row.appendChild(el("span", "loop-role", roleLabel(T, m)));
        if (m.content) row.appendChild(pre(m.content, m.hidden ? "is-hidden" : ""));
        (m.tool_calls || []).forEach(function (c) {
          row.appendChild(el("span", "loop-call", (T.loop_call || "calls") + " " + c.name));
          row.appendChild(pre(c.arguments || "{}"));
        });
        s.appendChild(row);
      });
    }
    if (r.answer) {
      var a = section(box, T.loop_answer || "The model answered");
      if (r.answer.text) a.appendChild(pre(r.answer.text));
      r.answer.calls.forEach(function (c) {
        a.appendChild(el("span", "loop-call", (T.loop_call || "calls") + " " + c.name + (c.id ? " · " + c.id : "")));
        a.appendChild(pre(c.arguments || "{}"));
      });
      if (r.answer.fallback) a.appendChild(el("p", "loop-note", T.loop_fallback || "It wrote its tool calls as text; Huo read them out of it."));
      if (!r.answer.text && !r.answer.calls.length) a.appendChild(el("p", "loop-note", T.loop_empty || "Nothing."));
      var t = r.answer.tokens || {};
      var tok = [];
      if (t.prompt_n != null) tok.push((T.loop_in || "in") + " " + num(t.prompt_n) + (t.cache_n ? " (" + (T.loop_cache || "from cache") + " " + num(t.cache_n) + ")" : ""));
      if (t.predicted_n != null) tok.push((T.loop_out || "out") + " " + num(t.predicted_n));
      if (t.predicted_per_second) tok.push(Number(t.predicted_per_second).toLocaleString(LANG, { maximumFractionDigits: 1 }) + " tok/s");
      if (tok.length) a.appendChild(el("p", "loop-note", (T.loop_tokens || "Tokens") + ": " + tok.join(" · ")));
    }
    if (r.tools.length) {
      var back = section(box, T.loop_returned || "Given back to the model");
      r.tools.forEach(function (tv) {
        var row = el("div", "loop-msg is-tool");
        row.appendChild(el("span", "loop-role", tv.name + " · " + num(tv.chars) + " " + (T.loop_chars || "characters")));
        row.appendChild(pre(tv.content, tv.hidden ? "is-hidden" : ""));
        back.appendChild(row);
      });
    }
    return box;
  }

  // Draw a turn's trace into `bubble` (an assistant bubble from createAssistantBubble),
  // above its answer. Folds the owner opened stay open as new events arrive.
  function renderLoop(bubble, events, T) {
    LANG = T.lang || undefined;
    var host = bubble.el.querySelector(":scope > .loop-view");
    if (!events || !events.length) { if (host) host.remove(); return; }
    if (!host) {
      host = el("div", "loop-view");
      bubble.el.insertBefore(host, bubble.body);
    }
    if (host._count === events.length) return;
    host._count = events.length;
    var open = {};
    host.querySelectorAll("details[open]").forEach(function (d) { open[d.dataset.round] = true; });
    host.replaceChildren();
    rounds(events).forEach(function (r) {
      var d = el("details", "loop-round");
      d.dataset.round = r.n;
      d.open = !!open[r.n];
      d.appendChild(el("summary", "loop-summary", summary(T, r)));
      d.appendChild(body(T, r));
      host.appendChild(d);
    });
  }

  BC.renderLoop = renderLoop;
})();
