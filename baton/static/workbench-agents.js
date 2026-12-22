// HX-61: the panel's Subagents tab. Those this conversation opened, and what each one says and does,
// apart from the conversation. It only reads, but for "Stop it".
const EVERY = 1500;

export function mount(body, {make, iconButton, failure, ask, t, thread}) {
  const root = make("div", "ha");
  body.append(root);
  const BC = window.BatonChat, H = BC.helperWords;
  let one = "", on = false, timer = 0, turn = 0, drawn = "", after = 0, pieces = null;
  const path = (...rest) => [thread(), "helpers", ...rest].map(encodeURIComponent).join("/");

  async function stop(id, button) {
    button.disabled = true;
    try { await ask.post("chat-threads/" + path(id, "stop"), {}, document.querySelector("[data-chat-root]").dataset.csrf); } catch (error) { window.BatonNotify.toast(error.message, {kind: "bad"}); button.disabled = false; }
    load();
  }
  function stopButton(helper) {
    const button = iconButton("stop", t("h_stop"), () => stop(helper.id, button));
    button.classList.add("ha-stop");
    return button;
  }

  // ---------------------------------------------------------------- all of them
  function drawList(helpers, now) {
    const said = JSON.stringify([helpers, helpers.some(h => h.status === "running") && Math.floor(now)]);
    if (said === drawn) return;
    drawn = said;
    if (!helpers.length) { root.replaceChildren(make("p", "wb-note", t(thread() ? "h_none" : "w_no_chat"))); return; }
    const kept = document.activeElement?.closest?.("[data-helper]")?.dataset.helper;
    const list = make("div", "ha-list");
    const order = [...helpers].sort((a, b) => (b.status === "running") - (a.status === "running"));
    for (const helper of order) {
      const row = make("div", "ha-row"), button = make("button", "ha-open");
      button.type = "button";
      button.dataset.helper = helper.id;
      const text = make("span", "ha-text"), last = helper.status === "running" ? helper.last : (helper.result || helper.last || "").split("\n").find(l => l.trim()) || "";
      text.append(make("span", "ha-name", helper.title || t("h_nameless")), make("span", "ha-last", helper.asks ? t("h_asks") : last || H.state(helper)));
      button.append(H.mark(helper), text, make("span", "ha-time", H.time(helper, now)));
      button.addEventListener("click", () => go(helper.id));
      row.append(button);
      if (helper.can_stop) row.append(stopButton(helper));
      list.append(row);
    }
    root.replaceChildren(list);
    if (kept) list.querySelector(`[data-helper="${CSS.escape(kept)}"]`)?.focus({preventScroll: true});
  }

  // ---------------------------------------------------------------- one of them
  function go(id) { one = id; after = 0; pieces = null; drawn = ""; load(); }
  function build(helper) {
    const back = make("button", "ha-back"), head = make("header", "ha-head"), asked = make("details", "ha-asked"), log = make("div", "ha-log");
    back.type = "button";
    back.append(window.HuoIcon.el("left"), t("h_back"));
    back.addEventListener("click", () => go(""));
    asked.append(make("summary", "", t("h_asked")));
    const prompt = make("div", "msg-body");
    BC.drawMd(prompt, helper.prompt || "");
    asked.append(prompt);
    asked.hidden = !helper.prompt;
    root.replaceChildren(back, head, asked, log);
    pieces = {head, log, tools: null, said: null, quiet: null, end: null};
    pieces.tools = BC.createToolsView(log, {T: BC.words, showToolName: true, plain: true, onInsert: () => { pieces.said = null; }});
  }
  function drawHead(helper, now) {
    const line = [H.state(helper), helper.kind, H.time(helper, now), helper.steps === 1 ? t("h_step") : helper.steps ? t("h_steps").replace("{n}", helper.steps) : "",
      helper.tokens ? t("h_tokens").replace("{n}", helper.tokens.toLocaleString(document.documentElement.lang)) : "", helper.background ? t("h_background") : ""].filter(Boolean).join(" · ");
    const said = line + helper.title + helper.can_stop + helper.asks;
    if (pieces.head.dataset.said === said) return;
    pieces.head.dataset.said = said;
    const words = make("div", "ha-text");
    words.append(make("h3", "", helper.title || t("h_nameless")), make("p", "ha-last", helper.asks ? t("h_asks") : line));
    pieces.head.replaceChildren(H.mark(helper), words, ...(helper.can_stop ? [stopButton(helper)] : []));
  }
  function step(event) {
    pieces.quiet?.remove();
    if (event.type === "tool") { pieces.said = null; pieces.tools.onTool(event); return; }
    if (event.type === "cut") { pieces.log.append(make("p", "wb-note", t("h_cut"))); return; }
    if (!pieces.said || pieces.said.type !== event.type) {
      const box = event.type === "thought" ? make("details", "ha-thought") : make("div", "msg-body");
      const into = event.type === "thought" ? make("div", "msg-body") : box;
      if (event.type === "thought") box.append(make("summary", "", t("h_thought")), into);
      pieces.log.append(box);
      pieces.tools.resetGroup();
      pieces.said = {type: event.type, text: "", into};
    }
    pieces.said.text = (event.undo ? pieces.said.text.slice(0, -event.undo) : pieces.said.text) + (event.text || "");
    BC.drawMd(pieces.said.into, pieces.said.text, true);
  }
  function drawOne({helper, log, now}) {
    if (!pieces) build(helper);
    const scroller = body.closest(".wb-body") || body, low = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 60 && after > 0;
    drawHead(helper, now);
    log.forEach(step);
    after += log.length;
    if (!after && !pieces.quiet) pieces.log.append(pieces.quiet = make("p", "wb-note", t("h_quiet")));
    // What it brought back, when its own words did not say it already.
    const said = pieces.log.textContent.replace(/\s+/g, " "), result = (helper.result || "").trim();
    if (result && helper.status !== "running" && !pieces.end && !said.includes(result.replace(/[*_`#>\-\s]+/g, " ").trim().slice(0, 80))) {
      pieces.quiet?.remove();
      pieces.end = make("section", "ha-end");
      const words = make("div", "msg-body");
      BC.drawMd(words, result);
      pieces.end.append(make("h4", "", t("h_result")), words);
      pieces.log.after(pieces.end);
    }
    if (low) scroller.scrollTop = scroller.scrollHeight;
  }

  async function load() {
    clearTimeout(timer);
    const mine = ++turn, asked = one, chat = thread();
    let more = false;
    try {
      if (!chat) drawList([], 0);
      else if (asked) {
        const got = await ask(path(asked), {after}, {}, "chat-threads");
        if (mine !== turn || asked !== one) return;
        drawOne(got);
        more = got.helper.status === "running";
      } else {
        const got = await ask(path(), {}, {}, "chat-threads");
        if (mine !== turn || one) return;
        drawList(got.helpers, got.now);
        more = got.helpers.some(h => h.status === "running");
      }
    } catch (error) {
      if (mine !== turn || error.name === "AbortError") return;
      root.replaceChildren(failure(error.message));
      pieces = null;
    }
    if (on && !document.hidden) timer = setTimeout(load, more ? EVERY : EVERY * 4);
  }
  document.addEventListener("huo:thread", () => { one = ""; pieces = null; drawn = ""; if (on) load(); });
  document.addEventListener("visibilitychange", () => { if (on && !document.hidden) load(); });
  return {
    show(id) { on = true; if (id && id !== one) go(id); else load(); },
    hide() { on = false; clearTimeout(timer); },
  };
}
