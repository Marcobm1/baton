// HX-08: a saved conversation whose agent cannot be used now (its CLI is gone, or lists no
// models), or a device that only looks (HX-93). It can still be read, and carried on in another agent. No composer,
// nothing starts.
(() => {
  // The page with the message box starts its list itself; without one, the list is started here.
  const root = document.querySelector("[data-chat-root]");
  if (!root) return;
  const BC = window.BatonChat, T = BC.strings, boot = BC.boot, agent = root.dataset.agent || "local";
  const go = thread => { location.href = "/chat?agent=" + encodeURIComponent(agent) + (thread ? "&thread=" + encodeURIComponent(thread.id) : ""); };
  BC.initSidebar({csrf: root.dataset.csrf, agent, activeId: boot.active_thread?.id || "", initial: boot, T, labels: BC.listLabels(T),
    onNew: () => go(), onSelect: go, onDeletedActive: () => go()});
  const box = document.querySelector("[data-saved-thread]"), thread = boot.active_thread;
  if (!box || !thread) return;
  const el = BC.el;
  const log = box.querySelector("[data-saved-log]");
  for (const m of thread.messages || []) {
    if (m.role === "system" && m.meta === "fresh") { window.HuoFresh?.mark(); continue; }
    if (m.role === "system" && m.meta === "moved") { window.HuoFresh?.mark(window.HuoList.movedLine(m.content, T)); continue; }
    const said = String(m.content || "").trim();
    if (!["user", "assistant"].includes(m.role) || (!said && !(m.tools || []).length)) continue;
    const mine = m.role === "user", row = el("article", "msg msg-" + m.role), body = el("div", "msg-body");
    if (mine) body.textContent = said; else BC.drawMd(body, said);
    row.append(body);
    if (mine) BC.foldLong(body, said, T);
    const foot = el("p", "msg-meta" + (mine ? " msg-user-meta" : ""));
    if (said) BC.attachCopyButton(foot, () => said, T);
    if (said && !mine) { window.HuoRead?.attach(foot); window.HuoSave?.attach(foot, () => said); }
    if ((m.tools || []).length) foot.append(el("span", "muted small", box.dataset.steps.replace("{n}", m.tools.length)));
    row.append(foot);
    log.append(row);
  }
  const scroller = document.querySelector("[data-chat-scroll]");
  if (thread.debates?.length) {
    const reading = BC.createScroller(null, scroller);
    reading.follow(true);
    const url = document.currentScript.src.replace("chat-saved.js", "chat-debate.js");
    import(url).then(ui => ui.cards(root, () => thread.id, reading).show(thread.debates)).catch(error => {
      window.BatonNotify.toast(T.cd.failed, {kind: "bad"});
      console.warn("Saved debate", error.name);
    });
  } else if (scroller) scroller.scrollTop = scroller.scrollHeight;
  box.addEventListener("click", async event => {
    const button = event.target.closest("[data-saved-continue]");
    if (!button) return;
    button.disabled = true;
    try {
      const response = await fetch("/api/chat-threads/" + encodeURIComponent(thread.id) + "/continue", {method: "POST", credentials: "same-origin",
        headers: {"Content-Type": "application/json", "X-Baton-CSRF": root.dataset.csrf}, body: JSON.stringify({agent: button.dataset.savedContinue})});
      const got = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof got.detail === "string" ? got.detail : "HTTP " + response.status);
      location.href = got.href;
    } catch (error) { button.disabled = false; window.BatonNotify?.toast(error.message, {kind: "bad"}); }
  });
})();
