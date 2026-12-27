// HX-93: what keeps the agent of this conversation from working here (its program is missing, does not
// start, or nobody is signed in), with the order that puts it right. The server knows and writes the
// words (agent_health.py); nothing runs from here: the order is copied, or written in his terminal.
(() => {
  const place = document.querySelector("[data-agent-health]"), tools = window.HuoAgents;
  if (!place || !tools) return;
  const stays = "stays" in place.dataset, {words: T, api, make, button, iconButton, copyLine} = tools;
  const path = "/api/agent-health";
  let agent = place.dataset.agentHealth, kept = "huo-agent-wrong-" + agent, revision = 0;
  document.addEventListener("huo:provider", () => {
    agent = place.dataset.agentHealth;
    kept = "huo-agent-wrong-" + agent;
    now = {state: ""};
    draw();
    look(false);
  });
  let now = {state: ""}, timer = 0, told = "", drawn = "";
  const hiddenOne = () => { try { return sessionStorage.getItem(kept) || ""; } catch { return ""; } };        // silent: not kept, so it is shown
  const hide = state => { try { sessionStorage.setItem(kept, state); } catch { /* This page only. */ } };

  function draw() {
    const state = now.state;
    if (!state || (!stays && hiddenOne() === state)) {
      if (!stays) place.hidden = true;
      drawn = "";
      return;
    }
    const stamp = JSON.stringify([now.title, now.command, told]);
    if (stamp === drawn) return;                                 // what has the focus stays
    drawn = stamp;
    const row = make("div", "agent-wrong-do"), had = place.contains(document.activeElement);
    if (now.command) {
      row.append(copyLine(now.command));
      if (window.HuoTerminal) row.append(button("btn ghost small", T.agh_terminal, () => window.HuoTerminal.type(now.command), "terminal"));
    }
    const again = button("btn ghost small", T.agh_again, () => look(true), "reload"), page = make("a", "", T.agh_page);
    page.href = now.page;
    page.target = "_blank";
    page.rel = "noopener noreferrer";
    row.append(again);
    if (state !== "signed-out") row.append(page);
    place.replaceChildren(window.HuoIcon.el("warn"), make("h3", "", now.title));
    if (!stays) place.append(iconButton("x", T.agh_dismiss, () => { hide(state); place.hidden = true; document.querySelector("[data-chat-root] [data-text]")?.focus(); }));
    place.append(make("p", "", now.text), row);
    if (told) row.append(make("span", "muted", told));
    place.hidden = false;
    if (had) again.focus();
  }

  // `asked`: he pressed. A question he did not make says nothing when all is well.
  async function look(asked, force = asked) {
    clearTimeout(timer);
    const was = now.state, mine = ++revision;
    if (asked) { hide(""); place.setAttribute("aria-busy", "true"); }
    try {
      let got = await api(force ? `${path}/${encodeURIComponent(agent)}/check` : `${path}?agent=${encodeURIComponent(agent)}`, force ? {} : undefined);
      for (let turn = 0; got.asking && turn < 30; turn++) {
        await new Promise(done => setTimeout(done, 700));
        if (mine !== revision) return;
        got = await api(`${path}?agent=${encodeURIComponent(agent)}`);
      }
      if (mine !== revision) return;
      now = got;
      told = asked && got.state && got.state === was ? (got.state === "missing" ? T.agh_still_missing : T.agh_still) : "";
      if (asked && was && !got.state) {
        if (stays) return location.reload();                     // the box to write in was not there
        window.BatonNotify?.toast(T.agh_right.replace("{agent}", got.name), {kind: "ok"});
      }
      draw();
    } catch (error) {
      console.warn("Could not ask what is wrong with the agent:", error?.name);        // the page says when there is no connection
    } finally { if (mine === revision) place.removeAttribute("aria-busy"); }
    // With something wrong he may be putting it right in another window.
    if (now.state) timer = setTimeout(() => document.hidden || look(false), 50000);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && now.state) look(false); });
  // A turn that failed asks again, once in a while: the server answers from what it knows for some seconds.
  window.HuoHealth = {look: () => look(false, true)};
  look(false);
})();
