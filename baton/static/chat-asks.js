// HX-62: what a conversation asks him, in the menu of its mode: everything, everything but editing,
// or only what the agent's own reviewer leaves open; and what he allowed from a card, with a way back.
(() => {
  "use strict";

  /* `T` the page's strings, `chat` the live conversation or null, `place` the mode chosen for a new
     one, `call` a POST, `drawn` paints the composer again. */
  function create({ T, chat, place, call, drawn, open }) {
    let chosen = T.asks_default, touched = false, given = false, live = null;      // given: the project said it, not he (HX-68)
    const make = (tag, name, words) => {
      const el = document.createElement(tag);
      if (name) el.className = name;
      if (words != null) el.textContent = words;
      return el;
    };
    const levels = () => (live ? live.levels : T.asks_levels[place()]) || [];
    const level = () => {
      const now = live ? live.level : chosen;
      return levels().includes(now) ? now : levels()[0] || "";
    };
    async function send(body) {
      try { set((await call(`/api/agents/${encodeURIComponent(chat().id)}/asks`, body)).asks); } catch (error) { window.BatonNotify.toast(error.message, { kind: "bad" }); }
    }
    async function choose(next) {
      if (!levels().includes(next)) return;
      if (live) await send({ level: next });
      else { chosen = next; touched = true; given = false; drawn(); }
    }
    function set(state) { live = state || null; drawn(); }

    function row(name, about, active, press) {
      const button = make("button", "cc-pop-mode" + (active ? " is-active" : "")), head = make("span", "cc-pop-mode-head");
      button.type = "button";
      if (active) button.setAttribute("aria-current", "true");
      head.append(make("span", "cc-pop-mode-title", name));
      if (active) { const mark = make("span", "cc-pop-check"); mark.append(window.HuoIcon.el("check")); head.append(mark); }
      button.append(head, make("span", "cc-pop-mode-desc", about));
      button.addEventListener("click", press);
      return button;
    }
    function draw(body, close) {
      const now = level(), rules = live ? live.rules : [];
      if (levels().length > 1) {
        const group = make("div", "asks-group");
        group.setAttribute("role", "group");
        group.setAttribute("aria-label", T.asks_title);
        group.append(make("span", "cc-pop-title", T.asks_title));
        for (const one of levels()) group.append(row(T["asks_" + one], T[`asks_${one}_about`], one === now, () => { close(true); choose(one); }));
        body.append(group);
      }
      if (!rules.length) return;
      const group = make("div", "asks-group");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", T.asks_rules);
      group.append(make("span", "cc-pop-title", T.asks_rules));
      for (const rule of rules) {
        const line = make("div", "asks-rule"), words = window.BatonChat.ruleText(T, rule), drop = make("button", "asks-drop");
        drop.type = "button";
        drop.title = T.asks_forget.replace("{what}", () => words);
        drop.setAttribute("aria-label", drop.title);
        drop.append(window.HuoIcon.el("x"));
        drop.addEventListener("click", async () => { await send({ forget: rule.id }); open(); });
        line.append(make("span", "", words), drop);
        group.append(line);
      }
      body.append(group);
    }

    return {
      draw, set, choose, level, levels,
      /** For the chip: nothing while it asks everything. */
      short: () => ["edits", "auto"].includes(level()) ? T["asks_short_" + level()] : "",
      /** A new conversation, or a saved one whose agent is not running: `saved` is its own choice, `own` what its project starts with. */
      start(saved, own) {
        live = null;
        given = touched = !saved && !!own;
        try { saved = JSON.parse(saved || "null"); } catch { saved = null; /* silent: then it starts as a new one */ }
        chosen = saved && saved.mode === place() && saved.level || given && own || T.asks_default;
        drawn();
      },
      /** What he chose here for the agent about to start; "" leaves it to what was saved. */
      asked: () => (touched ? level() : ""),
      byHand: () => touched && !given,
    };
  }

  window.HuoAsks = { create };
})();
