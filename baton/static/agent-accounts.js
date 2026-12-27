// UX-02. The two sign-ins are independent. Nothing here launches a chat or changes its mode on scan.
(() => {
  const panel = document.querySelector("[data-accounts]");
  const rows = [...panel.querySelectorAll("[data-account]")];
  rows.forEach(row => { row.querySelector(".agent-logo").dataset.agent = row.dataset.account; });
  const retry = panel.querySelector("[data-accounts-retry]");
  const failure = panel.querySelector('[role="alert"]');
  const labels = panel.dataset;
  const states = {ready: labels.ready, missing: labels.missing, off: labels.off,
    "signed-out": labels.signedOut, unknown: labels.unknown, unavailable: labels.unavailable,
    wait: labels.wait};
  const pending = new Map(), failed = new Set();

  function render(row, pc, sandbox) {
    const current = window.HuoChatAccount;
    // A provider switched off in Settings supersedes either session, even mid-scan.
    if (pc === "off" || sandbox === "off") pc = sandbox = "off";
    row.dataset.accountState = pc;
    row.dataset.sandboxState = sandbox;
    row.querySelector("[data-account-status]").textContent = states[pc];
    row.querySelector("[data-sandbox-status]").textContent = states[sandbox];
    row.querySelector("[data-account-login]").hidden = pc !== "signed-out";
    row.querySelector("[data-sandbox-login]").hidden = sandbox !== "signed-out";
    row.querySelector("[data-manage]").hidden = !["missing", "off", "unknown"].includes(pc);
    const alternate = !current || (current.agent !== row.dataset.account && current.canBrowse());
    row.querySelector("[data-account-chat]").hidden = pc !== "ready" || !alternate;
    row.querySelector(".account-use").hidden = pc !== "ready" || !current?.canUse(row.dataset.account);
    if (pc !== "wait" && sandbox !== "wait") pending.delete(row);
    // Keep focus on the button while retrying from the keyboard.
    row.querySelector("[data-account-retry]").setAttribute("aria-disabled", String(pending.has(row)));
    retry.setAttribute("aria-disabled", String(!!pending.size));
    failure.hidden = !failed.size;
  }

  async function read(result, update) {
    if (!result.ok) throw new Error("HTTP " + result.status);
    if (result.headers.get("content-type")?.startsWith("application/json")) {
      // A server from before UX-02 only knows the PC sign-in.
      const {accounts} = await result.json();
      for (const {agent, state} of accounts) {
        update({agent, target: "pc", state});
        update({agent, target: "sandbox", state: "unknown"});
      }
      return;
    }
    const reader = result.body.getReader(), decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const {done, value} = await reader.read();
      if (done) return;
      const lines = (buffer + decoder.decode(value, {stream: true})).split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (line.startsWith("data:")) update(JSON.parse(line.slice(5)));
      }
    }
  }

  async function check(selected) {
    if (selected.some(row => pending.has(row))) return;
    const controller = new AbortController();
    selected.forEach(row => {
      pending.set(row, controller);
      failed.delete(row);
      render(row, "wait", "wait");
    });
    const suffix = selected.length === 1 ? "?agent=" + encodeURIComponent(selected[0].dataset.account) : "";
    try {
      const result = await fetch("/api/agent-accounts" + suffix, {
        method: "POST", cache: "no-store", signal: controller.signal,
        headers: {"X-Baton-CSRF": document.querySelector('meta[name="huo-csrf"]').content,
          Accept: "text/event-stream"}
      });
      await read(result, ({agent, target, state}) => {
        const row = selected.find(item => item.dataset.account === agent);
        if (pending.get(row) !== controller) return;
        if (!Object.hasOwn(states, state) || state === "wait") throw new Error("Invalid account status");
        const {accountState: pc, sandboxState: sandbox} = row.dataset;
        if (target === "pc" && pc === "wait") render(row, state, sandbox);
        if (target === "sandbox" && sandbox === "wait") render(row, pc, state);
      });
    } catch (error) {
      if (!controller.signal.aborted) console.warn("Could not check agent sessions", error.name);
      controller.abort();
    } finally {
      // A broken stream must not discard successful answers or overwrite a newer retry.
      for (const row of selected) {
        if (pending.get(row) !== controller) continue;
        failed.add(row);
        const {accountState: pc, sandboxState: sandbox} = row.dataset;
        render(row, pc === "wait" ? "unknown" : pc, sandbox === "wait" ? "unknown" : sandbox);
      }
    }
  }

  function cancel() {
    pending.forEach(controller => controller.abort());
    pending.clear();
    failed.clear();
  }

  document.addEventListener("click", event => {
    if (!event.target.closest("[data-accounts-open]")) return;
    cancel();
    panel.showModal();
    check(rows);
  });
  panel.addEventListener("close", () => { if (!panel.open) cancel(); });
  retry.addEventListener("click", () => check(rows));
  panel.addEventListener("click", event => {
    if (event.target.closest("[data-account-retry]")) {
      check([event.target.closest("[data-account]")]);
      return;
    }
    const chat = event.target.closest("[data-account-chat]");
    if (event.target.closest("[data-accounts-close], a")) panel.close();
    if (chat && window.HuoChatAccount) {
      event.preventDefault();
      window.HuoChatAccount.pick(chat.closest("[data-account]").dataset.account);
      return;
    }
    if (!event.target.closest("[data-use-account]")) return;
    const row = event.target.closest("[data-account]");
    if (row.dataset.accountState === "ready" && window.HuoChatAccount?.canUse(row.dataset.account)) {
      panel.close();
      window.HuoChatAccount.use(row.dataset.account);
    }
  });
})();
