// HX-145. A status check never starts a chat or changes where commands run.
(() => {
  const panel = document.querySelector("[data-accounts]");
  const rows = [...panel.querySelectorAll("[data-account]")];
  rows.forEach(row => { row.querySelector(".agent-logo").dataset.agent = row.dataset.account; });
  const retry = panel.querySelector("[data-accounts-retry]");
  const failure = panel.querySelector('[role="alert"]');
  const labels = panel.dataset;
  const states = {ready: labels.ready, missing: labels.missing, off: labels.off,
    "signed-out": labels.signedOut, unknown: labels.unknown, wait: labels.wait};

  function render(row, state) {
    const current = window.HuoChatAccount;
    row.dataset.accountState = state;
    row.querySelector("[data-account-status]").textContent = states[state];
    row.querySelector("code").hidden = !["signed-out", "unknown"].includes(state);
    row.querySelector("[data-manage]").hidden = !["missing", "off", "unknown"].includes(state);
    const alternate = !current || (current.agent !== row.dataset.account && current.canBrowse());
    row.querySelector("[data-account-chat]").hidden = state !== "ready" || !alternate;
    row.querySelector(".account-use").hidden = state !== "ready" || !current?.canUse(row.dataset.account);
  }

  async function check() {
    if (retry.disabled) return;
    retry.disabled = true;
    failure.hidden = true;
    rows.forEach(row => render(row, "wait"));
    try {
      const result = await fetch("/api/agent-accounts", {
        method: "POST", cache: "no-store",
        headers: {"X-Baton-CSRF": document.querySelector('meta[name="huo-csrf"]').content}
      });
      if (!result.ok) throw new Error("HTTP " + result.status);
      const {accounts} = await result.json();
      const found = rows.map(row => accounts.find(item => item.agent === row.dataset.account)?.state);
      if (found.some(state => !Object.hasOwn(states, state) || state === "wait")) throw new Error("Incomplete account check");
      rows.forEach((row, i) => render(row, found[i]));
    } catch (error) {
      console.warn("Could not check agent sessions", error.name);
      rows.forEach(row => render(row, "unknown"));
      failure.hidden = false;
    } finally {
      retry.disabled = false;
    }
  }

  document.addEventListener("click", event => {
    if (!event.target.closest("[data-accounts-open]")) return;
    panel.showModal();
    check();
  });
  retry.addEventListener("click", check);
  panel.addEventListener("click", event => {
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
